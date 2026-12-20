"""Bounded, transient and session-scoped research activity for the local UI."""
from __future__ import annotations

from collections import deque
import threading
import time
from typing import Any


class ResearchActivity:
    def __init__(self, capacity: int = 128, ttl_s: float = 300.0) -> None:
        self._events: deque[tuple[str, str, dict[str, Any]]] = deque(maxlen=capacity)
        self._ttl_s = ttl_s
        self._lock = threading.Lock()

    def record(self, project: str | None, session: str | None, request_id: str, event: dict[str, Any]) -> None:
        if not project or not session:
            return
        safe = {k: v for k, v in event.items() if k in (
            "phase", "provider", "providers", "status", "count", "elapsed_ms", "cache_hit", "sources",
        )}
        safe.update({"request_id": request_id, "time": time.time()})
        with self._lock:
            self._events.append((project, session, safe))

    def events(self, project: str, session: str) -> list[dict[str, Any]]:
        cutoff = time.time() - self._ttl_s
        with self._lock:
            return [dict(event) for p, s, event in self._events
                    if p == project and s == session and event["time"] >= cutoff]
