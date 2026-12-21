"""Reusable HTTP, scope, auth, error, disconnect, and context helpers for ALIE Edge."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
import inspect
import re
from typing import Any

from fastapi import HTTPException, Request, Response
from fastapi.responses import JSONResponse

from .config import EdgeConfig
from .governor import AdmissionRejected
from .metrics import MetricsCollector
from .proxy import UpstreamError

_SCOPE_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_OLLAMA_CTX_RE = re.compile(r"request \((\d+) tokens\) exceeds the available context size \((\d+) tokens\)")


def context_mismatch_message(model: str | None, actual: int, expected: int) -> str:
    label = model or "model"
    return (
        f"Ollama loaded '{label}' with context_length={actual}, "
        f"but ALIE Edge requires {expected}. Verify the selected model Modelfile num_ctx and restart the configured upstream."
    )


def rewrite_upstream_ctx_mismatch(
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
    return error_response(
        503,
        context_mismatch_message(model, actual_ctx, expected_window),
        error_type="upstream_context_mismatch",
    )


def extract_bearer_token(request: Request) -> str | None:
    auth = request.headers.get("authorization")
    if not auth:
        return None
    parts = auth.split(" ", 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return None


def resolve_scope(request: Request, config: EdgeConfig) -> tuple[str | None, str | None]:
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


def require_project_scope(project_id: str | None) -> str:
    if not project_id:
        raise HTTPException(status_code=400, detail="Explicit project scope required for memory operations.")
    return project_id


@asynccontextmanager
async def watch_disconnect(request: Request) -> AsyncIterator[None]:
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


async def maybe_await(value: Any) -> Any:
    if inspect.isawaitable(value):
        return await value
    return value


async def call_async(fn: Any, *args: Any, **kwargs: Any) -> Any:
    if inspect.iscoroutinefunction(fn):
        return await fn(*args, **kwargs)
    return await asyncio.to_thread(fn, *args, **kwargs)


def extract_last_user_text(messages: Any) -> str:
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


def inject_user_context(messages: list[dict[str, Any]], text: str) -> list[dict[str, Any]]:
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


def serialize_item(item: Any) -> Any:
    to_dict = getattr(item, "to_dict", None)
    if callable(to_dict):
        return to_dict()
    return item


def error_response(status_code: int, message: str, error_type: str = "gateway_error") -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"message": message, "type": error_type, "code": status_code}},
    )


def admission_rejected_response(exc: AdmissionRejected) -> JSONResponse:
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


def upstream_error_response(exc: UpstreamError) -> Response:
    if exc.body:
        return Response(
            content=exc.body,
            status_code=exc.status_code,
            media_type=exc.content_type.split(";", 1)[0].strip() or "application/json",
        )
    return error_response(exc.status_code, exc.message, error_type="upstream_error")


def make_require_auth(config: EdgeConfig) -> Callable[[Request], Awaitable[None]]:
    async def require_auth(request: Request) -> None:
        if not config.auth_enabled:
            return
        token = extract_bearer_token(request)
        if not config.verify_gateway_api_key(token):
            raise HTTPException(
                status_code=401,
                detail="Invalid or missing Bearer token.",
                headers={"WWW-Authenticate": "Bearer"},
            )

    return require_auth


def make_read_bounded_body(config: EdgeConfig) -> Callable[[Request], Awaitable[bytes]]:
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

    return read_bounded_body


def record_gov_success(governor: Any) -> None:
    fn = getattr(governor, "record_success", None)
    if callable(fn):
        fn()


def record_gov_failure(governor: Any) -> None:
    fn = getattr(governor, "record_failure", None)
    if callable(fn):
        fn()


def make_slot_acquirer(governor: Any, metrics: MetricsCollector) -> Callable[[str], Any]:
    @asynccontextmanager
    async def acquire_slot(request_id: str) -> AsyncIterator[Any]:
        cm = governor.acquire(request_id=request_id)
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
            lease = await maybe_await(cm)
        finally:
            metrics.queued_requests = max(0, metrics.queued_requests - 1)
        metrics.active_requests += 1
        try:
            yield lease
        finally:
            metrics.active_requests = max(0, metrics.active_requests - 1)
            rel = getattr(governor, "release", None)
            if callable(rel):
                await maybe_await(rel(lease))

    return acquire_slot
