"""Memory CRUD routes (/v1/memory) for ALIE Edge."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
import json
from typing import Any

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse

from .config import EdgeConfig
from .http_helpers import (
    call_async,
    error_response,
    require_project_scope,
    resolve_scope,
    serialize_item,
)


def register_memory_routes(
    app: FastAPI,
    *,
    config: EdgeConfig,
    edge_memory: Any | None,
    require_auth: Callable[[Request], Awaitable[None]],
    read_bounded_body: Callable[[Request], Awaitable[bytes]],
) -> None:
    """Register project-scoped /v1/memory CRUD endpoints on ``app``."""

    @app.post("/v1/memory", dependencies=[Depends(require_auth)])
    async def memory_add(request: Request) -> JSONResponse:
        if edge_memory is None or not config.enable_memory or not callable(getattr(edge_memory, "add", None)):
            return error_response(501, "Memory hook is not enabled.", error_type="not_implemented")
        project_id, _session_id = resolve_scope(request, config)
        project_id = require_project_scope(project_id)
        body = await read_bounded_body(request)
        try:
            payload = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
            return error_response(400, "Invalid JSON body.", error_type="invalid_request_error")
        if not isinstance(payload, dict):
            return error_response(400, "Request body must be a JSON object.", error_type="invalid_request_error")
        content = payload.get("content")
        if not isinstance(content, str) or not content.strip():
            return error_response(400, "Field 'content' must be a non-empty string.", error_type="invalid_request_error")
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
            item = await call_async(
                edge_memory.add,
                project_id,
                category,
                content,
                provenance=provenance,
                verification_status=verification_status,
                expires_at=expires_at,
                memory_id=memory_id,
            )
        except ValueError as exc:
            return error_response(400, str(exc), error_type="invalid_request_error")
        return JSONResponse(status_code=201, content={"item": serialize_item(item)})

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
            return error_response(501, "Memory hook is not enabled.", error_type="not_implemented")
        project_id, _session_id = resolve_scope(request, config)
        project_id = require_project_scope(project_id)
        bounded_limit = max(1, min(limit, 500))
        items = await call_async(
            list_fn,
            project_id,
            category=category,
            include_unverified=include_unverified,
            include_expired=include_expired,
            limit=bounded_limit,
        )
        return JSONResponse(status_code=200, content={"items": [serialize_item(i) for i in items]})

    @app.delete("/v1/memory/{item_id}", dependencies=[Depends(require_auth)])
    async def memory_delete(item_id: str, request: Request) -> JSONResponse:
        if edge_memory is None or not config.enable_memory or not callable(getattr(edge_memory, "delete", None)):
            return error_response(501, "Memory hook is not enabled.", error_type="not_implemented")
        project_id, _session_id = resolve_scope(request, config)
        project_id = require_project_scope(project_id)
        deleted = await call_async(edge_memory.delete, project_id, item_id)
        if deleted is False:
            return error_response(404, f"Memory item {item_id!r} not found.", error_type="not_found")
        return JSONResponse(status_code=200, content={"deleted": True, "id": item_id})
