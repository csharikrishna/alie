"""Configuration schema and YAML loader for ALIE Edge."""
from __future__ import annotations

from dataclasses import dataclass, fields
import hmac
import ipaddress
import math
import re
import os
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml

from ..zcode_compat import is_loopback_host

ENV_GATEWAY_API_KEY = "ALIE_EDGE_API_KEY"
ENV_UPSTREAM_API_KEY = "ALIE_EDGE_UPSTREAM_API_KEY"

_PRIVATE_REMOTE_NETWORKS = tuple(ipaddress.ip_network(n) for n in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10",
))


def private_remote_ipv4(host: str) -> str:
    """No public addresses, DNS, wildcard advertisements or implicit IPv6."""
    try:
        ip = ipaddress.IPv4Address(host)
    except (ValueError, TypeError) as exc:
        raise ValueError("Remote endpoint must be a literal private LAN or Tailscale IPv4 address") from exc
    if not any(ip in network for network in _PRIVATE_REMOTE_NETWORKS):
        raise ValueError("Remote endpoint must be a literal private LAN or Tailscale IPv4 address")
    return str(ip)


def valid_remote_key(value: str | None) -> bool:
    return isinstance(value, str) and bool(value) and all(33 <= ord(c) <= 126 for c in value)


def _extract_url_host(url: str) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError(f"upstream_base_url must use http or https scheme, got: {parsed.scheme!r}")
    if parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
        raise ValueError("upstream URL must not contain credentials, query or fragment")
    host = parsed.hostname
    if not host:
        raise ValueError(f"upstream_base_url is missing a hostname: {url!r}")
    return host


def normalize_upstream_urls(base_url: str) -> tuple[str, str]:
    """Return ``(v1_base_url, root_base_url)`` with trailing slashes removed."""
    cleaned = base_url.strip().rstrip("/")
    if cleaned.endswith("/v1"):
        return cleaned, cleaned[:-3]
    return f"{cleaned}/v1", cleaned


@dataclass(frozen=True)
class EdgeConfig:
    """Typed configuration for the ALIE Edge external-inference gateway."""

    # Network & auth
    host: str = "127.0.0.1"
    port: int = 8000
    allow_non_loopback: bool = False
    protect_diagnostics: bool = False  # local rehearsal can exercise remote auth parity
    upstream_base_url: str = "http://127.0.0.1:11434/v1"
    upstream_kind: str = "ollama"  # ollama or a pinned single-slot llama.cpp server
    runtime_model: str | None = None
    reasoning_profile: str = "legacy"  # legacy or qwen4
    upstream_api_key: str | None = None
    gateway_api_key: str | None = None

    # Scope defaults (used when x-alie-project-id / x-alie-session-id are absent)
    default_project_id: str | None = None
    default_session_id: str | None = None
    lock_project_scope: bool = False
    trust_opencode_session_header: bool = False

    # Feature flags (privacy-first / opt-in)
    offline_mode: bool = False
    enable_web_rag: bool = False
    web_research_mode: str = "auto"  # auto injection or visible native OpenCode tool
    research_deadline_s: float = 4.0
    research_early_exit: bool = False
    research_cache_ttl_s: float = 300.0
    research_fresh_ttl_s: float = 60.0
    research_cache_entries: int = 64
    research_cache_under_pressure: bool = False
    research_page_fetch: bool = True
    research_prune_history: bool = True
    searxng_url: str | None = None
    parallel_search: bool = False
    research_force_tool_choice: bool = False
    emit_research_in_reasoning: bool = True
    web_reasoning_effort: str | None = None
    auto_heal_context: bool = False
    recover_reasoning_only_final: bool = False
    enable_memory: bool = False
    enable_knowledge: bool = False

    # Concurrency & timeouts
    max_concurrent: int = 1
    max_queue: int = 2
    queue_timeout_s: float = 30.0
    request_timeout_s: float = 300.0
    health_timeout_s: float = 2.0
    sse_keepalive_s: float = 4.0
    max_body_bytes: int = 2 * 1024 * 1024

    # Upstream HTTP pool limits
    upstream_max_connections: int = 16
    upstream_max_keepalive: int = 8

    # Resident-model-aware resource thresholds (external-inference mode)
    soft_vram_free_mib: int = 512
    critical_vram_free_mib: int = 256
    soft_ram_free_mib: int = 3072
    critical_ram_free_mib: int = 2048

    soft_temp_c: float = 82.0
    critical_temp_c: float = 90.0

    # Explicit, workstation-only prompt optimization.
    compact_tool_descriptions: bool = False
    strict_core_tools: bool = False
    default_reasoning_effort: str | None = None

    # Context / evidence budgets
    web_evidence_max_tokens: int = 1000
    memory_max_tokens: int = 400
    context_window: int = 16384
    default_output_tokens: int = 1024
    context_safety_tokens: int = 512

    # Optional persistent SQLite+FTS5 memory DB path (used when enable_memory=True)
    memory_db_path: str | None = None

    # Privacy-safe rotating structured metrics log (optional)
    metrics_log_path: str | None = None
    metrics_max_bytes: int = 5 * 1024 * 1024
    metrics_backup_count: int = 3

    def __post_init__(self) -> None:
        self.validate()

    def validate(self) -> None:
        """Fail closed on invalid bounds or unsafe non-loopback configuration."""
        if not self.allow_non_loopback and not is_loopback_host(self.host):
            raise ValueError(
                f"Refusing non-loopback bind host {self.host!r}; set allow_non_loopback=True explicitly to override."
            )
        upstream_host = _extract_url_host(self.upstream_base_url)
        if not self.allow_non_loopback and not is_loopback_host(upstream_host):
            raise ValueError(
                f"Refusing non-loopback upstream host {upstream_host!r}; set allow_non_loopback=True explicitly to override."
            )
        if type(self.allow_non_loopback) is not bool:
            raise ValueError("allow_non_loopback must be a boolean")
        if type(self.protect_diagnostics) is not bool:
            raise ValueError("protect_diagnostics must be a boolean")
        if (self.allow_non_loopback or self.protect_diagnostics) and not valid_remote_key(self.gateway_api_key):
            raise ValueError(
                "Protected workstation requires a nonblank printable ASCII gateway_api_key (fail-closed)."
            )
        if self.upstream_kind not in ("ollama", "llamacpp"):
            raise ValueError("upstream_kind must be ollama or llamacpp")
        if self.runtime_model is not None and (not isinstance(self.runtime_model, str) or not self.runtime_model.strip()):
            raise ValueError("runtime_model must be a nonblank exact model ID")
        if self.upstream_kind == "llamacpp":
            if not self.runtime_model:
                raise ValueError("llamacpp requires an exact runtime_model")
            if self.max_concurrent != 1 or self.auto_heal_context:
                raise ValueError("llamacpp requires single-flight and no Ollama auto-heal")
            parsed = urlparse(self.upstream_root_url)
            if parsed.scheme != "http" or parsed.hostname != "127.0.0.1" or not parsed.port or parsed.path:
                raise ValueError("llamacpp requires http://127.0.0.1:<port>/v1")
        if self.reasoning_profile not in ("legacy", "qwen4"):
            raise ValueError("invalid reasoning_profile")
        for flag in ("research_early_exit", "research_cache_under_pressure"):
            if type(getattr(self, flag)) is not bool:
                raise ValueError(f"{flag} must be a boolean")
        if not (0 < self.research_fresh_ttl_s <= self.research_cache_ttl_s <= 3600):
            raise ValueError("research TTLs must satisfy 0 < fresh <= cache <= 3600")
        if type(self.research_cache_entries) is not int or not 1 <= self.research_cache_entries <= 256:
            raise ValueError("research_cache_entries must be in 1..256")
        if self.remote_bind:
            if self.host != "0.0.0.0":
                private_remote_ipv4(self.host)
            if not is_loopback_host(upstream_host):
                raise ValueError("A remote Edge listener requires a loopback upstream")
            if self.max_concurrent != 1:
                raise ValueError("Remote Edge requires single-flight max_concurrent=1")
        if not (1 <= int(self.port) <= 65535):
            raise ValueError(f"port must be in 1..65535, got {self.port}")
        if self.max_concurrent < 1:
            raise ValueError(f"max_concurrent must be >= 1, got {self.max_concurrent}")
        if self.max_queue < 0:
            raise ValueError(f"max_queue must be >= 0, got {self.max_queue}")
        if self.queue_timeout_s <= 0:
            raise ValueError(f"queue_timeout_s must be > 0, got {self.queue_timeout_s}")
        if self.request_timeout_s <= 0:
            raise ValueError(f"request_timeout_s must be > 0, got {self.request_timeout_s}")
        if self.health_timeout_s <= 0:
            raise ValueError(f"health_timeout_s must be > 0, got {self.health_timeout_s}")
        if self.sse_keepalive_s < 0:
            raise ValueError(f"sse_keepalive_s must be >= 0, got {self.sse_keepalive_s}")
        if self.max_body_bytes < 1024:
            raise ValueError(f"max_body_bytes must be >= 1024, got {self.max_body_bytes}")
        if self.upstream_max_connections < 1:
            raise ValueError(f"upstream_max_connections must be >= 1, got {self.upstream_max_connections}")
        if self.upstream_max_keepalive < 0:
            raise ValueError(f"upstream_max_keepalive must be >= 0, got {self.upstream_max_keepalive}")
        if self.critical_vram_free_mib > self.soft_vram_free_mib:
            raise ValueError("critical_vram_free_mib must be <= soft_vram_free_mib")
        if self.critical_ram_free_mib > self.soft_ram_free_mib:
            raise ValueError("critical_ram_free_mib must be <= soft_ram_free_mib")
        if not (math.isfinite(self.soft_temp_c) and math.isfinite(self.critical_temp_c)
                and 0 < self.soft_temp_c <= self.critical_temp_c <= 100):
            raise ValueError("temperature thresholds must satisfy 0 < soft <= critical <= 100")
        for flag in ("strict_core_tools", "emit_research_in_reasoning", "auto_heal_context", "recover_reasoning_only_final"):
            if type(getattr(self, flag)) is not bool:
                raise ValueError(f"{flag} must be a boolean")
        if self.auto_heal_context and self.max_concurrent != 1:
            raise ValueError("auto_heal_context requires max_concurrent=1")
        for effort in (self.web_reasoning_effort, self.default_reasoning_effort):
            if effort is not None:
                self.normalize_reasoning(effort)
        if self.trust_opencode_session_header and not self.lock_project_scope:
            raise ValueError("OpenCode session header requires a locked project scope")
        if self.lock_project_scope and not self.default_project_id:
            raise ValueError("lock_project_scope requires default_project_id")
        for scope in (self.default_project_id, self.default_session_id):
            if scope is not None and not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", scope):
                raise ValueError("invalid default scope")
        if self.web_research_mode not in ("auto", "visible"):
            raise ValueError("web_research_mode must be auto or visible")
        if not math.isfinite(self.research_deadline_s) or not 0.3 <= self.research_deadline_s <= 10:
            raise ValueError("research_deadline_s must be in 0.3..10 seconds")
        if self.searxng_url is not None:
            from .research import validate_searxng_url
            validate_searxng_url(self.searxng_url)
        if self.research_force_tool_choice and self.web_research_mode != "visible":
            raise ValueError("research_force_tool_choice requires visible mode")
        if self.web_evidence_max_tokens < 0:
            raise ValueError("web_evidence_max_tokens must be >= 0")
        if self.memory_max_tokens < 0:
            raise ValueError("memory_max_tokens must be >= 0")
        if self.default_output_tokens < 1 or self.context_safety_tokens < 0 or self.default_output_tokens + self.context_safety_tokens >= self.context_window:
            raise ValueError("output and safety token budgets must fit context_window")
        if self.context_window < 512:
            raise ValueError(f"context_window must be >= 512, got {self.context_window}")
        if self.metrics_max_bytes < 1024:
            raise ValueError(f"metrics_max_bytes must be >= 1024, got {self.metrics_max_bytes}")
        if self.metrics_backup_count < 0:
            raise ValueError(f"metrics_backup_count must be >= 0, got {self.metrics_backup_count}")

    def matches_runtime_model(self, value: Any) -> bool:
        if self.runtime_model is None:
            return True
        if not isinstance(value, str):
            return False
        if self.upstream_kind == "ollama":
            # Ollama's native list uses :latest even if requested without tag.
            def canonical(name: str) -> str:
                return name if ":" in name else name + ":latest"
            return canonical(value) == canonical(self.runtime_model)
        return value == self.runtime_model

    def normalize_reasoning(self, value: Any) -> str:
        if self.reasoning_profile == "qwen4":
            if value == "none":
                return "off"
            if value in ("off", "low", "high", "xhigh"):
                return value
        elif value in ("none", "low", "medium", "high"):
            return value
        raise ValueError("Unsupported reasoning_effort for configured reasoning_profile")

    @property
    def remote_bind(self) -> bool:
        return not is_loopback_host(self.host)

    @property
    def upstream_v1_url(self) -> str:
        return normalize_upstream_urls(self.upstream_base_url)[0]

    @property
    def upstream_root_url(self) -> str:
        return normalize_upstream_urls(self.upstream_base_url)[1]

    @property
    def auth_enabled(self) -> bool:
        return bool(self.gateway_api_key)

    def verify_gateway_api_key(self, provided: str | None) -> bool:
        """Constant-time check for gateway Bearer token when configured."""
        expected = self.gateway_api_key
        if not expected:
            return True
        if not provided:
            return False
        return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))

    def safe_summary(self) -> dict[str, Any]:
        """Return a redacted summary safe for /status and structured logs."""
        return {
            "host": self.host,
            "port": self.port,
            "allow_non_loopback": self.allow_non_loopback,
            "protect_diagnostics": self.protect_diagnostics,
            "upstream_base_url": self.upstream_v1_url,
            "upstream_kind": self.upstream_kind,
            "runtime_model": self.runtime_model,
            "reasoning_profile": self.reasoning_profile,
            "auth_enabled": self.auth_enabled,
            "upstream_api_key_set": bool(self.upstream_api_key),
            "offline_mode": self.offline_mode,
            "enable_web_rag": self.enable_web_rag,
            "web_research_mode": self.web_research_mode,
            "research_deadline_s": self.research_deadline_s,
            "research_early_exit": self.research_early_exit,
            "research_cache_ttl_s": self.research_cache_ttl_s,
            "research_fresh_ttl_s": self.research_fresh_ttl_s,
            "research_cache_entries": self.research_cache_entries,
            "research_cache_under_pressure": self.research_cache_under_pressure,
            "research_page_fetch": self.research_page_fetch,
            "research_prune_history": self.research_prune_history,
            "searxng_configured": bool(self.searxng_url),
            "parallel_search": self.parallel_search,
            "research_force_tool_choice": self.research_force_tool_choice,
            "enable_memory": self.enable_memory,
            "enable_knowledge": self.enable_knowledge,
            "max_concurrent": self.max_concurrent,
            "max_queue": self.max_queue,
            "queue_timeout_s": self.queue_timeout_s,
            "request_timeout_s": self.request_timeout_s,
            "max_body_bytes": self.max_body_bytes,
            "soft_vram_free_mib": self.soft_vram_free_mib,
            "critical_vram_free_mib": self.critical_vram_free_mib,
            "soft_ram_free_mib": self.soft_ram_free_mib,
            "critical_ram_free_mib": self.critical_ram_free_mib,
            "soft_temp_c": self.soft_temp_c,
            "critical_temp_c": self.critical_temp_c,
            "compact_tool_descriptions": self.compact_tool_descriptions,
            "strict_core_tools": self.strict_core_tools,
            "auto_heal_context": self.auto_heal_context,
            "emit_research_in_reasoning": self.emit_research_in_reasoning,
            "web_reasoning_effort": self.web_reasoning_effort,
            "recover_reasoning_only_final": self.recover_reasoning_only_final,
            "default_reasoning_effort": self.default_reasoning_effort,
            "project_scope_configured": bool(self.default_project_id),
            "lock_project_scope": self.lock_project_scope,
            "trust_opencode_session_header": self.trust_opencode_session_header,
            "web_evidence_max_tokens": self.web_evidence_max_tokens,
            "memory_max_tokens": self.memory_max_tokens,
            "context_window": self.context_window,
            "default_output_tokens": self.default_output_tokens,
            "context_safety_tokens": self.context_safety_tokens,
            "memory_db_path_set": bool(self.memory_db_path),
        }


def split_workstation_settings(project_id: str, memory_db_path: str, *, fast_research: bool) -> dict[str, Any]:
    """Shared strict host settings for private remote and loopback rehearsals."""
    return {
        "protect_diagnostics": True, "default_project_id": project_id,
        "default_session_id": None, "lock_project_scope": True, "trust_opencode_session_header": True,
        "max_concurrent": 1, "auto_heal_context": False,
        "web_research_mode": "auto", "enable_memory": True, "memory_db_path": memory_db_path,
        "strict_core_tools": True, "compact_tool_descriptions": True,
        "recover_reasoning_only_final": True, "web_reasoning_effort": "none",
        "research_early_exit": fast_research, "research_cache_under_pressure": fast_research,
    }


_VALID_FIELD_NAMES = frozenset(f.name for f in fields(EdgeConfig))


def load_config(
    path: str | Path | None = None,
    overrides: dict[str, Any] | None = None,
) -> EdgeConfig:
    """Load EdgeConfig from optional YAML file, env vars, and explicit overrides."""
    data: dict[str, Any] = {}

    if path is not None:
        cfg_path = Path(path)
        raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
        if raw is None:
            raw = {}
        if not isinstance(raw, dict):
            raise ValueError(f"Config file {cfg_path} must contain a YAML mapping.")
        unknown = sorted(set(raw.keys()) - _VALID_FIELD_NAMES)
        if unknown:
            raise ValueError(f"Unknown config key(s) in {cfg_path}: {', '.join(unknown)}")
        data.update(raw)

    # Environment fallbacks (only applied when not explicitly set in YAML).
    if not data.get("gateway_api_key"):
        env_gw = os.environ.get(ENV_GATEWAY_API_KEY)
        if env_gw:
            data["gateway_api_key"] = env_gw
    if not data.get("upstream_api_key"):
        env_up = os.environ.get(ENV_UPSTREAM_API_KEY)
        if env_up:
            data["upstream_api_key"] = env_up

    if overrides:
        for k, v in overrides.items():
            if k not in _VALID_FIELD_NAMES:
                raise ValueError(f"Unknown config override key: {k!r}")
            if v is not None:
                data[k] = v

    return EdgeConfig(**data)
