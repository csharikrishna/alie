"""FastAPI application factory for the ALIE Edge external-Ollama gateway."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import inspect
import json
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import re
import threading
import time
from typing import Any
import uuid

import anyio

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse

from ..zcode_compat import _extract_clean_user_query
from .config import EdgeConfig
from .dashboard import dashboard_response
from .context import estimate_prompt_tokens, remaining_context
from .governor import AdmissionRejected, ResourceGovernor
from .memory import ProjectMemoryStore
from .proxy import InferenceProvider, create_provider, UpstreamError, sse_with_keepalive
from .router import StateGateRouter, factual_web_turn
from .webrag import AdaptiveWebRAG, public_research_query
from .research import ParallelResearch, prune_previous_research
from .activity import ResearchActivity
from .workstation import CompletionObserver, compact_tools, prompt_breakdown, restrict_core_tools

_SCOPE_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_OLLAMA_CTX_RE = re.compile(r"request \((\d+) tokens\) exceeds the available context size \((\d+) tokens\)")


def _context_mismatch_message(model: str | None, actual: int, expected: int) -> str:
    label = model or "model"
    return (
        f"Ollama loaded '{label}' with context_length={actual}, "
        f"but ALIE Edge requires {expected}. Verify the selected model Modelfile num_ctx and restart the configured upstream."
    )


def _rewrite_upstream_ctx_mismatch(
    status_code: int,
    body: bytes | None,
    *,
    model: str | None,
    expected_window: int,
) -> JSONResponse | None:
    """Convert Ollama context-window drift (e.g. 8192 vs 16384) to 503.

    Prevents OpenCode Web from entering an infinite auto-compaction loop when
    Ollama Desktop silently reloads a model with a smaller default context.
    """
    if status_code != 400 or not body:
        return None
    text = body.decode("utf-8", errors="ignore")
    match = _OLLAMA_CTX_RE.search(text)
    if not match:
        return None
    actual_ctx = int(match.group(2))
    if actual_ctx >= expected_window:
        return None
    return _error_response(
        503,
        _context_mismatch_message(model, actual_ctx, expected_window),
        error_type="upstream_context_mismatch",
    )


def _extract_bearer_token(request: Request) -> str | None:
    auth = request.headers.get("authorization")
    if not auth:
        return None
    parts = auth.split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return None


def _resolve_scope(request: Request, config: EdgeConfig) -> tuple[str | None, str | None]:
    """Extract validated ``(project_id, session_id)`` from headers or fall back safely."""
    raw_project = request.headers.get("x-alie-project-id")
    raw_session = request.headers.get("x-alie-session-id")
    if raw_session is None and config.trust_opencode_session_header:
        # OpenCode v1.19.6 emits this natively for every provider. Only
        # accept it in an explicitly locked, single-project gateway.
        raw_session = request.headers.get("x-opencode-session-id")

    project_id = config.default_project_id
    if raw_project is not None:
        candidate = raw_project.strip()
        if not _SCOPE_RE.match(candidate):
            raise HTTPException(status_code=400, detail="Invalid x-alie-project-id header.")
        if config.lock_project_scope and candidate != config.default_project_id:
            raise HTTPException(status_code=403, detail="Project scope does not match this gateway.")
        project_id = candidate

    session_id = config.default_session_id
    if raw_session is not None:
        candidate = raw_session.strip()
        if not _SCOPE_RE.match(candidate):
            raise HTTPException(status_code=400, detail="Invalid x-alie-session-id header.")
        session_id = candidate

    return project_id, session_id


def _require_project_scope(project_id: str | None) -> str:
    if not project_id:
        raise HTTPException(status_code=400, detail="Explicit project scope required for memory operations.")
    return project_id


@asynccontextmanager
async def _watch_disconnect(request: Request) -> AsyncIterator[None]:
    owner = asyncio.current_task()

    async def monitor() -> None:
        while True:
            message = await request.receive()
            if message["type"] == "http.disconnect":
                if owner is not None:
                    owner.cancel()
                return

    task = asyncio.create_task(monitor())
    try:
        yield
    finally:
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass


async def _maybe_await(value: Any) -> Any:
    if inspect.isawaitable(value):
        return await value
    return value


async def _call_async(fn: Any, *args: Any, **kwargs: Any) -> Any:
    if inspect.iscoroutinefunction(fn):
        return await fn(*args, **kwargs)
    return await asyncio.to_thread(fn, *args, **kwargs)


def _extract_last_user_text(messages: Any) -> str:
    """Best-effort extraction of the latest user message text for retrieval hooks."""
    if not isinstance(messages, list):
        return ""
    for msg in reversed(messages):
        if not isinstance(msg, dict) or msg.get("role") != "user":
            continue
        content = msg.get("content")
        if isinstance(content, str):
            return content
        if isinstance(content, list):
            parts: list[str] = []
            for item in content:
                if isinstance(item, dict) and item.get("type") == "text" and isinstance(item.get("text"), str):
                    parts.append(item["text"])
            if parts:
                return "\n".join(parts)
    return ""


def _inject_user_context(messages: list[dict[str, Any]], text: str) -> list[dict[str, Any]]:
    """Temporarily prepend formatted untrusted context to the last user message copy.

    Never elevates untrusted memory/evidence into ``role: "system"``.
    """
    cleaned = text.strip()
    if not cleaned:
        return messages
    copied = list(messages)
    for idx in range(len(copied) - 1, -1, -1):
        msg = copied[idx]
        if not isinstance(msg, dict) or msg.get("role") != "user":
            continue
        new_msg = dict(msg)
        content = new_msg.get("content")
        if isinstance(content, str):
            new_msg["content"] = f"{cleaned}\n\n{content}" if content else cleaned
        elif isinstance(content, list):
            new_msg["content"] = [{"type": "text", "text": cleaned}, *content]
        else:
            new_msg["content"] = cleaned
        copied[idx] = new_msg
        return copied
    return copied


def _serialize_item(item: Any) -> Any:
    to_dict = getattr(item, "to_dict", None)
    if callable(to_dict):
        return to_dict()
    return item


class _MetricsCollector:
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
                self.last_context = {**event["context"], "native_usage": event.get("native_usage", {}),
                                     **({"native_timings": event["native_timings"]} if "native_timings" in event else {}),
                                     **({"research_ms": event["research_ms"], "research_cache_only": event["research_cache_only"]} if "research_ms" in event else {})}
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


def _error_response(status_code: int, message: str, error_type: str = "gateway_error") -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"message": message, "type": error_type, "code": status_code}},
    )


def _admission_rejected_response(exc: AdmissionRejected) -> JSONResponse:
    status_code = 429 if exc.reason in {"queue_full", "queue_timeout"} else 503
    return JSONResponse(
        status_code=status_code,
        content={
            "error": {
                "message": str(exc),
                "type": "admission_rejected",
                "reason": exc.reason,
                "pressure": exc.pressure,
                "code": status_code,
            }
        },
    )


def _upstream_error_response(exc: UpstreamError) -> Response:
    if exc.body:
        return Response(
            content=exc.body,
            status_code=exc.status_code,
            media_type=exc.content_type.split(";", 1)[0].strip() or "application/json",
        )
    return _error_response(exc.status_code, exc.message, error_type="upstream_error")


def create_edge_app(
    config: EdgeConfig,
    provider: InferenceProvider | None = None,
    governor: Any | None = None,
    router: Any | None = None,
    webrag: Any | None = None,
    memory: Any | None = None,
) -> FastAPI:
    """Create the FastAPI gateway app wired to governor, router, webrag, and memory."""
    edge_provider: InferenceProvider = provider if provider is not None else create_provider(config)
    edge_governor: Any = (
        governor
        if governor is not None
        else ResourceGovernor(
            max_concurrent=config.max_concurrent,
            max_queue=config.max_queue,
            queue_timeout_s=config.queue_timeout_s,
            soft_vram_free_mib=config.soft_vram_free_mib,
            critical_vram_free_mib=config.critical_vram_free_mib,
            soft_ram_free_mib=config.soft_ram_free_mib,
            critical_ram_free_mib=config.critical_ram_free_mib,
            soft_temp_c=config.soft_temp_c,
            critical_temp_c=config.critical_temp_c,
        )
    )
    edge_router: Any = (
        router
        if router is not None
        else StateGateRouter(
            enable_web_rag=config.enable_web_rag,
            enable_memory=config.enable_memory,
            enable_knowledge=config.enable_knowledge,
            offline_mode=config.offline_mode,
        )
    )
    edge_webrag: Any = (
        webrag
        if webrag is not None
        else AdaptiveWebRAG(
            hard_max_tokens=max(1, config.web_evidence_max_tokens),
            target_tokens=max(1, min(700, config.web_evidence_max_tokens)),
            offline_mode=config.offline_mode,
            ttl_s=config.research_cache_ttl_s, fresh_ttl_s=config.research_fresh_ttl_s,
            max_cache_entries=config.research_cache_entries,
            fetch_deadline_s=config.research_deadline_s + 0.15,
            fetcher=ParallelResearch(searxng_url=config.searxng_url,
                                     deadline_s=config.research_deadline_s,
                                     page_fetch=config.research_page_fetch, parallel_search=config.parallel_search,
                                     early_exit=config.research_early_exit),
        )
    )
    owns_memory = False
    edge_memory: Any | None = memory
    if edge_memory is None and config.enable_memory and config.memory_db_path:
        edge_memory = ProjectMemoryStore(config.memory_db_path)
        owns_memory = True

    metrics = _MetricsCollector(config)
    activity = ResearchActivity()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            aclose = getattr(edge_provider, "aclose", None)
            if callable(aclose):
                await _maybe_await(aclose())
            if owns_memory and edge_memory is not None:
                close_mem = getattr(edge_memory, "close", None)
                if callable(close_mem):
                    close_mem()

    app = FastAPI(title="ALIE Edge Gateway", version="0.1.0", lifespan=lifespan,
                  **({"docs_url": None, "redoc_url": None, "openapi_url": None}
                     if config.remote_bind or config.protect_diagnostics else {}))
    app.state.config = config
    app.state.provider = edge_provider
    app.state.governor = edge_governor
    app.state.router = edge_router
    app.state.webrag = edge_webrag
    app.state.memory = edge_memory
    app.state.metrics = metrics
    app.state.research_activity = activity

    async def require_auth(request: Request) -> None:
        if not config.auth_enabled:
            return
        token = _extract_bearer_token(request)
        if not config.verify_gateway_api_key(token):
            raise HTTPException(status_code=401, detail="Invalid or missing Bearer token.",
                                headers={"WWW-Authenticate": "Bearer"})

    async def read_bounded_body(request: Request) -> bytes:
        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                if int(content_length) > config.max_body_bytes:
                    raise HTTPException(
                        status_code=413,
                        detail=f"Request body exceeds max_body_bytes ({config.max_body_bytes}).",
                    )
            except ValueError:
                raise HTTPException(status_code=400, detail="Invalid Content-Length header.")

        chunks: list[bytes] = []
        total = 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > config.max_body_bytes:
                raise HTTPException(
                    status_code=413,
                    detail=f"Request body exceeds max_body_bytes ({config.max_body_bytes}).",
                )
            chunks.append(chunk)
        return b"".join(chunks)

    def _record_gov_success() -> None:
        fn = getattr(edge_governor, "record_success", None)
        if callable(fn):
            fn()

    def _record_gov_failure() -> None:
        fn = getattr(edge_governor, "record_failure", None)
        if callable(fn):
            fn()

    @asynccontextmanager
    async def acquire_slot(request_id: str) -> AsyncIterator[Any]:
        cm = edge_governor.acquire(request_id=request_id)
        if hasattr(cm, "__aenter__"):
            metrics.queued_requests += 1
            entered = False
            try:
                lease = await cm.__aenter__()
                entered = True
            finally:
                metrics.queued_requests = max(0, metrics.queued_requests - 1)
            metrics.active_requests += 1
            try:
                yield lease
            finally:
                metrics.active_requests = max(0, metrics.active_requests - 1)
                if entered:
                    await cm.__aexit__(None, None, None)
            return
        metrics.queued_requests += 1
        try:
            lease = await _maybe_await(cm)
        finally:
            metrics.queued_requests = max(0, metrics.queued_requests - 1)
        metrics.active_requests += 1
        try:
            yield lease
        finally:
            metrics.active_requests = max(0, metrics.active_requests - 1)
            rel = getattr(edge_governor, "release", None)
            if callable(rel):
                await _maybe_await(rel(lease))

    remote_auth = [Depends(require_auth)] if config.remote_bind or config.protect_diagnostics else []

    @app.get("/health", dependencies=remote_auth)
    async def health() -> JSONResponse:
        upstream = await edge_provider.health()
        status_code = 200 if upstream.get("ok") else 503
        return JSONResponse(
            status_code=status_code,
            content={"status": "ok" if upstream.get("ok") else "degraded", "upstream": upstream},
        )

    @app.get("/ready", dependencies=remote_auth)
    async def ready(request: Request) -> JSONResponse:
        if config.remote_bind or config.protect_diagnostics:
            _resolve_scope(request, config)
        upstream = await edge_provider.health()
        gov_ok = True
        gov_info: dict[str, Any] = {}

        is_open_fn = getattr(edge_governor, "is_circuit_open", None)
        if callable(is_open_fn):
            circuit_open = bool(is_open_fn())
            gov_info["circuit_open"] = circuit_open
            if circuit_open:
                gov_ok = False

        snap_fn = getattr(edge_governor, "snapshot", None)
        if callable(snap_fn):
            snap = await asyncio.to_thread(snap_fn) if not inspect.iscoroutinefunction(snap_fn) else await snap_fn()
            if isinstance(snap, dict):
                pressure = snap.get("pressure")
                gov_info["pressure"] = pressure
                for key in ("pressure_reasons", "ram_free_mib", "vram_free_mib", "gpu_temp_c", "backend"):
                    if key in snap:
                        gov_info[key] = snap[key]
                if pressure == "critical":
                    gov_ok = False
        elif callable(getattr(edge_governor, "status", None)):
            raw_gov = await _maybe_await(edge_governor.status())
            if isinstance(raw_gov, dict):
                gov_info.update(raw_gov)
                if raw_gov.get("ready") is False:
                    gov_ok = False

        is_ready = bool(upstream.get("ok")) and gov_ok
        body: dict[str, Any] = {"ready": is_ready, "upstream": upstream}
        if gov_info:
            body["governor"] = gov_info
        loaded_fn = getattr(edge_provider, "loaded_models", None)
        if callable(loaded_fn):
            loaded = (await loaded_fn(force=True) if config.runtime_model is not None and config.upstream_kind == "ollama"
                      else await loaded_fn())
            if loaded:
                body["loaded_models"] = loaded
                mismatches = {name: ctx for name, ctx in loaded.items() if ctx < config.context_window
                              and config.matches_runtime_model(name)}
                if mismatches:
                    body["context_mismatch"] = True
                    body["context_mismatches"] = mismatches
                    body["ready"] = False
                    is_ready = False
        return JSONResponse(status_code=200 if is_ready else 503, content=body)

    @app.get("/v1/models", dependencies=[Depends(require_auth)])
    async def list_models() -> Response:
        try:
            resp = await edge_provider.list_models()
        except UpstreamError as exc:
            return _upstream_error_response(exc)
        if config.runtime_model is not None and resp.status_code == 200:
            try:
                data = json.loads(resp.body)
                models = data["data"]
                matches = [item for item in models if isinstance(item, dict) and config.matches_runtime_model(item.get("id"))]
                if len(matches) != 1:
                    raise ValueError("Pinned model unavailable")
            except (ValueError, TypeError, KeyError):
                return _error_response(503, "Configured model not advertised by upstream.", "upstream_model_mismatch")
            return JSONResponse({"object": "list", "data": [{**matches[0], "id": config.runtime_model}]})
        media_type = resp.headers.get("content-type", "application/json").split(";", 1)[0].strip()
        return Response(content=resp.body, status_code=resp.status_code, media_type=media_type)

    @app.post("/v1/chat/completions", dependencies=[Depends(require_auth)])
    async def chat_completions(request: Request) -> Response:
        incoming_id = request.headers.get("x-request-id", "")
        request_id = incoming_id if _SCOPE_RE.fullmatch(incoming_id) else uuid.uuid4().hex
        started = time.perf_counter()
        project_id, session_id = _resolve_scope(request, config)
        raw_body = await read_bounded_body(request)

        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
            return _error_response(400, "Request body must be valid UTF-8 JSON.", error_type="invalid_request_error")

        if not isinstance(payload, dict):
            return _error_response(400, "Request body must be a JSON object.", error_type="invalid_request_error")

        is_stream = bool(payload.get("stream", False))
        model = payload.get("model") if isinstance(payload.get("model"), str) else None
        if config.runtime_model is not None:
            if model != config.runtime_model:
                return _error_response(400, "Model must match the configured runtime_model.", "invalid_request_error")
            # Do not reserve an estimated output budget and then forward an
            # unbounded or conflicting cap. Single pinned workstation only.
            caps = {key: payload[key] for key in ("max_tokens", "max_completion_tokens")
                    if payload.get(key) is not None}
            if (any(type(value) is not int or not 1 <= value <= config.default_output_tokens
                    for value in caps.values()) or len(set(caps.values())) > 1):
                return _error_response(400, "Output cap must be consistent and within the workstation budget.", "invalid_request_error")
            cap = next(iter(caps.values()), config.default_output_tokens)
            # Normalize to one OpenAI cap for both supported runtimes.
            payload.pop("max_completion_tokens", None)
            payload["max_tokens"] = cap
        if config.reasoning_profile == "qwen4" and "reasoning_effort" in payload:
            try:
                payload["reasoning_effort"] = config.normalize_reasoning(payload["reasoning_effort"])
            except ValueError as exc:
                return _error_response(400, str(exc), "invalid_request_error")
        messages = payload.get("messages")
        route_name: str | None = None
        research_trace: str | None = None

        def context_left(candidate: dict[str, Any]) -> int:
            return remaining_context(candidate, window=config.context_window,
                                     default_output=config.default_output_tokens,
                                     safety=config.context_safety_tokens)

        try:
            original_estimate = estimate_prompt_tokens(payload)
            compacted_count = 0
            pruned_research = 0
            removed_tools = 0
            original_breakdown = prompt_breakdown(payload)
            original_tool_costs = original_breakdown["tool_costs"]
            if config.strict_core_tools:
                try:
                    payload, removed_tools = restrict_core_tools(payload, visible_search=(
                        config.enable_web_rag and not config.offline_mode and config.web_research_mode == "visible"))
                except ValueError as exc:
                    return _error_response(400, str(exc), "invalid_request_error")
            if config.enable_web_rag and config.web_research_mode == "visible" and config.research_prune_history:
                payload, pruned_research = prune_previous_research(payload)
                messages = payload.get("messages")
            if config.compact_tool_descriptions:
                payload, compacted_count = compact_tools(payload)
            explicit_reasoning = "reasoning_effort" in payload
            if config.default_reasoning_effort is not None:
                payload.setdefault("reasoning_effort", config.normalize_reasoning(config.default_reasoning_effort))
            forwarded_estimate = estimate_prompt_tokens(payload) if compacted_count or pruned_research or removed_tools else original_estimate
            output = payload.get("max_completion_tokens", payload.get("max_tokens", config.default_output_tokens))
            if type(output) is not int or output < 1:
                output = config.default_output_tokens
            initial_remaining = config.context_window - config.context_safety_tokens - output - forwarded_estimate
            saved = max(0, original_estimate - forwarded_estimate)
            breakdown = prompt_breakdown(payload) if compacted_count or pruned_research or removed_tools else original_breakdown
            breakdown.update({"before_tokens_est": original_estimate,
                              "saved_tokens_est": saved,
                              "compacted_tools": compacted_count,
                              "removed_tools": removed_tools,
                              "original_tool_costs": original_tool_costs,
                              "pruned_research_outputs": pruned_research,
                              "remaining_tokens_est": initial_remaining})
        except (UnicodeEncodeError, RecursionError):
            return _error_response(400, "Invalid message encoding or nesting.", "invalid_request_error")
        if initial_remaining < 0:
            metrics.record({
                "request_id": request_id,
                "model": model,
                "project_id": project_id,
                "stream": bool(payload.get("stream")),
                "status_code": 400,
                "rejected": True,
                "reason": "context_length_exceeded",
                "context": breakdown,
                "saved_prompt_tokens_est": saved,
                "total_ms": round((time.perf_counter() - started) * 1000, 2),
            })
            return _error_response(400, "Estimated context limit exceeded. Compact the session or reduce tool/file context.", "context_length_exceeded")

        async def prepare_payload(lease: Any) -> JSONResponse | None:
            nonlocal messages, payload, route_name, research_trace
            # Passive verification and optional reload happen only after admission.
            ctx_fn = getattr(edge_provider, "loaded_context_length", None)
            if config.upstream_kind == "llamacpp":
                loaded_ctx = await ctx_fn(model) if callable(ctx_fn) else None
                if type(loaded_ctx) is not int or loaded_ctx < config.context_window:
                    return _error_response(503, "llama.cpp native context/model verification failed; check /props and single-slot server.", "upstream_context_mismatch")
            elif callable(ctx_fn) and model:
                loaded_ctx = await ctx_fn(model)
                if isinstance(loaded_ctx, int) and 0 < loaded_ctx < config.context_window:
                    heal_fn = getattr(edge_provider, "ensure_context_length", None)
                    if config.auto_heal_context and callable(heal_fn) and getattr(lease, "pressure", None) == "normal":
                        healed_ctx = await heal_fn(model, config.context_window)
                        if isinstance(healed_ctx, int) and healed_ctx >= config.context_window:
                            loaded_ctx = healed_ctx
                    if loaded_ctx < config.context_window:
                        metrics.requests_rejected += 1
                        metrics.record({
                            "request_id": request_id,
                            "model": model,
                            "project_id": project_id,
                            "stream": is_stream,
                            "status_code": 503,
                            "rejected": True,
                            "reason": "upstream_context_mismatch",
                            "loaded_context_length": loaded_ctx,
                            "expected_context_window": config.context_window,
                            "context": breakdown,
                            "saved_prompt_tokens_est": saved,
                            "total_ms": round((time.perf_counter() - started) * 1000, 2),
                        })
                        return _error_response(
                            503,
                            _context_mismatch_message(model, loaded_ctx, config.context_window),
                            error_type="upstream_context_mismatch",
                        )
            pressure = getattr(lease, "pressure", None)
            base_event["pressure_bypass"] = pressure == "soft" and (
                config.enable_web_rag or config.enable_memory)
            base_event["pressure"] = pressure or "unknown"
            cache_only = bool(pressure == "soft" and config.research_cache_under_pressure
                              and config.web_research_mode == "auto" and isinstance(edge_webrag, AdaptiveWebRAG))
            allow_optional_retrieval = pressure in (None, "normal") or cache_only
            # Skip routing and all retrieval if no enrichment can fit.
            allow_optional_retrieval = allow_optional_retrieval and initial_remaining >= 96
            original_payload = payload
            factual_web = False

            # StateGateRouter (deterministic, zero LLM calls, inspects last user message only).
            if isinstance(messages, list):
                decide_fn = getattr(edge_router, "decide", None)
                if callable(decide_fn):
                    decision = await _maybe_await(
                        decide_fn(
                            messages,
                            project_id=project_id,
                            allow_optional_retrieval=allow_optional_retrieval,
                        )
                    )
                    route_name = getattr(decision, "route", None) or (
                        decision.get("route") if isinstance(decision, dict) else None
                    )

                if cache_only and route_name != "WEB":
                    route_name = "DIRECT"

                # In visible mode the native tool event belongs to OpenCode,
                # not the gateway. Steer the model only; NEVER prefetch the same
                # evidence invisibly. Preserve an explicit client tool_choice.
                if route_name == "WEB" and config.web_research_mode == "visible":
                    tools = payload.get("tools")
                    has_tool = isinstance(tools, list) and any(
                        isinstance(t, dict) and t.get("type") == "function"
                        and isinstance(t.get("function"), dict)
                        and t["function"].get("name") == "alie_web_search"
                        for t in tools
                    )
                    if has_tool and payload.get("tool_choice") != "none":
                        hint = ("[ALIE route: live research] Call alie_web_search once with a short "
                                "public search query, then answer using returned citations. "
                                "Never include private code, paths, keys or personal data.")
                        candidate = {**payload, "messages": _inject_user_context(messages, hint)}
                        if config.research_force_tool_choice and payload.get("tool_choice") in (None, "auto"):
                            candidate["tool_choice"] = {"type": "function", "function": {"name": "alie_web_search"}}
                        if context_left(candidate) >= 0:
                            payload, messages = candidate, candidate["messages"]
                            route_name = "WEB_TOOL"
                        else:
                            route_name = "WEB_TOOL_CONTEXT_LIMIT"
                    else:
                        route_name = "WEB_TOOL_UNAVAILABLE"
                        candidate = {**payload, "messages": _inject_user_context(
                            messages, "[ALIE: live research tool unavailable. Do not claim current facts were verified.]")}
                        if context_left(candidate) >= 0:
                            payload, messages = candidate, candidate["messages"]

                # AdaptiveWebRAG: strictly opt-in, disabled in offline_mode, non-destructive copy.
                if (
                    route_name == "WEB"
                    and config.web_research_mode == "auto"
                    and config.enable_web_rag
                    and config.web_evidence_max_tokens > 0
                    and not config.offline_mode
                    and edge_webrag is not None
                    and callable(getattr(edge_webrag, "retrieve", None))
                    and callable(getattr(edge_webrag, "inject_evidence", None))
                ):
                    user_query = _extract_clean_user_query(_extract_last_user_text(messages))
                    if user_query:
                        factual_web = factual_web_turn(user_query)
                        research_started = time.perf_counter()
                        activity.record(project_id, session_id, request_id, {"phase": "admission"})
                        kwargs = {"project_id": project_id, "session_id": session_id}
                        if isinstance(edge_webrag, AdaptiveWebRAG):
                            kwargs["cache_only"] = cache_only
                            kwargs["progress"] = lambda event: activity.record(project_id, session_id, request_id, event)
                        records = await asyncio.to_thread(edge_webrag.retrieve, user_query, **kwargs)
                        research_ms = round((time.perf_counter() - research_started) * 1000, 1)
                        base_event["research_ms"] = research_ms
                        base_event["research_cache_only"] = cache_only
                        activity.record(project_id, session_id, request_id, {
                            "phase": "finished", "status": "ok" if records else "no_evidence",
                            "count": len(records), "elapsed_ms": research_ms,
                            "sources": [{"url": rec.source_url, "kind": rec.evidence_kind, "provider": rec.provider} for rec in records],
                        })
                        if records:
                            # Preserve complete citations; drop lowest-ranked records
                            # rather than dropping all evidence on a near-full context.
                            for count in range(len(records), 0, -1):
                                candidate = {**payload, "messages": edge_webrag.inject_evidence(messages, records[:count])}
                                if cache_only:
                                    candidate["messages"] = _inject_user_context(candidate["messages"],
                                        "[ALIE: cached public evidence within its TTL; no new network lookup. Cite it accordingly.]")
                                if context_left(candidate) >= 0:
                                    payload = candidate
                                    messages = payload["messages"]
                                    base_event["evidence_records"] = count
                                    label = "ALIE Web Cache (soft pressure)" if cache_only else "ALIE Web Research"
                                    lines = [f"[{label} • {research_ms:.0f} ms • {count} sources]"]
                                    for rec in records[:count]:
                                        prov = getattr(rec, "provider", "web")
                                        kind = getattr(rec, "evidence_kind", "snippet")
                                        lines.append(f"• {prov} ({kind}): {rec.source_url}")
                                    if config.emit_research_in_reasoning:
                                        research_trace = "\n".join(lines) + "\n\n"
                                    break
                    if not base_event.get("evidence_records"):
                        candidate = {**payload, "messages": _inject_user_context(
                            messages, "[ALIE: no usable live web evidence. Do not claim current facts were verified or invent citations.]")}
                        if context_left(candidate) >= 0:
                            payload, messages = candidate, candidate["messages"]

                # ProjectMemoryStore: strictly opt-in & scoped by project_id, non-destructive copy.
                # Run synchronous SQLite FTS5 retrieve off the event loop via asyncio.to_thread.
                if (
                    route_name == "MEMORY"
                    and config.enable_memory
                    and config.memory_max_tokens > 0
                    and project_id
                    and edge_memory is not None
                    and callable(getattr(edge_memory, "retrieve", None))
                ):
                    user_query = _extract_clean_user_query(_extract_last_user_text(messages))
                    if user_query:
                        retrieve_fn = edge_memory.retrieve
                        if inspect.iscoroutinefunction(retrieve_fn):
                            mem_records = await retrieve_fn(project_id, user_query)
                        else:
                            mem_records = await asyncio.to_thread(retrieve_fn, project_id, user_query)
                        if mem_records:
                            fmt_fn = getattr(edge_memory, "format_for_context", None)
                            if callable(fmt_fn):
                                rendered = fmt_fn(mem_records, max_tokens=min(config.memory_max_tokens, max(0, initial_remaining - 64)))
                            else:
                                rendered = "\n".join(str(r) for r in mem_records)
                            if rendered and rendered.strip():
                                messages = _inject_user_context(messages, rendered)
                                payload = dict(payload)
                                payload["messages"] = messages

            if (route_name == "WEB" and factual_web and base_event.get("evidence_records") and
                    config.web_reasoning_effort is not None and not explicit_reasoning):
                # Only factual auto-retrieval turns with evidence; coding/tool turns
                # and explicit client choices are preserved.
                payload = {**payload, "reasoning_effort": config.normalize_reasoning(config.web_reasoning_effort)}
            if payload is not original_payload and context_left(payload) < 0:
                # Optional evidence must never crowd out the original request.
                payload = original_payload
                messages = payload.get("messages")
                base_event["evidence_budget_bypass"] = True
                base_event["evidence_records"] = 0
                research_trace = None
            if payload is original_payload:
                breakdown["remaining_tokens_est"] = initial_remaining
                breakdown["forwarded_tokens_est"] = forwarded_estimate
            else:
                breakdown["forwarded_tokens_est"] = estimate_prompt_tokens(payload)
                breakdown["remaining_tokens_est"] = config.context_window - config.context_safety_tokens - output - breakdown["forwarded_tokens_est"]

        def diagnostic_headers() -> dict[str, str]:
            return {
                "x-request-id": request_id,
                "x-alie-route": route_name or "DIRECT",
                "x-alie-pressure-bypass": str(base_event.get("pressure_bypass", False)).lower(),
                "x-alie-context-remaining-est": str(breakdown["remaining_tokens_est"]),
                "x-alie-prompt-saved-est": str(saved),
            }

        base_event = {
            "request_id": request_id,
            "project_id": project_id,
            "session_id": session_id,
            "model": model,
            "stream": is_stream,
            "route": route_name,
            "body_bytes": len(raw_body),
            "context": breakdown,
            "saved_prompt_tokens_est": saved,
        }

        async def _recover_reasoning_only(reasoning_text: str) -> str | None:
            """One bounded follow-up with reasoning_effort='none' when upstream stops in reasoning."""
            if not reasoning_text or not isinstance(messages, list) or base_event.get("pressure") in ("soft", "critical"):
                return None
            recovery_messages = [
                *messages,
                {"role": "assistant", "content": reasoning_text},
                {"role": "user", "content": "Provide only the final concise answer based on your reasoning above."},
            ]
            recovery_payload = {
                k: v for k, v in payload.items()
                if k not in ("tools", "tool_choice", "functions", "function_call", "stream", "stream_options", "max_tokens", "max_completion_tokens")
            }
            recovery_payload["messages"] = recovery_messages
            recovery_payload["stream"] = False
            recovery_payload["reasoning_effort"] = config.normalize_reasoning("none")
            recovery_payload["max_tokens"] = min(output, 512)
            if context_left(recovery_payload) < 0:
                return None
            try:
                rec_resp = await edge_provider.chat_completion(recovery_payload)
                if rec_resp.status_code != 200:
                    return None
                rec_obj = json.loads(rec_resp.body)
                choices = rec_obj.get("choices")
                if not isinstance(choices, list) or not choices:
                    return None
                msg = choices[0].get("message")
                text = msg.get("content") if isinstance(msg, dict) else None
                return text if isinstance(text, str) and text.strip() else None
            except Exception:
                return None

        if not is_stream:
            try:
                async with _watch_disconnect(request), acquire_slot(request_id) as lease:
                    refusal = await prepare_payload(lease)
                    if refusal is not None:
                        return refusal
                    base_event["route"] = route_name
                    base_event["estimated_prompt_tokens"] = breakdown["forwarded_tokens_est"]
                    resp = await edge_provider.chat_completion(payload)
            except AdmissionRejected as exc:
                metrics.requests_rejected += 1
                resp_obj = _admission_rejected_response(exc)
                metrics.record({**base_event, "status_code": resp_obj.status_code, "reason": exc.reason, "latency_ms": round((time.perf_counter() - started) * 1000, 2)})
                return resp_obj
            except UpstreamError as exc:
                if exc.status_code >= 500:
                    _record_gov_failure()
                metrics.record({**base_event, "status_code": exc.status_code, "latency_ms": round((time.perf_counter() - started) * 1000, 2)})
                return _upstream_error_response(exc)
            except asyncio.CancelledError:
                metrics.record({**base_event, "status_code": 499, "cancelled": True, "latency_ms": round((time.perf_counter() - started) * 1000, 2)})
                raise

            if resp.status_code >= 500:
                _record_gov_failure()
            else:
                _record_gov_success()
            rewritten = _rewrite_upstream_ctx_mismatch(
                resp.status_code, resp.body, model=model, expected_window=config.context_window
            )
            if rewritten is not None:
                metrics.record({**base_event, "status_code": 503, "reason": "upstream_context_mismatch", "latency_ms": round((time.perf_counter() - started) * 1000, 2)})
                return rewritten
            observer = CompletionObserver()
            if resp.status_code == 200:
                observer.nonstream(resp.body)
            report = observer.report()
            recovered = False
            out_body = resp.body
            if (
                resp.status_code == 200
                and config.recover_reasoning_only_final
                and report["reasoning_only_final"]
            ):
                recovered_text = await _recover_reasoning_only(observer.reasoning_text())
                if recovered_text is not None:
                    try:
                        parsed = json.loads(out_body)
                        if isinstance(parsed.get("choices"), list) and parsed["choices"]:
                            choice0 = parsed["choices"][0]
                            msg0 = choice0.get("message") if isinstance(choice0, dict) else None
                            if isinstance(msg0, dict):
                                msg0["content"] = recovered_text
                                out_body = json.dumps(parsed, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
                                recovered = True
                    except (ValueError, TypeError):
                        pass
            metrics.record({**base_event, **report, "reasoning_only_recovered": recovered, "status_code": resp.status_code, "latency_ms": round((time.perf_counter() - started) * 1000, 2)})
            media_type = resp.headers.get("content-type", "application/json").split(";", 1)[0].strip()
            out_headers = diagnostic_headers()
            if report["reasoning_only_final"]:
                out_headers["x-alie-reasoning-only-final"] = "true"
            if recovered:
                out_headers["x-alie-reasoning-only-recovered"] = "true"
            if "x-request-id" in resp.headers:
                out_headers["x-upstream-request-id"] = resp.headers["x-request-id"]
            return Response(content=out_body, status_code=resp.status_code, media_type=media_type, headers=out_headers)

        # Validate upstream status at headers, then send downstream SSE headers
        # immediately. Keepalive can cover slow first-token prefill after headers.
        slot_cm = acquire_slot(request_id)
        upstream_cm = None
        upstream_iter = None
        acquired = False
        cleaned_up = False

        async def _cleanup_stream() -> None:
            nonlocal cleaned_up
            if cleaned_up:
                return
            cleaned_up = True
            try:
                if upstream_iter is not None:
                    aclose = getattr(upstream_iter, "aclose", None)
                    if callable(aclose):
                        await aclose()
            finally:
                try:
                    if upstream_cm is not None:
                        await upstream_cm.__aexit__(None, None, None)
                finally:
                    if acquired:
                        await slot_cm.__aexit__(None, None, None)

        try:
            async with _watch_disconnect(request):
                lease = await slot_cm.__aenter__()
                acquired = True
                refusal = await prepare_payload(lease)
                if refusal is not None:
                    await _cleanup_stream()
                    return refusal
                base_event["route"] = route_name
                base_event["estimated_prompt_tokens"] = breakdown["forwarded_tokens_est"]
                open_stream = getattr(edge_provider, "open_chat_stream", None)
                if callable(open_stream):
                    cm = open_stream(payload)
                    stream = await cm.__aenter__()
                    upstream_cm = cm
                    upstream_iter = stream.__aiter__()
                else:
                    # Compatibility with legacy injected providers.
                    upstream_iter = edge_provider.stream_chat_completion(payload).__aiter__()
        except AdmissionRejected as exc:
            metrics.requests_rejected += 1
            resp_obj = _admission_rejected_response(exc)
            metrics.record({**base_event, "status_code": resp_obj.status_code, "reason": exc.reason, "latency_ms": round((time.perf_counter() - started) * 1000, 2)})
            return resp_obj
        except UpstreamError as exc:
            rewritten = _rewrite_upstream_ctx_mismatch(
                exc.status_code, exc.body, model=model, expected_window=config.context_window
            )
            await _cleanup_stream()
            if rewritten is not None:
                metrics.record({**base_event, "status_code": 503, "reason": "upstream_context_mismatch", "latency_ms": round((time.perf_counter() - started) * 1000, 2)})
                return rewritten
            if exc.status_code >= 500:
                _record_gov_failure()
            metrics.record({**base_event, "status_code": exc.status_code, "latency_ms": round((time.perf_counter() - started) * 1000, 2)})
            return _upstream_error_response(exc)
        except asyncio.CancelledError:
            await _cleanup_stream()
            metrics.record({**base_event, "status_code": 499, "cancelled": True, "latency_ms": round((time.perf_counter() - started) * 1000, 2)})
            raise
        except BaseException:
            _record_gov_failure()
            await _cleanup_stream()
            raise

        async def _sse_generator() -> AsyncIterator[bytes]:
            ttft_ms: float | None = None
            cancelled = False
            status_code = 200
            recovered = False
            held_stop_chunks: list[bytes] = []
            observer = CompletionObserver()
            try:
                if research_trace:
                    trace_event = {
                        "id": f"alie-research-{request_id}",
                        "object": "chat.completion.chunk",
                        "model": model or "",
                        "choices": [{
                            "index": 0,
                            "delta": {"role": "assistant", "reasoning_content": research_trace},
                            "finish_reason": None,
                        }],
                    }
                    yield f"data: {json.dumps(trace_event, ensure_ascii=False, separators=(',', ':'))}\n\n".encode("utf-8")
                async for chunk in sse_with_keepalive(upstream_iter, config.sse_keepalive_s):
                    observer.feed(chunk)
                    if ttft_ms is None and observer.first_token_seen:
                        ttft_ms = round((time.perf_counter() - started) * 1000, 2)
                    if config.recover_reasoning_only_final and (
                        held_stop_chunks
                        or b'"finish_reason":"stop"' in chunk
                        or b'"finish_reason": "stop"' in chunk
                        or chunk.strip() == b"data: [DONE]"
                    ):
                        held_stop_chunks.append(chunk)
                        continue
                    yield chunk
                if (
                    config.recover_reasoning_only_final
                    and observer.report()["reasoning_only_final"]
                ):
                    recovered_text = await _recover_reasoning_only(observer.reasoning_text())
                    if recovered_text is not None:
                        recovered = True
                        rec_chunk = {
                            "id": f"alie-recover-{request_id}",
                            "object": "chat.completion.chunk",
                            "model": model or "",
                            "choices": [{
                                "index": 0,
                                "delta": {"content": recovered_text},
                                "finish_reason": None,
                            }],
                        }
                        yield f"data: {json.dumps(rec_chunk, ensure_ascii=False, separators=(',', ':'))}\n\n".encode("utf-8")
                for held in held_stop_chunks:
                    yield held
                _record_gov_success()
            except asyncio.CancelledError:
                cancelled = True
                status_code = 499
                raise
            except Exception:
                status_code = 502
                _record_gov_failure()
                raise
            finally:
                with anyio.CancelScope(shield=True):
                    await _cleanup_stream()
                metrics.record(
                    {
                        **base_event,
                        **(observer.report() if status_code == 200 else {}),
                        "reasoning_only_recovered": recovered,
                        "status_code": status_code,
                        "ttft_ms": ttft_ms,
                        "cancelled": cancelled,
                        "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                    }
                )

        return StreamingResponse(
            _sse_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
                **diagnostic_headers(),
            },
        )

    @app.post("/v1/research", dependencies=[Depends(require_auth)])
    async def research(request: Request, stream: bool = False) -> Response:
        if not config.enable_web_rag or config.offline_mode or config.web_evidence_max_tokens <= 0:
            return _error_response(403, "Web research is disabled/offline.", "research_disabled")
        project_id, session_id = _resolve_scope(request, config)
        if not project_id or not session_id:
            return _error_response(400, "Explicit project and session scope required.", "research_scope_required")
        body = await read_bounded_body(request)
        try:
            data = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeError, RecursionError):
            return _error_response(400, "Invalid JSON body.", "invalid_request_error")
        query = public_research_query(data.get("query")) if isinstance(data, dict) and set(data) == {"query"} else None
        if query is None:
            return _error_response(400, "Research requires only a short public query without secrets or private paths.", "research_query_blocked")
        started = time.perf_counter()
        request_id = uuid.uuid4().hex

        async def execute_research(progress: Any = None) -> dict[str, Any]:
            def report(event: dict[str, Any]) -> None:
                activity.record(project_id, session_id, request_id, event)
                if progress:
                    progress(event)

            activity.record(project_id, session_id, request_id, {"phase": "admission"})
            async with acquire_slot(request_id):
                # Explicit approved research may run at soft pressure; the
                # critical-pressure gate and single-flight queue still apply.
                before = edge_webrag.stats()
                kwargs = {"project_id": project_id, "session_id": session_id}
                if isinstance(edge_webrag, AdaptiveWebRAG):
                    kwargs["progress"] = report
                records = await _call_async(edge_webrag.retrieve, query, **kwargs)
                after = edge_webrag.stats()
            elapsed = round((time.perf_counter() - started) * 1000, 1)
            result = {
                "status": "ok" if records else "no_evidence",
                "elapsed_ms": elapsed,
                "cache_hit": after.get("cache_hits", 0) > before.get("cache_hits", 0),
                "sources": [{"url": rec.source_url, "kind": rec.evidence_kind, "provider": rec.provider} for rec in records],
                "output": edge_webrag.format_evidence(records) or "No public evidence available. Do not invent current facts or citations.",
            }
            activity.record(project_id, session_id, request_id, {
                "phase": "finished", "status": result["status"], "elapsed_ms": elapsed,
                "cache_hit": result["cache_hit"], "count": len(records), "sources": result["sources"],
            })
            return result

        if not stream:
            try:
                async with _watch_disconnect(request):
                    result = await execute_research()
                return JSONResponse(result)
            except AdmissionRejected as exc:
                activity.record(project_id, session_id, request_id, {"phase": "finished", "status": "admission_rejected"})
                return _admission_rejected_response(exc)

        async def events() -> AsyncIterator[bytes]:
            queue: asyncio.Queue = asyncio.Queue(maxsize=32)
            loop = asyncio.get_running_loop()
            closed = False

            def enqueue(event: dict[str, Any]) -> None:
                if not closed and not queue.full():
                    queue.put_nowait(event)

            def progress(event: dict[str, Any]) -> None:
                # Thread-safe, bounded, metadata-only. No query or source content.
                try:
                    loop.call_soon_threadsafe(enqueue, event)
                except RuntimeError:
                    pass

            def ndjson(event: dict[str, Any]) -> bytes:
                return (json.dumps(event, ensure_ascii=True, separators=(",", ":")) + "\n").encode("utf-8")

            task = asyncio.create_task(execute_research(progress))
            try:
                yield ndjson({"type": "progress", "phase": "admission"})
                while not task.done() or not queue.empty():
                    try:
                        item = await asyncio.wait_for(queue.get(), timeout=0.1)
                        yield ndjson({"type": "progress", **item})
                    except asyncio.TimeoutError:
                        continue
                try:
                    result = await task
                    yield ndjson({"type": "result", **result})
                except AdmissionRejected as exc:
                    activity.record(project_id, session_id, request_id, {"phase": "finished", "status": "admission_rejected"})
                    yield ndjson({"type": "error", "status": "admission_rejected", "reason": exc.reason})
                except Exception:
                    activity.record(project_id, session_id, request_id, {"phase": "finished", "status": "research_failed"})
                    yield ndjson({"type": "error", "status": "research_failed"})
            finally:
                closed = True
                if not task.done():
                    task.cancel()
                with anyio.CancelScope(shield=True):
                    try:
                        await task
                    except (asyncio.CancelledError, Exception):
                        pass

        return StreamingResponse(events(), media_type="application/x-ndjson",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    @app.get("/v1/research/activity", dependencies=[Depends(require_auth)])
    async def research_activity(request: Request) -> JSONResponse:
        project, session = _resolve_scope(request, config)
        if not project or not session:
            return _error_response(400, "Explicit project and session scope required.", "research_scope_required")
        return JSONResponse({"events": activity.events(project, session)}, headers={"Cache-Control": "no-store"})

    @app.get("/dashboard", include_in_schema=False, dependencies=remote_auth)
    async def dashboard() -> Response:
        return dashboard_response()

    @app.get("/status", dependencies=[Depends(require_auth)])
    async def status() -> dict[str, Any]:
        upstream = await edge_provider.health()
        out: dict[str, Any] = {
            "config": config.safe_summary(),
            "capabilities": edge_provider.capabilities(),
            "upstream": upstream,
            "metrics": metrics.snapshot(),
            "hooks": {
                "governor": edge_governor is not None,
                "router": edge_router is not None,
                "webrag": edge_webrag is not None,
                "memory": edge_memory is not None,
            },
        }
        gov_stats = getattr(edge_governor, "stats", None)
        if callable(gov_stats):
            out["governor"] = gov_stats()
        router_stats_fn = getattr(edge_router, "stats", None)
        if callable(router_stats_fn):
            out["router"] = router_stats_fn()
        webrag_stats_fn = getattr(edge_webrag, "stats", None)
        if callable(webrag_stats_fn):
            out["webrag"] = webrag_stats_fn()
        return out

    @app.get("/metrics", dependencies=[Depends(require_auth)])
    async def get_metrics() -> dict[str, Any]:
        return metrics.snapshot()

    @app.get("/routing/stats", dependencies=[Depends(require_auth)])
    async def routing_stats() -> dict[str, Any]:
        stats_fn = getattr(edge_router, "stats", None)
        if callable(stats_fn):
            result = await _maybe_await(stats_fn())
            if isinstance(result, dict):
                return result
        return {"enabled": edge_router is not None, "decisions": 0, "by_route": {}}

    @app.post("/v1/memory", dependencies=[Depends(require_auth)])
    async def memory_add(request: Request) -> JSONResponse:
        if edge_memory is None or not config.enable_memory or not callable(getattr(edge_memory, "add", None)):
            return _error_response(501, "Memory hook is not enabled.", error_type="not_implemented")
        project_id, _session_id = _resolve_scope(request, config)
        project_id = _require_project_scope(project_id)
        body = await read_bounded_body(request)
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
            return _error_response(400, "Invalid JSON body.", error_type="invalid_request_error")
        if not isinstance(payload, dict):
            return _error_response(400, "Request body must be a JSON object.", error_type="invalid_request_error")
        content = payload.get("content")
        if not isinstance(content, str) or not content.strip():
            return _error_response(400, "Field 'content' must be a non-empty string.", error_type="invalid_request_error")
        category = payload.get("category") if isinstance(payload.get("category"), str) else "architecture_decision"
        provenance = payload.get("provenance") if isinstance(payload.get("provenance"), str) else "user"
        verification_status = (
            payload.get("verification_status")
            if isinstance(payload.get("verification_status"), str)
            else "user_stated"
        )
        expires_at = payload.get("expires_at")
        memory_id = payload.get("memory_id") if isinstance(payload.get("memory_id"), str) else None
        try:
            item = await _call_async(
                edge_memory.add, project_id,
                category,
                content,
                provenance=provenance,
                verification_status=verification_status,
                expires_at=expires_at,
                memory_id=memory_id,
            )
        except ValueError as exc:
            return _error_response(400, str(exc), error_type="invalid_request_error")
        return JSONResponse(status_code=201, content={"item": _serialize_item(item)})

    @app.get("/v1/memory", dependencies=[Depends(require_auth)])
    async def memory_list(
        request: Request,
        category: str | None = None,
        include_unverified: bool = True,
        include_expired: bool = False,
        limit: int = 50,
    ) -> JSONResponse:
        list_fn = getattr(edge_memory, "list_memories", None)
        if edge_memory is None or not config.enable_memory or not callable(list_fn):
            return _error_response(501, "Memory hook is not enabled.", error_type="not_implemented")
        project_id, _session_id = _resolve_scope(request, config)
        project_id = _require_project_scope(project_id)
        bounded_limit = max(1, min(limit, 500))
        items = await _call_async(
            list_fn, project_id,
            category=category,
            include_unverified=include_unverified,
            include_expired=include_expired,
            limit=bounded_limit,
        )
        return JSONResponse(status_code=200, content={"items": [_serialize_item(i) for i in items]})

    @app.delete("/v1/memory/{item_id}", dependencies=[Depends(require_auth)])
    async def memory_delete(item_id: str, request: Request) -> JSONResponse:
        if edge_memory is None or not config.enable_memory or not callable(getattr(edge_memory, "delete", None)):
            return _error_response(501, "Memory hook is not enabled.", error_type="not_implemented")
        project_id, _session_id = _resolve_scope(request, config)
        project_id = _require_project_scope(project_id)
        deleted = await _call_async(edge_memory.delete, project_id, item_id)
        if deleted is False:
            return _error_response(404, f"Memory item {item_id!r} not found.", error_type="not_found")
        return JSONResponse(status_code=200, content={"deleted": True, "id": item_id})

    return app
