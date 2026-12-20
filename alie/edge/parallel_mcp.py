"""Opt-in anonymous Parallel search via a fixed, DNS-pinned MCP endpoint.

Never send keys, local session IDs, model names, or arbitrary MCP tool calls.
A stateless call is attempted first; explicit initialization is a bounded
compatibility fallback if the server requires a session.
"""
from __future__ import annotations

import json
import re
import time
from typing import Any

from ..common import ContractError
from ..knowledge_web import PinnedHTTPS, public_addresses, public_url, read_response, media_type

_URL = "https://mcp.parallel.ai/mcp"
_MAX_BYTES = 512 * 1024


class _SessionRequired(Exception):
    pass


def _parse_sse(response, deadline: float, ident: int) -> dict:
    lengths = response.headers.get_all("Content-Length") or []
    transfers = response.headers.get_all("Transfer-Encoding") or []
    if len(lengths) > 1 or len(transfers) > 1 or (lengths and transfers):
        raise ContractError("ambiguous MCP response framing")
    if transfers and transfers[0].lower().strip() != "chunked":
        raise ContractError("unsupported MCP transfer encoding")
    if lengths and (not re.fullmatch(r"[0-9]{1,12}", lengths[0]) or int(lengths[0]) > _MAX_BYTES):
        raise ContractError("MCP response exceeds cap")
    buffer = bytearray()
    total = 0
    event_data: list[bytes] = []
    while time.monotonic() < deadline:
        chunk = response.read1(16384)
        if not chunk:
            break
        total += len(chunk)
        if total > _MAX_BYTES:
            raise ContractError("MCP response exceeds cap")
        buffer.extend(chunk)
        while b"\n" in buffer:
            line, _, rest = buffer.partition(b"\n")
            buffer[:] = rest
            line = line.rstrip(b"\r")
            if line.startswith(b"data:"):
                event_data.append(line[5:].lstrip(b" "))
            elif not line and event_data:
                try:
                    obj = json.loads(b"\n".join(event_data))
                    if isinstance(obj, dict) and obj.get("id") == ident:
                        return obj
                except (ValueError, UnicodeError, RecursionError):
                    pass
                event_data.clear()
    raise ContractError("MCP result missing or timed out")


def _request(method: str, payload: dict | None, deadline: float,
             session: str | None = None, protocol: str | None = None) -> tuple[dict, str | None]:
    _, host, target = public_url(_URL)
    if time.monotonic() >= deadline:
        raise TimeoutError("MCP search deadline")
    addresses = public_addresses(host)
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("MCP search deadline")
    conn = PinnedHTTPS(host, addresses, remaining)
    try:
        headers = {"Accept": "application/json, text/event-stream", "Accept-Encoding": "identity",
                   "Content-Type": "application/json", "Connection": "close", "User-Agent": "ALIE-Research/0.4"}
        if session:
            headers["Mcp-Session-Id"] = session
        if protocol:
            headers["MCP-Protocol-Version"] = protocol
        conn.request(method, target, body=json.dumps(payload).encode() if payload is not None else None, headers=headers)
        response = conn.getresponse()
        if response.status in (400, 404) and payload is not None and payload.get("method") == "tools/call" and session is None:
            raise _SessionRequired()
        if response.status in (202, 204) and (method == "DELETE" or (payload and "id" not in payload)):
            return {}, session
        if response.status != 200:
            raise ContractError("anonymous MCP unavailable")
        if method == "DELETE" or (payload and "id" not in payload):
            return {}, session
        encodings = response.headers.get_all("Content-Encoding") or []
        if len(encodings) > 1 or (encodings and encodings[0].lower().strip() != "identity"):
            raise ContractError("compressed MCP response rejected")
        ctype = media_type(response)
        if ctype == "application/json":
            obj = json.loads(read_response(response, deadline, maximum=_MAX_BYTES))
        elif ctype == "text/event-stream":
            obj = _parse_sse(response, deadline, payload["id"])
        else:
            raise ContractError("unexpected MCP media type")
        if not isinstance(obj, dict) or obj.get("id") != payload["id"]:
            raise ContractError("invalid MCP response")
        if obj.get("error"):
            msg = str(obj["error"]).lower()
            if session is None and payload.get("method") == "tools/call" and ("session" in msg or "initializ" in msg):
                raise _SessionRequired()
            raise ContractError("anonymous MCP RPC error")
        returned = response.headers.get("Mcp-Session-Id")
        if returned and not re.fullmatch(r"[\x21-\x7e]{1,256}", returned):
            raise ContractError("invalid MCP session identifier")
        return obj, returned or session
    finally:
        conn.close()


def _rows(obj: dict) -> list[dict]:
    result = obj.get("result")
    if not isinstance(result, dict) or result.get("isError"):
        return []
    out = []

    def walk(node: Any, depth: int = 0) -> None:
        if depth > 6 or len(out) >= 12:
            return
        if isinstance(node, list):
            for item in node[:24]:
                walk(item, depth+1)
        elif isinstance(node, dict):
            url = node.get("url")
            excerpt = node.get("excerpts", node.get("excerpt", node.get("snippet", node.get("content"))))
            if isinstance(excerpt, list):
                excerpt = " ".join(x for x in excerpt[:4] if isinstance(x, str))
            if isinstance(url, str) and isinstance(excerpt, str) and excerpt.strip():
                out.append({"url": url, "title": node.get("title", ""), "snippet": excerpt[:800]})
                return
            for key in ("results", "data", "items", "sources", "structuredContent", "content", "text"):
                if key in node:
                    walk(node[key], depth+1)
        elif isinstance(node, str) and len(node) <= _MAX_BYTES:
            try:
                decoded = json.loads(node)
                if isinstance(decoded, (list, dict)):
                    walk(decoded, depth+1)
                    return
            except (ValueError, RecursionError):
                pass
            # Some MCP servers return text blocks with explicit URL lines.
            # Never fabricate URLs or associate arbitrary unstructured prose.
            blocks = re.split(r"(?mi)^\s*(?:URL|Source URL):\s*", node)
            for block in blocks[1:12]:
                lines = block.splitlines()
                if not lines:
                    continue
                url = lines[0].strip().strip("<>")
                if url.startswith("https://"):
                    excerpt = "\n".join(lines[1:]).strip()
                    if excerpt:
                        out.append({"url": url, "title": "", "snippet": excerpt[:800]})

    walk(result.get("structuredContent", result.get("content", [])))
    return out[:12]


def search(query: str, deadline: float) -> list[dict]:
    # Use the anonymous hosted MCP web_search tool only. No auth, paid
    # web_research, fetch, account, usage data, local identity, or session data.
    payload = {"jsonrpc": "2.0", "id": 1, "method": "tools/call",
               "params": {"name": "web_search", "arguments": {
                   "objective": query[:500], "search_queries": [query[:200]],
               }}}
    session = None
    protocol = None
    try:
        try:
            obj, session = _request("POST", payload, deadline)
        except _SessionRequired:
            hello, session = _request("POST", {
                "jsonrpc": "2.0", "id": 2, "method": "initialize", "params": {
                    "protocolVersion": "2025-03-26", "capabilities": {},
                    "clientInfo": {"name": "ALIE", "version": "0.4"},
                }}, deadline)
            protocol = hello.get("result", {}).get("protocolVersion")
            if protocol not in ("2025-03-26", "2025-06-18", "2025-11-25", "2024-11-05"):
                raise ContractError("unsupported MCP protocol")
            _request("POST", {"jsonrpc": "2.0", "method": "notifications/initialized"}, deadline, session, protocol)
            obj, session = _request("POST", payload, deadline, session, protocol)
        return _rows(obj)
    finally:
        if session and time.monotonic() + 0.15 < deadline:
            try:
                _request("DELETE", None, min(deadline, time.monotonic()+0.25), session, protocol)
            except Exception:
                pass
