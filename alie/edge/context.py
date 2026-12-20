"""Conservative, lightweight context estimates for text-only Edge requests.

Ollama owns the actual tokenizer/template. This estimate is not native token
accounting; reserve a margin and let the client compact its own history.
"""
from __future__ import annotations

import json
from typing import Any


def estimate_prompt_tokens(payload: dict[str, Any]) -> int:
    # Approximate four UTF-8 bytes per token, including JSON/schema overhead.
    # Avoids false rejections on OpenCode v1 fresh chats (~45-50 KiB tool JSON
    # = ~12K real tokens) while still rejecting genuinely oversized requests.
    # No additional tokenizer/model process on the 4 GiB GPU.
    relevant = {k: payload[k] for k in ("messages", "tools", "functions", "response_format") if k in payload}
    size = len(json.dumps(relevant, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    messages = payload.get("messages")
    count = len(messages) if isinstance(messages, list) else 0
    return (size + 3) // 4 + count * 8 + 32


def remaining_context(payload: dict[str, Any], *, window: int, default_output: int, safety: int) -> int:
    output = payload.get("max_completion_tokens", payload.get("max_tokens", default_output))
    if not isinstance(output, int) or isinstance(output, bool) or output < 1:
        output = default_output
    return window - safety - output - estimate_prompt_tokens(payload)
