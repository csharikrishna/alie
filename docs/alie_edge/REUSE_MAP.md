# ALIE Edge — Reuse Map

> **Principle:** Reuse ALIE v0.4.2's standalone utilities directly; avoid coupling to `LabService`, `SwapRuntime`, `requests.normalize_body`, or hardcoded `1024 MiB` VRAM reserves.

## 1. Reuse Directly (As-Is, No Modification)

| Existing Module | Symbol(s) | How `alie/edge/` Uses It |
|---|---|---|
| `alie/zcode_compat.py` (L53–63) | `is_loopback_host(host)` | Enforce loopback-only bind & upstream URL validation |
| `alie/zcode_compat.py` (L66–73) | `redact_headers_for_log(headers)` | Strip `Authorization`/secret headers from logs & telemetry |
| `alie/zcode_compat.py` (L1171–1214) | `_extract_clean_user_query`, `route_query(query)`, `should_fetch_web_rag(query)` | Lightweight heuristic query routing (blocks code/long prompts, credential check, temporal/entity scoring) |
| `alie/zcode_compat.py` (L1229–1350) | `fetch_web_rag_snippets(...)` | Opt-in Web-RAG fetch with LRU cache (`64`, TTL `300s`) and circuit breaker (`3` fails -> `30s` open) |
| `alie/zcode_compat.py` (L1357–1367) | `strip_stale_web_rag_evidence(messages)` | Remove old `[UNTRUSTED_WEB_SEARCH_EVIDENCE...]` blocks from prior turns |
| `alie/zcode_compat.py` (L1370–1402) | `maybe_enrich_messages_with_web_rag(messages, enabled, fetcher)` | End-to-end strip -> route -> fetch -> prepend untrusted evidence block |
| `alie/knowledge_web.py` (L18–32) | `public_url(url)` | SSRF guard for any opt-in outbound web access (note: lacks DNS pinning compared to `PinnedHTTPS` at L65–80) |
| `alie/knowledge_store.py` (L25, L50+) | `KnowledgeStore(path, workspace, read_only=...)`, `SCOPE` regex | Phase 5 workspace-scoped SQLite FTS5 indexing & search (no `sqlite-vec`/`fastembed` needed) |
| `alie/knowledge_mcp.py` (L12–19) | `frame_untrusted_output(...)` | Wrap retrieved evidence/tool output as untrusted data |
| `alie/hardware.py` (L9–16, L94–123) | `windows_commit()`, `snapshot()` | Read host RAM/commit (`GlobalMemoryStatusEx`) and GPU telemetry (`nvidia-smi` CSV) |
| `alie/resource_gate.py` | `ResourceGate` | Optional cross-process coordination lock (`%LOCALAPPDATA%\ALIE\resource-v1.lock`) for heavy background indexing |
| `alie/common.py` | `ContractError`, `strict_json`, `canonical` | Shared error type and deterministic JSON serialization |

## 2. Reference Patterns Only (Do Not Import Directly)

| Existing Module | Pattern / Idea | Reason Not Imported Directly |
|---|---|---|
| `alie/lab_service.py` (L18–46, L356–402) | `ClientAdmission` middleware & SSE `: keepalive\n\n` every `4s` idle | `LabService` is tightly coupled to `ledger`, `watchdog`, `abort`, `resource_gate`, and `SwapRuntime` |
| `H:\ISH\stategate\router.py` | `RoutingDecision` schema (`route`, `confidence`, `reason`, `latency_ms`) | Latent-weight probes don't work over HTTP to Ollama; copy concept only |
| `C:\Users\cshar\Documents\Test_ALIE\compact_search_mcp.py` | Compact stdio MCP web search (`MAX_RESULTS=4`, `MAX_OUTPUT_CHARS=1800`) | Lacks session reuse, caching, rate limits, `Mcp-Session-Id` cleanup, opt-in gate; reference for Phase 6 hardening |

## 3. Do NOT Reuse in `alie/edge/`

| Existing Module | Reason |
|---|---|
| `alie/lab_runtime.py` (`SwapRuntime`) | Assumes `llama-swap` `/upstream/{alias}/v1/chat/completions/input_tokens`, llama.cpp `/slots`, `local-worker`/`local-architect` aliases, and unauth-401 probe on `native_port` |
| `alie/governor.py` (`RESERVE`) | Hardcodes `vram: 1024 MiB`, which rejects Ollama `16k-q8` (`~830 MiB` free VRAM) |
| `alie/lab_monitor.py` (`Watchdog`) | Imports `governor.RESERVE` and faults/quarantines on any reserve breach |
| `alie/hardware.py` (`preflight`) | Hardcodes `1024 MiB` VRAM reserve (use `snapshot()` + `windows_commit()` directly instead) |
| `alie/hardware_profiles.py` (`select_model`) | Hardcodes `vram_reserve=1024*MIB` and pinned managed models |
| `alie/requests.py` (`normalize_body`) | Closed `ALLOWED` keys, `len(tool_calls)<=1`, `model==profile.alias` — breaks OpenCode/Ollama fields (`reasoning`, multi-tool, `qwen3.5-4b-salieri:q4_k_m`) |
| `alie/knowledge_embed.py` | Requires `fastembed` (not installed) and `>=3 GiB` RAM + pinned local assets |
| `alie/knowledge_native.py` | Linux-only `vec0.so` build script (`sqlite_vec` not installed) |

## 4. Minimal New Package: `alie/edge/`

Small, focused, zero new pip dependencies (`fastapi`, `uvicorn`, `httpx`, `pydantic`, `psutil`, `pyyaml` are all already installed):

| File | Responsibility |
|---|---|
| `alie/edge/__init__.py` | Package marker & version |
| `alie/edge/config.py` | Typed dataclass config: host/port (`127.0.0.1:8000`), upstream URL (`http://127.0.0.1:11434/v1`), timeouts, single-flight wait limit, RAM/VRAM/thermal thresholds, `web_rag_enabled` (default `False`), telemetry JSONL path, optional Bearer token |
| `alie/edge/governor.py` | `EdgeGovernor`: single-flight `asyncio.Semaphore(1)` lease + resident-model-aware VRAM/RAM/commit/thermal admission (uses `hardware.snapshot()` + `windows_commit()` + cached Ollama `/api/ps`) |
| `alie/edge/router.py` | `RoutingDecision` dataclass + wrapper around `zcode_compat.route_query` / `strip_stale_web_rag_evidence` / opt-in `maybe_enrich_messages_with_web_rag` |
| `alie/edge/proxy.py` | `OllamaUpstream`: async `httpx.AsyncClient(trust_env=False)`, passive `GET /api/tags` & `/api/ps` health check, `/v1/models` & `/v1/chat/completions` streaming SSE passthrough with keepalive and client-disconnect cancellation |
| `alie/edge/metrics.py` *(originally planned as `telemetry.py`)* | Structured metrics/telemetry collector (request id, scope, route, latency, TTFT, status, redacted headers — never prompts/keys by default) |
| `alie/edge/app.py` | FastAPI `create_edge_app(config)` exposing `GET /health`, `GET /v1/models`, `POST /v1/chat/completions`, `GET /edge/status` |
| `alie/edge/__main__.py` | CLI runner: `python -m alie.edge --config ...` (plus optional subcommand in `alie/cli.py` later) |

## 5. Planned Companion Files (Later Phases)
- `tests/test_edge_*.py`: unit & mocked-upstream integration tests (no live GPU required).
- `scripts/edge/Start-ALIE-Edge.ps1`: safe Windows launcher (checks passive `/api/tags`, never runs `ollama list`, binds `127.0.0.1:8000`). *(Originally sketched as `scripts/Start-AlieEdge.ps1`.)*
- `config/alie_edge.example.yaml`: example Profile B/C/D configurations.
