"""FastAPI application factory for the ALIE Edge external-Ollama gateway."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
import inspect
import json
from typing import Any

from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import JSONResponse

from .activity import ResearchActivity
from .config import EdgeConfig
from .dashboard import dashboard_response
from .governor import ResourceGovernor
from .http_helpers import (
    error_response,
    make_read_bounded_body,
    make_require_auth,
    make_slot_acquirer,
    maybe_await,
    resolve_scope,
    upstream_error_response,
)
from .memory import ProjectMemoryStore
from .metrics import MetricsCollector, _MetricsCollector
from .proxy import InferenceProvider, UpstreamError, create_provider
from .research import ParallelResearch
from .router import StateGateRouter
from .routes_chat import register_chat_routes
from .routes_memory import register_memory_routes
from .routes_models import register_model_routes
from .routes_research import register_research_routes
from .webrag import AdaptiveWebRAG

__all__ = ["create_edge_app", "MetricsCollector", "_MetricsCollector"]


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
            ttl_s=config.research_cache_ttl_s,
            fresh_ttl_s=config.research_fresh_ttl_s,
            max_cache_entries=config.research_cache_entries,
            fetch_deadline_s=config.research_deadline_s + 0.15,
            fetcher=ParallelResearch(
                searxng_url=config.searxng_url,
                deadline_s=config.research_deadline_s,
                page_fetch=config.research_page_fetch,
                parallel_search=config.parallel_search,
                early_exit=config.research_early_exit,
            ),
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
                await maybe_await(aclose())
            if owns_memory and edge_memory is not None:
                close_mem = getattr(edge_memory, "close", None)
                if callable(close_mem):
                    close_mem()

    app = FastAPI(
        title="ALIE Edge Gateway",
        version="0.1.0",
        lifespan=lifespan,
        **(
            {"docs_url": None, "redoc_url": None, "openapi_url": None}
            if config.remote_bind or config.protect_diagnostics
            else {}
        ),
    )
    app.state.config = config
    app.state.provider = edge_provider
    app.state.governor = edge_governor
    app.state.router = edge_router
    app.state.webrag = edge_webrag
    app.state.memory = edge_memory
    app.state.metrics = metrics
    app.state.research_activity = activity

    require_auth = make_require_auth(config)
    read_bounded_body = make_read_bounded_body(config)
    acquire_slot = make_slot_acquirer(edge_governor, metrics)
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
            resolve_scope(request, config)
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
            raw_gov = await maybe_await(edge_governor.status())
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
            loaded = (
                await loaded_fn(force=True)
                if config.runtime_model is not None and config.upstream_kind == "ollama"
                else await loaded_fn()
            )
            if loaded:
                body["loaded_models"] = loaded
                mismatches = {
                    name: ctx
                    for name, ctx in loaded.items()
                    if ctx < config.context_window and config.matches_runtime_model(name)
                }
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
            return upstream_error_response(exc)
        if config.runtime_model is not None and resp.status_code == 200:
            try:
                data = json.loads(resp.body)
                models = data["data"]
                matches = [
                    item
                    for item in models
                    if isinstance(item, dict) and config.matches_runtime_model(item.get("id"))
                ]
                if len(matches) != 1:
                    raise ValueError("Pinned model unavailable")
            except (ValueError, TypeError, KeyError):
                return error_response(503, "Configured model not advertised by upstream.", "upstream_model_mismatch")
            return JSONResponse({"object": "list", "data": [{**matches[0], "id": config.runtime_model}]})
        media_type = resp.headers.get("content-type", "application/json").split(";", 1)[0].strip()
        return Response(content=resp.body, status_code=resp.status_code, media_type=media_type)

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
            result = await maybe_await(stats_fn())
            if isinstance(result, dict):
                return result
        return {"enabled": edge_router is not None, "decisions": 0, "by_route": {}}

    register_chat_routes(
        app,
        config=config,
        edge_provider=edge_provider,
        edge_governor=edge_governor,
        edge_router=edge_router,
        edge_webrag=edge_webrag,
        edge_memory=edge_memory,
        metrics=metrics,
        activity=activity,
        require_auth=require_auth,
        read_bounded_body=read_bounded_body,
        acquire_slot=acquire_slot,
    )
    register_research_routes(
        app,
        config=config,
        edge_webrag=edge_webrag,
        activity=activity,
        require_auth=require_auth,
        read_bounded_body=read_bounded_body,
        acquire_slot=acquire_slot,
    )
    register_memory_routes(
        app,
        config=config,
        edge_memory=edge_memory,
        require_auth=require_auth,
        read_bounded_body=read_bounded_body,
    )
    register_model_routes(
        app,
        config=config,
        require_auth=require_auth,
        read_bounded_body=read_bounded_body,
    )

    return app
