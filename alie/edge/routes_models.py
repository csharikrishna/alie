"""Routes for local model-slot inspection and opt-in Hugging Face GGUF pulls."""
from __future__ import annotations

import json
from typing import Any, Callable

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
import httpx

from .config import EdgeConfig
from .hf_models import (
    detect_total_vram_mib,
    inspect_hf_ggufs,
    list_local_ollama_models,
    parse_hf_ref,
    search_hf_models,
    stream_ollama_pull,
)
from .http_helpers import error_response


def register_model_routes(
    app: FastAPI,
    *,
    config: EdgeConfig,
    require_auth: Callable[..., Any],
    read_bounded_body: Callable[[Request], Any],
) -> None:
    """Register ``/v1/models/local``, ``/v1/models/hf/inspect``, and ``/v1/models/hf/pull``."""

    @app.get("/v1/models/local", dependencies=[Depends(require_auth)])
    async def models_local() -> Response:
        if config.upstream_kind != "ollama":
            return error_response(400, "Local model listing is only supported on the Ollama backend.", "unsupported_backend")
        try:
            data = await list_local_ollama_models(config.upstream_root_url)
        except (httpx.HTTPError, ValueError) as exc:
            return error_response(503, f"Could not inspect local Ollama models: {type(exc).__name__}", "upstream_unavailable")
        return JSONResponse(content=data)

    @app.get("/v1/models/hf/search", dependencies=[Depends(require_auth)])
    async def models_hf_search(q: str = "", limit: int = 6) -> Response:
        if config.offline_mode:
            return error_response(403, "Hugging Face search is disabled in offline mode.", "offline_mode")
        query = q.strip()
        if not query or len(query) > 256:
            return error_response(400, "Query parameter 'q' must be 1..256 characters.", "invalid_request")
        try:
            result = await search_hf_models(query, limit=limit)
        except (httpx.HTTPError, ValueError) as exc:
            return error_response(503, f"Hugging Face search failed: {type(exc).__name__}", "upstream_unavailable")
        return JSONResponse(content=result)

    @app.post("/v1/models/hf/inspect", dependencies=[Depends(require_auth)])
    async def models_hf_inspect(request: Request) -> Response:
        if config.offline_mode:
            return error_response(403, "Hugging Face lookup is disabled in offline mode.", "offline_mode")
        raw_body = await read_bounded_body(request)
        try:
            payload = json.loads(raw_body)
            url = str(payload.get("url") or payload.get("ref") or "").strip()
        except (ValueError, AttributeError):
            return error_response(400, "Request body must be JSON with a 'url' field.", "invalid_request")
        try:
            result = await inspect_hf_ggufs(url, total_vram_mib=detect_total_vram_mib())
        except (httpx.HTTPError, ValueError) as exc:
            return error_response(400, str(exc), "invalid_hf_ref")
        return JSONResponse(content=result)

    @app.post("/v1/models/hf/pull", dependencies=[Depends(require_auth)])
    async def models_hf_pull(request: Request) -> Response:
        if config.offline_mode:
            return error_response(403, "Model downloads are disabled in offline mode.", "offline_mode")
        if config.upstream_kind != "ollama":
            return error_response(400, "Direct Hugging Face pull is only supported on the Ollama backend.", "unsupported_backend")
        raw_body = await read_bounded_body(request)
        try:
            payload = json.loads(raw_body)
            url = str(payload.get("url") or payload.get("ref") or "").strip()
            quant = payload.get("quant")
            ref = parse_hf_ref(url)
            tag = ref.ollama_tag(str(quant).strip() if quant else None)
        except (ValueError, AttributeError) as exc:
            return error_response(400, str(exc), "invalid_hf_ref")

        async def _ndjson():
            try:
                async for event in stream_ollama_pull(config.upstream_root_url, tag):
                    yield (json.dumps(event) + "\n").encode("utf-8")
            except (httpx.HTTPError, ValueError) as exc:
                yield (json.dumps({"status": "error", "error": str(exc)[:300]}) + "\n").encode("utf-8")

        return StreamingResponse(_ndjson(), media_type="application/x-ndjson")
