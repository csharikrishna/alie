"""Opt-in, bounded request/response diagnostics for a local coding workstation.

Do not rewrite history, parameter schemas, reasoning, or tool calls. The
description rewrite is explicitly selected by the operator for OpenCode tools.
"""
from __future__ import annotations

import json
import re
from typing import Any

# Only known OpenCode function shapes. Keep descriptions about significant
# behavior and invariants; parameter descriptions and validation stay intact.
_TOOLS = {
    "read": ({"filePath"}, {"filePath", "offset", "limit"}, "Read files/directories by absolute path before edits. Offset is 1-indexed; default limit 2000 lines. Line numbers prefix file output; directory entries are unnumbered. Long lines truncate. Use grep/glob to locate content; avoid tiny repeated reads. Images/PDFs may be attachments."),
    "glob": ({"pattern"}, {"pattern", "path"}, "Find files by glob pattern within a directory. Use an absolute path when supplied; narrow the pattern rather than listing the entire workspace."),
    "grep": ({"pattern"}, {"pattern", "path", "include"}, "Search file contents using a regular expression. Narrow by path and include glob. Results may be truncated; refine the search."),
    "edit": ({"filePath", "oldString", "newString"}, {"filePath", "oldString", "newString", "replaceAll"}, "Read the file first, then replace exact text. Exclude line-number prefixes; preserve tabs/spaces. oldString must exist and be unique unless replaceAll is intentional; newString must differ. Prefer edits to new files. Approval and workspace permissions apply."),
    "write": ({"filePath", "content"}, {"filePath", "content"}, "Write an absolute path; overwrites existing file. Read existing content first. Prefer edit; create new files/docs only if explicitly required. Approval and workspace permissions apply."),
    "bash": ({"command"}, {"command", "description", "timeout", "workdir"}, "Run terminal commands, using workdir instead of cd and timeout in milliseconds. Quote paths with spaces; verify parent directories. Prefer dedicated file tools. On truncated output use read/grep on the saved output. Never use destructive commands, commit/amend/push/create PR, skip hooks or modify git config without explicit approval. Inspect status/diff/log and stage only intended files; never commit secrets. Review all PR commits and base diff. Respect workspace permissions."),
}


def compact_tools(payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Return a copy only if recognized verbose descriptions can be shortened."""
    tools = payload.get("tools")
    if not isinstance(tools, list):
        return payload, 0
    changed = 0
    compacted = []
    for entry in tools:
        fn = entry.get("function") if isinstance(entry, dict) and entry.get("type") == "function" else None
        if isinstance(fn, dict) and isinstance(fn.get("name"), str) and fn["name"] in _TOOLS:
            required, allowed, replacement = _TOOLS[fn["name"]]
            desc = fn.get("description")
            params = fn.get("parameters")
            if fn["name"] == "bash" and isinstance(desc, str):
                # v1.19.6 exposes all shells as "bash"; retain OS and shell.
                match = re.search(r"Be aware: OS: ([a-z0-9]+), Shell: (bash|pwsh|powershell|cmd)\b", desc)
                if match:
                    os_name, shell = match.groups()
                    syntax = {
                        "powershell": "Windows PowerShell 5.1: no &&; chain with cmd1; if ($?) { cmd2 }. Use Test-Path -LiteralPath and & for quoted executable paths.",
                        "pwsh": "PowerShell 7: use Test-Path -LiteralPath; & invokes quoted executable paths; && supported.",
                        "cmd": "cmd.exe: use cmd syntax and && for dependent commands.",
                        "bash": "Bash: use shell syntax and && for dependent commands.",
                    }[shell]
                    replacement = f"OS: {os_name}; shell: {shell}. {syntax} {replacement}"
                elif not isinstance(params, dict) or not isinstance(params.get("properties"), dict) or "description" not in params["properties"]:
                    # Unknown modern shell layout: keep its original description.
                    replacement = desc
            if isinstance(params, dict) and params.get("type") == "object":
                props = params.get("properties")
                req = params.get("required", [])
                if (isinstance(props, dict) and required <= set(props) <= allowed
                        and isinstance(req, list) and all(isinstance(key, str) for key in req)
                        and required <= set(req) <= set(props)
                        and isinstance(desc, str) and len(desc) > len(replacement)):
                    entry = {**entry, "function": {**fn, "description": replacement}}
                    changed += 1
        compacted.append(entry)
    return ({**payload, "tools": compacted}, changed) if changed else (payload, 0)


CORE_TOOL_NAMES = frozenset(_TOOLS)


def restrict_core_tools(payload: dict[str, Any], *, visible_search: bool = False) -> tuple[dict[str, Any], int]:
    """Narrow the offered tool list only; client approvals remain authoritative."""
    allowed = CORE_TOOL_NAMES | ({"alie_web_search"} if visible_search else set())
    if payload.get("functions") or payload.get("function_call") is not None:
        raise ValueError("Legacy function schemas are not supported in strict core tool mode")
    tools = payload.get("tools", [])
    if not isinstance(tools, list):
        raise ValueError("tools must be a list")
    kept = []
    for entry in tools:
        fn = entry.get("function") if isinstance(entry, dict) and entry.get("type") == "function" else None
        name = fn.get("name") if isinstance(fn, dict) else None
        if isinstance(name, str) and name in allowed:
            kept.append(entry)
    choice = payload.get("tool_choice")
    if isinstance(choice, dict):
        fn = choice.get("function")
        name = fn.get("name") if isinstance(fn, dict) else None
        if not any(t["function"]["name"] == name for t in kept):
            raise ValueError("Named tool_choice is not available in strict core tool mode")
    elif choice == "required" and not kept:
        raise ValueError("Required tool_choice has no enabled tools")
    count = len(tools) - len(kept)
    return ({**payload, "tools": kept}, count) if count else (payload, 0)


def prompt_breakdown(payload: dict[str, Any]) -> dict[str, Any]:
    """Estimated component costs, not exact additive tokenizer accounting."""
    def tokens(value: Any) -> int:
        return (len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) + 3) // 4

    messages = payload.get("messages")
    messages = messages if isinstance(messages, list) else []
    system = [m for m in messages if isinstance(m, dict) and m.get("role") in ("system", "developer")]
    tools = payload.get("tools", [])
    tool_costs = []
    for entry in (tools[:64] if isinstance(tools, list) else []):
        fn = entry.get("function") if isinstance(entry, dict) else None
        name = fn.get("name") if isinstance(fn, dict) else None
        # Names are protocol identifiers, never descriptions or argument values.
        name = name if isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}", name) else "[unknown]"
        tool_costs.append({"name": name, "tokens_est": tokens(entry)})
    return {
        "tool_costs": tool_costs,
        "system_message_costs": [tokens(m) for m in system[:64]],
        "system_tokens_est": tokens(system),
        "history_tokens_est": tokens([m for m in messages if not (isinstance(m, dict) and m.get("role") in ("system", "developer"))]),
        "tool_tokens_est": tokens(payload.get("tools", [])) + tokens(payload.get("functions", [])),
        "tool_count": len(payload["tools"]) if isinstance(payload.get("tools"), list) else 0,
    }


class CompletionObserver:
    """Observe common OpenAI-compatible completion metadata; never alter output."""
    MAX_LINE = 256 * 1024
    MAX_REASONING_BYTES = 16 * 1024

    def __init__(self) -> None:
        self.buffer = bytearray()
        self.disabled = False
        self.choices: dict[int, set[str]] = {}
        self.usage: dict[str, int] = {}
        self.timings: dict[str, int | float] = {}
        self.first_token_seen = False
        self._reasoning = bytearray()

    def observe(self, obj: Any) -> None:
        if not isinstance(obj, dict):
            return
        usage = obj.get("usage")
        if isinstance(usage, dict):
            for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
                count = usage.get(key)
                if type(count) is int and count >= 0:
                    self.usage[key] = count
            details = usage.get("prompt_tokens_details")
            if isinstance(details, dict) and type(details.get("cached_tokens")) is int and details["cached_tokens"] >= 0:
                self.usage["cached_tokens"] = details["cached_tokens"]
        timings = obj.get("timings")
        if isinstance(timings, dict):
            import math
            for key in ("cache_n", "prompt_n", "prompt_ms", "prompt_per_second",
                        "predicted_n", "predicted_ms", "predicted_per_second"):
                value = timings.get(key)
                if type(value) in (int, float) and 0 <= value <= 1e12 and math.isfinite(value):
                    self.timings[key] = value
        if not isinstance(obj.get("choices"), list):
            return
        for choice in obj["choices"]:
            if not isinstance(choice, dict):
                continue
            index = choice.get("index", 0)
            if type(index) is not int or not 0 <= index < 64:
                continue
            flags = self.choices.setdefault(index, set())
            msg = choice.get("delta", choice.get("message"))
            if isinstance(msg, dict):
                reasoning_piece = msg.get("reasoning") or msg.get("reasoning_content")
                if reasoning_piece:
                    flags.add("reasoning")
                    if index == 0 and isinstance(reasoning_piece, str) and len(self._reasoning) < self.MAX_REASONING_BYTES:
                        remaining = self.MAX_REASONING_BYTES - len(self._reasoning)
                        self._reasoning.extend(reasoning_piece.encode("utf-8", "ignore")[:remaining])
                if msg.get("content") or msg.get("refusal"):
                    flags.add("content")
                if msg.get("tool_calls") or msg.get("function_call"):
                    flags.add("tool")
            if flags & {"reasoning", "content", "tool"}:
                self.first_token_seen = True
            if choice.get("finish_reason") in ("stop", "length"):
                flags.add("stop")

    def feed(self, chunk: bytes) -> None:
        if self.disabled:
            return
        # Bound line accumulation even when an upstream emits malformed SSE.
        for i, part in enumerate(chunk.split(b"\n")):
            if i:
                line = bytes(self.buffer).strip()
                self.buffer.clear()
                if line.startswith(b"data:"):
                    self._json(line[5:].strip())
            if len(self.buffer) + len(part) > self.MAX_LINE:
                self.disabled = True
                self.buffer.clear()
                return
            self.buffer.extend(part)

    def _json(self, body: bytes) -> None:
        try:
            self.observe(json.loads(body))
        except (ValueError, RecursionError, UnicodeError):
            pass

    def nonstream(self, body: bytes) -> None:
        if len(body) <= self.MAX_LINE:
            self._json(body)

    def reasoning_text(self) -> str:
        return self._reasoning.decode("utf-8", "ignore").strip()

    def report(self) -> dict[str, Any]:
        return {
            "native_usage": self.usage.copy(),
            **({"native_timings": self.timings.copy()} if self.timings else {}),
            "reasoning_only_final": not self.disabled and any(
                {"reasoning", "stop"} <= flags and not flags & {"content", "tool"}
                for flags in self.choices.values()
            ),
        }
