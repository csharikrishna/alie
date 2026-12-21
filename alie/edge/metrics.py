"""Privacy-safe in-memory metrics collector for ALIE Edge."""
from __future__ import annotations

import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import threading
import time
from typing import Any

from .config import EdgeConfig


class MetricsCollector:
    """Privacy-safe in-memory counters plus optional rotating JSONL log."""

    def __init__(self, config: EdgeConfig) -> None:
        self._lock = threading.Lock()
        self.started_at = time.time()
        self.requests_total = 0
        self.requests_stream = 0
        self.requests_error = 0
        self.requests_rejected = 0
        self.requests_cancelled = 0
        self.active_requests = 0
        self.queued_requests = 0
        self.latency_ms_sum = 0.0
        self.latency_count = 0
        self.last_ttft_ms: float | None = None
        self.by_status: dict[str, int] = {}
        self.saved_prompt_tokens = 0
        self.pressure_bypasses = 0
        self.reasoning_only_finals = 0
        self.reasoning_only_recovered = 0
        self.last_context: dict[str, Any] = {}
        self._logger: logging.Logger | None = None

        if config.metrics_log_path:
            log_path = Path(config.metrics_log_path)
            log_path.parent.mkdir(parents=True, exist_ok=True)
            logger = logging.getLogger(f"alie.edge.metrics.{id(self)}")
            logger.setLevel(logging.INFO)
            logger.propagate = False
            handler = RotatingFileHandler(
                log_path,
                maxBytes=config.metrics_max_bytes,
                backupCount=config.metrics_backup_count,
                encoding="utf-8",
            )
            handler.setFormatter(logging.Formatter("%(message)s"))
            logger.addHandler(handler)
            self._logger = logger

    def record(self, event: dict[str, Any]) -> None:
        status = event.get("status_code")
        latency_ms = event.get("latency_ms")
        ttft_ms = event.get("ttft_ms")
        with self._lock:
            self.requests_total += 1
            self.saved_prompt_tokens += event.get("saved_prompt_tokens_est", 0)
            self.pressure_bypasses += int(event.get("pressure_bypass", False))
            self.reasoning_only_finals += int(event.get("reasoning_only_final", False))
            self.reasoning_only_recovered += int(event.get("reasoning_only_recovered", False))
            if "context" in event:
                self.last_context = {
                    **event["context"],
                    "native_usage": event.get("native_usage", {}),
                    **({"native_timings": event["native_timings"]} if "native_timings" in event else {}),
                    **(
                        {
                            "research_ms": event["research_ms"],
                            "research_cache_only": event["research_cache_only"],
                        }
                        if "research_ms" in event
                        else {}
                    ),
                }
            if event.get("stream"):
                self.requests_stream += 1
            if isinstance(status, int):
                key = str(status)
                self.by_status[key] = self.by_status.get(key, 0) + 1
                if status >= 400:
                    self.requests_error += 1
            if event.get("cancelled"):
                self.requests_cancelled += 1
            if isinstance(latency_ms, (int, float)):
                self.latency_ms_sum += float(latency_ms)
                self.latency_count += 1
            if isinstance(ttft_ms, (int, float)):
                self.last_ttft_ms = float(ttft_ms)

        if self._logger is not None:
            # Never log prompts, message content, or raw auth headers.
            self._logger.info(json.dumps(event, separators=(",", ":"), ensure_ascii=True))

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            avg_ms = (self.latency_ms_sum / self.latency_count) if self.latency_count else None
            return {
                "uptime_s": round(time.time() - self.started_at, 3),
                "requests_total": self.requests_total,
                "requests_stream": self.requests_stream,
                "requests_error": self.requests_error,
                "requests_rejected": self.requests_rejected,
                "requests_cancelled": self.requests_cancelled,
                "active_requests": self.active_requests,
                "queued_requests": self.queued_requests,
                "avg_latency_ms": round(avg_ms, 2) if avg_ms is not None else None,
                "last_ttft_ms": round(self.last_ttft_ms, 2) if self.last_ttft_ms is not None else None,
                "by_status": dict(self.by_status),
                "saved_prompt_tokens_est_total": self.saved_prompt_tokens,
                "pressure_bypasses": self.pressure_bypasses,
                "reasoning_only_finals": self.reasoning_only_finals,
                "reasoning_only_recovered": self.reasoning_only_recovered,
                "last_context": dict(self.last_context),
            }


_MetricsCollector = MetricsCollector
