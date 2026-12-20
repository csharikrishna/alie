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


def prompt_breakdown(payload: dict[str, Any]) -> dict[str, int]:
    """Estimated component costs, not exact additive tokenizer accounting."""
    def tokens(value: Any) -> int:
        return (len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode("utf-8")) + 3) // 4

    messages = payload.get("messages")
    messages = messages if isinstance(messages, list) else []
    system = [m for m in messages if isinstance(m, dict) and m.get("role") in ("system", "developer")]
    return {
        "system_tokens_est": tokens(system),
        "history_tokens_est": tokens([m for m in messages if not (isinstance(m, dict) and m.get("role") in ("system", "developer"))]),
        "tool_tokens_est": tokens(payload.get("tools", [])) + tokens(payload.get("functions", [])),
        "tool_count": len(payload["tools"]) if isinstance(payload.get("tools"), list) else 0,
    }


class CompletionObserver:
    """Observe common OpenAI-compatible completion metadata; never alter output."""
    MAX_LINE = 256 * 1024

    def __init__(self) -> None:
        self.buffer = bytearray()
        self.disabled = False
        self.choices: dict[int, set[str]] = {}
        self.usage: dict[str, int] = {}

    def observe(self, obj: Any) -> None:
        if not isinstance(obj, dict):
            return
        usage = obj.get("usage")
        if isinstance(usage, dict):
            for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
                count = usage.get(key)
                if type(count) is int and count >= 0:
                    self.usage[key] = count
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
                if msg.get("reasoning") or msg.get("reasoning_content"):
                    flags.add("reasoning")
                if msg.get("content") or msg.get("refusal"):
                    flags.add("content")
                if msg.get("tool_calls") or msg.get("function_call"):
                    flags.add("tool")
            if choice.get("finish_reason") == "stop":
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

    def report(self) -> dict[str, Any]:
        return {
            "native_usage": self.usage.copy(),
            "reasoning_only_final": not self.disabled and any(
                {"reasoning", "stop"} <= flags and not flags & {"content", "tool"}
                for flags in self.choices.values()
            ),
        }
