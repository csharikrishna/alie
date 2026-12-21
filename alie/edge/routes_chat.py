"""Chat completions route (/v1/chat/completions) for ALIE Edge."""
from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Awaitable, Callable
import inspect
import json
import time
from typing import Any
import uuid

import anyio
from fastapi import Depends, FastAPI, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse

from ..zcode_compat import _extract_clean_user_query
from .activity import ResearchActivity
from .config import EdgeConfig
from .context import estimate_prompt_tokens, remaining_context
from .arxiv_search import format_arxiv_evidence, is_arxiv_query, search_arxiv_papers
from .github_search import (
    extract_github_repo_slug,
    fetch_github_release_and_readme,
    format_github_detail_evidence,
    format_github_search_evidence,
    is_github_query,
    search_github_repos,
    wants_github_detail,
)
from .hf_models import format_hf_search_evidence, is_hf_query, resolve_followup_query, search_hf_models
from .registry_search import format_registry_evidence, is_registry_query, lookup_package_from_query
from .governor import AdmissionRejected
from .http_helpers import (
    _SCOPE_RE,
    admission_rejected_response,
    context_mismatch_message,
    error_response,
    extract_last_user_text,
    inject_user_context,
    maybe_await,
    record_gov_failure,
    record_gov_success,
    resolve_scope,
    rewrite_upstream_ctx_mismatch,
    upstream_error_response,
    watch_disconnect,
)
from .metrics import MetricsCollector
from .proxy import InferenceProvider, UpstreamError, sse_with_keepalive
from .research import prune_previous_research
from .router import factual_web_turn
from .webrag import AdaptiveWebRAG
from .workstation import CompletionObserver, compact_tools, prompt_breakdown, restrict_core_tools


def _context_left(config: EdgeConfig, candidate: dict[str, Any]) -> int:
    return remaining_context(
        candidate,
        window=config.context_window,
        default_output=config.default_output_tokens,
        safety=config.context_safety_tokens,
    )


def _normalize_request_payload(
    config: EdgeConfig,
    payload: dict[str, Any],
) -> tuple[str | None, JSONResponse | None]:
    model = payload.get("model") if isinstance(payload.get("model"), str) else None
    if config.runtime_model is not None:
        if model != config.runtime_model:
            return None, error_response(400, "Model must match the configured runtime_model.", "invalid_request_error")
        # Do not reserve an estimated output budget and then forward an
        # unbounded or conflicting cap. Single pinned workstation only.
        caps = {
            key: payload[key]
            for key in ("max_tokens", "max_completion_tokens")
            if payload.get(key) is not None
        }
        if (
            any(type(value) is not int or not 1 <= value <= config.default_output_tokens for value in caps.values())
            or len(set(caps.values())) > 1
        ):
            return None, error_response(
                400,
                "Output cap must be consistent and within the workstation budget.",
                "invalid_request_error",
            )
        cap = next(iter(caps.values()), config.default_output_tokens)
        # Normalize to one OpenAI cap for both supported runtimes.
        payload.pop("max_completion_tokens", None)
        payload["max_tokens"] = cap
    if config.reasoning_profile == "qwen4" and "reasoning_effort" in payload:
        try:
            payload["reasoning_effort"] = config.normalize_reasoning(payload["reasoning_effort"])
        except ValueError as exc:
            return None, error_response(400, str(exc), "invalid_request_error")
    return model, None


def _prepare_budget_and_tools(
    config: EdgeConfig,
    payload: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any], int, int, int, int, bool] | JSONResponse:
    original_estimate = estimate_prompt_tokens(payload)
    compacted_count = 0
    pruned_research = 0
    removed_tools = 0
    original_breakdown = prompt_breakdown(payload)
    original_tool_costs = original_breakdown["tool_costs"]
    if config.strict_core_tools:
        try:
            payload, removed_tools = restrict_core_tools(
                payload,
                visible_search=(
                    config.enable_web_rag and not config.offline_mode and config.web_research_mode == "visible"
                ),
            )
        except ValueError as exc:
            return error_response(400, str(exc), "invalid_request_error")
    if config.enable_web_rag and config.web_research_mode == "visible" and config.research_prune_history:
        payload, pruned_research = prune_previous_research(payload)
    if config.compact_tool_descriptions:
        payload, compacted_count = compact_tools(payload)
    explicit_reasoning = "reasoning_effort" in payload
    if config.default_reasoning_effort is not None:
        payload.setdefault("reasoning_effort", config.normalize_reasoning(config.default_reasoning_effort))
    forwarded_estimate = (
        estimate_prompt_tokens(payload) if compacted_count or pruned_research or removed_tools else original_estimate
    )
    output = payload.get("max_completion_tokens", payload.get("max_tokens", config.default_output_tokens))
    if type(output) is not int or output < 1:
        output = config.default_output_tokens
    initial_remaining = config.context_window - config.context_safety_tokens - output - forwarded_estimate
    saved = max(0, original_estimate - forwarded_estimate)
    breakdown = (
        prompt_breakdown(payload) if compacted_count or pruned_research or removed_tools else original_breakdown
    )
    breakdown.update(
        {
            "before_tokens_est": original_estimate,
            "saved_tokens_est": saved,
            "compacted_tools": compacted_count,
            "removed_tools": removed_tools,
            "original_tool_costs": original_tool_costs,
            "pruned_research_outputs": pruned_research,
            "remaining_tokens_est": initial_remaining,
        }
    )
    return payload, breakdown, output, forwarded_estimate, initial_remaining, saved, explicit_reasoning


def register_chat_routes(
    app: FastAPI,
    *,
    config: EdgeConfig,
    edge_provider: InferenceProvider,
    edge_governor: Any,
    edge_router: Any,
    edge_webrag: Any,
    edge_memory: Any | None,
    metrics: MetricsCollector,
    activity: ResearchActivity,
    require_auth: Callable[[Request], Awaitable[None]],
    read_bounded_body: Callable[[Request], Awaitable[bytes]],
    acquire_slot: Callable[[str], Any],
) -> None:
    """Register POST /v1/chat/completions on ``app``."""

    @app.post("/v1/chat/completions", dependencies=[Depends(require_auth)])
    async def chat_completions(request: Request) -> Response:
        incoming_id = request.headers.get("x-request-id", "")
        request_id = incoming_id if _SCOPE_RE.fullmatch(incoming_id) else uuid.uuid4().hex
        started = time.perf_counter()
        project_id, session_id = resolve_scope(request, config)
        raw_body = await read_bounded_body(request)

        try:
            payload = json.loads(raw_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError, RecursionError):
            return error_response(400, "Request body must be valid UTF-8 JSON.", error_type="invalid_request_error")

        if not isinstance(payload, dict):
            return error_response(400, "Request body must be a JSON object.", error_type="invalid_request_error")

        is_stream = bool(payload.get("stream", False))
        model, norm_err = _normalize_request_payload(config, payload)
        if norm_err is not None:
            return norm_err

        route_name: str | None = None
        research_trace: str | None = None

        try:
            prepared = _prepare_budget_and_tools(config, payload)
        except (UnicodeEncodeError, RecursionError):
            return error_response(400, "Invalid message encoding or nesting.", "invalid_request_error")
        if isinstance(prepared, JSONResponse):
            return prepared
        payload, breakdown, output, forwarded_estimate, initial_remaining, saved, explicit_reasoning = prepared
        messages = payload.get("messages")

        if initial_remaining < 0:
            metrics.record(
                {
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
                }
            )
            return error_response(
                400,
                "Estimated context limit exceeded. Compact the session or reduce tool/file context.",
                "context_length_exceeded",
            )

        base_event: dict[str, Any] = {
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

        async def prepare_payload(lease: Any) -> JSONResponse | None:
            nonlocal messages, payload, route_name, research_trace
            # Passive verification and optional reload happen only after admission.
            ctx_fn = getattr(edge_provider, "loaded_context_length", None)
            if config.upstream_kind == "llamacpp":
                loaded_ctx = await ctx_fn(model) if callable(ctx_fn) else None
                if type(loaded_ctx) is not int or loaded_ctx < config.context_window:
                    return error_response(
                        503,
                        "llama.cpp native context/model verification failed; check /props and single-slot server.",
                        "upstream_context_mismatch",
                    )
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
                        metrics.record(
                            {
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
                            }
                        )
                        return error_response(
                            503,
                            context_mismatch_message(model, loaded_ctx, config.context_window),
                            error_type="upstream_context_mismatch",
                        )

            pressure = getattr(lease, "pressure", None)
            base_event["pressure_bypass"] = pressure == "soft" and (config.enable_web_rag or config.enable_memory)
            base_event["pressure"] = pressure or "unknown"
            cache_only = bool(
                pressure == "soft"
                and config.research_cache_under_pressure
                and config.web_research_mode == "auto"
                and isinstance(edge_webrag, AdaptiveWebRAG)
            )
            allow_optional_retrieval = (pressure in (None, "normal") or cache_only) and initial_remaining >= 96
            original_payload = payload
            factual_web = False

            # StateGateRouter (deterministic, zero LLM calls, inspects last user message only).
            if isinstance(messages, list):
                decide_fn = getattr(edge_router, "decide", None)
                if callable(decide_fn):
                    decision = await maybe_await(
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
                        isinstance(t, dict)
                        and t.get("type") == "function"
                        and isinstance(t.get("function"), dict)
                        and t["function"].get("name") == "alie_web_search"
                        for t in tools
                    )
                    if has_tool and payload.get("tool_choice") != "none":
                        hint = (
                            "[ALIE route: live research] Call alie_web_search once with a short "
                            "public search query, then answer using returned citations. "
                            "Never include private code, paths, keys or personal data."
                        )
                        candidate = {**payload, "messages": inject_user_context(messages, hint)}
                        if config.research_force_tool_choice and payload.get("tool_choice") in (None, "auto"):
                            candidate["tool_choice"] = {
                                "type": "function",
                                "function": {"name": "alie_web_search"},
                            }
                        if _context_left(config, candidate) >= 0:
                            payload, messages = candidate, candidate["messages"]
                            route_name = "WEB_TOOL"
                        else:
                            route_name = "WEB_TOOL_CONTEXT_LIMIT"
                    else:
                        route_name = "WEB_TOOL_UNAVAILABLE"
                        candidate = {
                            **payload,
                            "messages": inject_user_context(
                                messages,
                                "[ALIE: live research tool unavailable. Do not claim current facts were verified.]",
                            ),
                        }
                        if _context_left(config, candidate) >= 0:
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
                    user_query = _extract_clean_user_query(extract_last_user_text(messages))
                    user_query = resolve_followup_query(user_query, messages)
                    if user_query:
                        factual_web = factual_web_turn(user_query)
                        research_started = time.perf_counter()
                        activity.record(project_id, session_id, request_id, {"phase": "admission"})
                        kwargs: dict[str, Any] = {"project_id": project_id, "session_id": session_id}
                        if isinstance(edge_webrag, AdaptiveWebRAG):
                            kwargs["cache_only"] = cache_only
                            kwargs["progress"] = lambda event: activity.record(
                                project_id, session_id, request_id, event
                            )
                        records = await asyncio.to_thread(edge_webrag.retrieve, user_query, **kwargs)
                        extra_evidence: list[tuple[str, str, list[str]]] = []
                        if not cache_only and is_hf_query(user_query):
                            try:
                                hf_res = await search_hf_models(user_query, limit=6, timeout_s=4.0)
                                hf_text = format_hf_search_evidence(hf_res)
                                hf_lines = [f"• huggingface_hub (live_api): {row['url']}" for row in (hf_res.get("results") or [])[:5]]
                                if hf_text:
                                    extra_evidence.append(("ALIE Hugging Face Hub", hf_text, hf_lines))
                            except Exception:
                                pass
                        if not cache_only and is_github_query(user_query):
                            try:
                                gh_res = await search_github_repos(user_query, limit=5, timeout_s=4.0)
                                gh_text = format_github_search_evidence(gh_res)
                                gh_lines = [f"• github (live_api): {row['url']}" for row in (gh_res.get("results") or [])[:5]]
                                if gh_text:
                                    extra_evidence.append(("ALIE GitHub", gh_text, gh_lines))
                            except Exception:
                                pass
                        if not cache_only and wants_github_detail(user_query):
                            slug = extract_github_repo_slug(user_query)
                            if slug:
                                try:
                                    detail = await fetch_github_release_and_readme(slug[0], slug[1], timeout_s=4.0)
                                    detail_text = format_github_detail_evidence(detail)
                                    if detail_text:
                                        rel_url = (detail.get("release") or {}).get("url") or detail["url"]
                                        extra_evidence.append(("ALIE GitHub Release/README", detail_text, [f"• github_detail (live_api): {rel_url}"]))
                                except Exception:
                                    pass
                        if not cache_only and is_registry_query(user_query):
                            try:
                                reg_info = await lookup_package_from_query(user_query, timeout_s=4.0)
                                reg_text = format_registry_evidence(reg_info)
                                if reg_text and reg_info:
                                    extra_evidence.append((f"ALIE {reg_info['registry'].upper()}", reg_text, [f"• {reg_info['registry']} (live_api): {reg_info['url']}"]))
                            except Exception:
                                pass
                        if not cache_only and is_arxiv_query(user_query):
                            try:
                                ax_res = await search_arxiv_papers(user_query, limit=4, timeout_s=4.0)
                                ax_text = format_arxiv_evidence(ax_res)
                                ax_lines = [f"• arxiv (live_api): {row['url']}" for row in (ax_res.get("results") or [])[:4]]
                                if ax_text:
                                    extra_evidence.append(("ALIE arXiv", ax_text, ax_lines))
                            except Exception:
                                pass
                        research_ms = round((time.perf_counter() - research_started) * 1000, 1)
                        base_event["research_ms"] = research_ms
                        base_event["research_cache_only"] = cache_only
                        activity.record(
                            project_id,
                            session_id,
                            request_id,
                            {
                                "phase": "finished",
                                "status": "ok" if records else "no_evidence",
                                "count": len(records),
                                "elapsed_ms": research_ms,
                                "sources": [
                                    {"url": rec.source_url, "kind": rec.evidence_kind, "provider": rec.provider}
                                    for rec in records
                                ],
                            },
                        )
                        if records:
                            # Preserve complete citations; drop lowest-ranked records
                            # rather than dropping all evidence on a near-full context.
                            for count in range(len(records), 0, -1):
                                candidate = {
                                    **payload,
                                    "messages": edge_webrag.inject_evidence(messages, records[:count]),
                                }
                                if cache_only:
                                    candidate["messages"] = inject_user_context(
                                        candidate["messages"],
                                        "[ALIE: cached public evidence within its TTL; no new network lookup. Cite it accordingly.]",
                                    )
                                if _context_left(config, candidate) >= 0:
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
                        for label_title, text_block, trace_lines in extra_evidence:
                            candidate = {
                                **payload,
                                "messages": inject_user_context(messages, text_block),
                            }
                            if _context_left(config, candidate) >= 0:
                                payload = candidate
                                messages = payload["messages"]
                                base_event["evidence_records"] = int(base_event.get("evidence_records", 0)) + max(1, len(trace_lines))
                                if config.emit_research_in_reasoning:
                                    header = f"[{label_title} • {research_ms:.0f} ms • {len(trace_lines)} items]"
                                    block = "\n".join([header, *trace_lines]) + "\n\n"
                                    research_trace = (research_trace or "") + block
                    if not base_event.get("evidence_records"):
                        candidate = {
                            **payload,
                            "messages": inject_user_context(
                                messages,
                                "[ALIE: no usable live web evidence. Do not claim current facts were verified or invent citations.]",
                            ),
                        }
                        if _context_left(config, candidate) >= 0:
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
                    user_query = _extract_clean_user_query(extract_last_user_text(messages))
                    if user_query:
                        retrieve_fn = edge_memory.retrieve
                        if inspect.iscoroutinefunction(retrieve_fn):
                            mem_records = await retrieve_fn(project_id, user_query)
                        else:
                            mem_records = await asyncio.to_thread(retrieve_fn, project_id, user_query)
                        if mem_records:
                            fmt_fn = getattr(edge_memory, "format_for_context", None)
                            if callable(fmt_fn):
                                rendered = fmt_fn(
                                    mem_records,
                                    max_tokens=min(config.memory_max_tokens, max(0, initial_remaining - 64)),
                                )
                            else:
                                rendered = "\n".join(str(r) for r in mem_records)
                            if rendered and rendered.strip():
                                messages = inject_user_context(messages, rendered)
                                payload = dict(payload)
                                payload["messages"] = messages

            if (
                route_name == "WEB"
                and factual_web
                and base_event.get("evidence_records")
                and config.web_reasoning_effort is not None
                and not explicit_reasoning
            ):
                # Only factual auto-retrieval turns with evidence; coding/tool turns
                # and explicit client choices are preserved.
                payload = {**payload, "reasoning_effort": config.normalize_reasoning(config.web_reasoning_effort)}
            if payload is not original_payload and _context_left(config, payload) < 0:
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
                breakdown["remaining_tokens_est"] = (
                    config.context_window - config.context_safety_tokens - output - breakdown["forwarded_tokens_est"]
                )
            return None

        def diagnostic_headers() -> dict[str, str]:
            return {
                "x-request-id": request_id,
                "x-alie-route": route_name or "DIRECT",
                "x-alie-pressure-bypass": str(base_event.get("pressure_bypass", False)).lower(),
                "x-alie-context-remaining-est": str(breakdown["remaining_tokens_est"]),
                "x-alie-prompt-saved-est": str(saved),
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
                k: v
                for k, v in payload.items()
                if k
                not in (
                    "tools",
                    "tool_choice",
                    "functions",
                    "function_call",
                    "stream",
                    "stream_options",
                    "max_tokens",
                    "max_completion_tokens",
                )
            }
            recovery_payload["messages"] = recovery_messages
            recovery_payload["stream"] = False
            recovery_payload["reasoning_effort"] = config.normalize_reasoning("none")
            recovery_payload["max_tokens"] = min(output, 512)
            if _context_left(config, recovery_payload) < 0:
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
                async with watch_disconnect(request), acquire_slot(request_id) as lease:
                    refusal = await prepare_payload(lease)
                    if refusal is not None:
                        return refusal
                    base_event["route"] = route_name
                    base_event["estimated_prompt_tokens"] = breakdown["forwarded_tokens_est"]
                    resp = await edge_provider.chat_completion(payload)
            except AdmissionRejected as exc:
                metrics.requests_rejected += 1
                resp_obj = admission_rejected_response(exc)
                metrics.record(
                    {
                        **base_event,
                        "status_code": resp_obj.status_code,
                        "reason": exc.reason,
                        "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                    }
                )
                return resp_obj
            except UpstreamError as exc:
                if exc.status_code >= 500:
                    record_gov_failure(edge_governor)
                metrics.record(
                    {
                        **base_event,
                        "status_code": exc.status_code,
                        "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                    }
                )
                return upstream_error_response(exc)
            except asyncio.CancelledError:
                metrics.record(
                    {
                        **base_event,
                        "status_code": 499,
                        "cancelled": True,
                        "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                    }
                )
                raise

            if resp.status_code >= 500:
                record_gov_failure(edge_governor)
            else:
                record_gov_success(edge_governor)
            rewritten = rewrite_upstream_ctx_mismatch(
                resp.status_code, resp.body, model=model, expected_window=config.context_window
            )
            if rewritten is not None:
                metrics.record(
                    {
                        **base_event,
                        "status_code": 503,
                        "reason": "upstream_context_mismatch",
                        "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                    }
                )
                return rewritten
            observer = CompletionObserver()
            if resp.status_code == 200:
                observer.nonstream(resp.body)
            report = observer.report()
            recovered = False
            out_body = resp.body
            if resp.status_code == 200 and config.recover_reasoning_only_final and report["reasoning_only_final"]:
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
            metrics.record(
                {
                    **base_event,
                    **report,
                    "reasoning_only_recovered": recovered,
                    "status_code": resp.status_code,
                    "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                }
            )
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
            async with watch_disconnect(request):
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
            resp_obj = admission_rejected_response(exc)
            metrics.record(
                {
                    **base_event,
                    "status_code": resp_obj.status_code,
                    "reason": exc.reason,
                    "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                }
            )
            return resp_obj
        except UpstreamError as exc:
            rewritten = rewrite_upstream_ctx_mismatch(
                exc.status_code, exc.body, model=model, expected_window=config.context_window
            )
            await _cleanup_stream()
            if rewritten is not None:
                metrics.record(
                    {
                        **base_event,
                        "status_code": 503,
                        "reason": "upstream_context_mismatch",
                        "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                    }
                )
                return rewritten
            if exc.status_code >= 500:
                record_gov_failure(edge_governor)
            metrics.record(
                {
                    **base_event,
                    "status_code": exc.status_code,
                    "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                }
            )
            return upstream_error_response(exc)
        except asyncio.CancelledError:
            await _cleanup_stream()
            metrics.record(
                {
                    **base_event,
                    "status_code": 499,
                    "cancelled": True,
                    "latency_ms": round((time.perf_counter() - started) * 1000, 2),
                }
            )
            raise
        except BaseException:
            record_gov_failure(edge_governor)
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
                        "choices": [
                            {
                                "index": 0,
                                "delta": {"role": "assistant", "reasoning_content": research_trace},
                                "finish_reason": None,
                            }
                        ],
                    }
                    yield f"data: {json.dumps(trace_event, ensure_ascii=False, separators=(',', ':'))}\n\n".encode(
                        "utf-8"
                    )
                async for chunk in sse_with_keepalive(upstream_iter, config.sse_keepalive_s):
                    observer.feed(chunk)
                    if ttft_ms is None and observer.first_token_seen:
                        ttft_ms = round((time.perf_counter() - started) * 1000, 2)
                    if config.recover_reasoning_only_final and (
                        held_stop_chunks
                        or b'"finish_reason":"stop"' in chunk
                        or b'"finish_reason": "stop"' in chunk
                        or b'"finish_reason":"length"' in chunk
                        or b'"finish_reason": "length"' in chunk
                        or chunk.strip() == b"data: [DONE]"
                    ):
                        held_stop_chunks.append(chunk)
                        continue
                    yield chunk
                if config.recover_reasoning_only_final and observer.report()["reasoning_only_final"]:
                    recovered_text = await _recover_reasoning_only(observer.reasoning_text())
                    if recovered_text is not None:
                        recovered = True
                        rec_chunk = {
                            "id": f"alie-recover-{request_id}",
                            "object": "chat.completion.chunk",
                            "model": model or "",
                            "choices": [
                                {
                                    "index": 0,
                                    "delta": {"content": recovered_text},
                                    "finish_reason": None,
                                }
                            ],
                        }
                        yield f"data: {json.dumps(rec_chunk, ensure_ascii=False, separators=(',', ':'))}\n\n".encode(
                            "utf-8"
                        )
                for held in held_stop_chunks:
                    yield held
                record_gov_success(edge_governor)
            except asyncio.CancelledError:
                cancelled = True
                status_code = 499
                raise
            except Exception:
                status_code = 502
                record_gov_failure(edge_governor)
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
