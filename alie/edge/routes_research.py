"""Research routes (/v1/research and /v1/research/activity) for ALIE Edge."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
import json
import time
from typing import Any
import uuid

import anyio
from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse

from .activity import ResearchActivity
from .config import EdgeConfig
from .governor import AdmissionRejected
from .http_helpers import (
    admission_rejected_response,
    call_async,
    error_response,
    resolve_scope,
    watch_disconnect,
)
from .webrag import AdaptiveWebRAG, public_research_query


def register_research_routes(
    app: FastAPI,
    *,
    config: EdgeConfig,
    edge_webrag: Any,
    activity: ResearchActivity,
    require_auth: Callable[[Request], Awaitable[None]],
    read_bounded_body: Callable[[Request], Awaitable[bytes]],
    acquire_slot: Callable[[str], Any],
) -> None:
    """Register /v1/research (including NDJSON streaming) and /v1/research/activity."""

    @app.post("/v1/research", dependencies=[Depends(require_auth)])
    async def research(request: Request, stream: bool = False) -> Response:
        if not config.enable_web_rag or config.offline_mode or config.web_evidence_max_tokens <= 0:
            return error_response(403, "Web research is disabled/offline.", "research_disabled")
        project_id, session_id = resolve_scope(request, config)
        if not project_id or not session_id:
            return error_response(400, "Explicit project and session scope required.", "research_scope_required")
        body = await read_bounded_body(request)
        try:
            data = json.loads(body.decode("utf-8"))
        except (ValueError, UnicodeError, RecursionError):
            return error_response(400, "Invalid JSON body.", "invalid_request_error")
        query = public_research_query(data.get("query")) if isinstance(data, dict) and set(data) == {"query"} else None
        if query is None:
            return error_response(
                400,
                "Research requires only a short public query without secrets or private paths.",
                "research_query_blocked",
            )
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
                kwargs: dict[str, Any] = {"project_id": project_id, "session_id": session_id}
                if isinstance(edge_webrag, AdaptiveWebRAG):
                    kwargs["progress"] = report
                records = await call_async(edge_webrag.retrieve, query, **kwargs)
                after = edge_webrag.stats()
            elapsed = round((time.perf_counter() - started) * 1000, 1)
            result = {
                "status": "ok" if records else "no_evidence",
                "elapsed_ms": elapsed,
                "cache_hit": after.get("cache_hits", 0) > before.get("cache_hits", 0),
                "sources": [
                    {"url": rec.source_url, "kind": rec.evidence_kind, "provider": rec.provider}
                    for rec in records
                ],
                "output": (
                    edge_webrag.format_evidence(records)
                    or "No public evidence available. Do not invent current facts or citations."
                ),
            }
            activity.record(
                project_id,
                session_id,
                request_id,
                {
                    "phase": "finished",
                    "status": result["status"],
                    "elapsed_ms": elapsed,
                    "cache_hit": result["cache_hit"],
                    "count": len(records),
                    "sources": result["sources"],
                },
            )
            return result

        if not stream:
            try:
                async with watch_disconnect(request):
                    result = await execute_research()
                return JSONResponse(result)
            except AdmissionRejected as exc:
                activity.record(project_id, session_id, request_id, {"phase": "finished", "status": "admission_rejected"})
                return admission_rejected_response(exc)

        async def events() -> AsyncIterator[bytes]:
            queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=32)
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
                    activity.record(
                        project_id, session_id, request_id, {"phase": "finished", "status": "admission_rejected"}
                    )
                    yield ndjson({"type": "error", "status": "admission_rejected", "reason": exc.reason})
                except Exception:
                    activity.record(
                        project_id, session_id, request_id, {"phase": "finished", "status": "research_failed"}
                    )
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

        return StreamingResponse(
            events(),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    @app.get("/v1/research/activity", dependencies=[Depends(require_auth)])
    async def research_activity(request: Request) -> JSONResponse:
        project, session = resolve_scope(request, config)
        if not project or not session:
            return error_response(400, "Explicit project and session scope required.", "research_scope_required")
        return JSONResponse({"events": activity.events(project, session)}, headers={"Cache-Control": "no-store"})
