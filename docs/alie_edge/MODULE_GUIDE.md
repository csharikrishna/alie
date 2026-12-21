# ALIE Edge Module Guide

Concise map of every module in `alie/edge/`, `scripts/edge/`, `config/opencode_profiles/`, and `tests/test_edge_*.py`.

---

## 1. `alie/edge/` — Gateway Package

### Entrypoints & Unified CLI
| Module | Responsibility |
|---|---|
| `__init__.py` | Package exports and version marker |
| `__main__.py` | Uvicorn gateway runner (`python -m alie.edge --config ...`) |
| `cli.py` | Unified `alie-edge` CLI (`install`, `doctor`, `setup`, `start`, `stop`, `restart`, `status`/`health`, `logs`, `test`, `update`, `model`, `bench`) |
| `setup.py` | Isolated workstation & OpenCode v1 profile generator (no overwrites) |
| `remote.py` | Paired remote host/profile validation (`load_remote_pair`) and foreground runner |
| `rehearsal.py` | Same-machine split-workstation lab runner (Edge `8001` + OpenCode Web `4097` + temp XDG/key) |
| `rehearsal_checks.py` | Acceptance checks and smoke probes for `rehearsal.py` |

### HTTP App, Routers & Helpers
| Module | Responsibility |
|---|---|
| `app.py` | Thin FastAPI factory wiring middleware, lifespan, `/health`, `/ready`, `/v1/models`, `/status`, `/metrics`, `/dashboard`, and routers |
| `http_helpers.py` | Reusable scope, auth, bounded-body, error, disconnect, and context-injection helpers |
| `metrics.py` | Structured metrics collector (`MetricsCollector` / `_MetricsCollector`), latency & JSONL rotation |
| `routes_chat.py` | `/v1/chat/completions` (payload prep, reasoning-only recovery, non-stream & SSE streaming) |
| `routes_research.py` | `/v1/research` (including NDJSON streaming) and `/v1/research/activity` endpoints |
| `routes_memory.py` | `/v1/memory` CRUD endpoints (scoped SQLite FTS5) |
| `routes_models.py` | `/v1/models/local`, `/v1/models/hf/inspect`, and streamed `/v1/models/hf/pull` |
| `hf_models.py` | Safe HF URL parser (`huggingface.co`/`hf.co`), live Hub search, follow-up resolver, GGUF listing, VRAM fit badges, passive Ollama slot & streaming pull helpers |
| `github_search.py` | Safe read-only GitHub repository search plus latest release & README fetcher |
| `registry_search.py` | Safe read-only PyPI & npm latest-version lookup helper |
| `arxiv_search.py` | Safe read-only arXiv Atom API paper search helper |
| `dashboard.py` | Same-origin HTML workstation dashboard + HF model-slot importer (`/dashboard`) |
| `activity.py` | Session-scoped research activity ring buffer / event model |

### Runtime, Admission & Configuration
| Module | Responsibility |
|---|---|
| `config.py` | `EdgeConfig` dataclass, validation, loopback/auth enforcement, `safe_summary()`, `load_config()` |
| `proxy.py` | `OllamaProvider`, `LlamaCppProvider`, passive `/api/tags` & `/api/ps`, SSE keepalive, runtime context checks |
| `governor.py` | `ResourceGovernor`: single-flight lease (`max_concurrent: 1`), resident-aware VRAM/RAM/commit/thermal thresholds |
| `context.py` | Prompt/tool token estimation and context-budget helpers |
| `ollama_context.py` | Read-only Ollama `num_ctx` verification and opt-in alias creation (`--fix-ollama-ctx`) |
| `workstation.py` | Workstation profiling and runtime adaptation helpers |
| `performance.py` | Performance profile helpers and cache/fit calculations |

### Routing, Research & Memory
| Module | Responsibility |
|---|---|
| `router.py` | Rule-based `RoutingDecision`, stale evidence stripping, secret guards, opt-in Web-RAG routing |
| `webrag.py` | `AdaptiveWebRAG`: cache, circuit breaker, SSRF/redirect guards, evidence packing |
| `research.py` | `ParallelResearch`, pinned-HTTPS collectors, HTML paragraph extraction, Wikipedia extracts, history pruning |
| `parallel_mcp.py` | Optional anonymous hosted MCP research client (explicit opt-in) |
| `opencode_research.py` | Generates optional OpenCode native `alie_web_search` tool wrapper |
| `opencode_models.py` | Generates optional OpenCode native `alie_models` tool wrapper (HF inspect, VRAM fit, slot list, gated pull) |
| `opencode_memory.py` | Generates optional OpenCode native `alie_memory` tool wrapper (scoped SQLite FTS5 save/search/list/delete) |
| `browser_panel.py` | Optional local browser activity panel generator |
| `memory.py` | `ProjectMemoryStore`: workspace/project-scoped SQLite FTS5 store with secret rejection |

### Benchmarks
| Module | Responsibility |
|---|---|
| `benchmark.py` | Synthetic strict six-tool token reduction & mocked ASGI proxy overhead benchmarks |
| `research_benchmark.py` | Synthetic parallel research early-cutoff benchmark |

---

## 2. `scripts/edge/` — Windows Launchers & Utilities

See [`scripts/edge/README.md`](../../scripts/edge/README.md) for usage and flags.
- `_Common.ps1` — shared DPAPI `-KeyFile` loader, `.venv` Python resolver, `/api/tags` URL normalizer
- `alie.ps1` — unified CLI wrapper (pure-PS `start client` path requires no Python on thin laptops)
- `Start-ALIE-Edge.ps1`, `Stop-ALIE-Edge.ps1`, `Test-ALIE-EdgeHealth.ps1`, `Switch-OpenCodeProfile.ps1`
- `Start-ALIE-Host.ps1`, `Start-OpenCode-Laptop.ps1`, `Start-ALIE-Rehearsal.ps1`, `sweep_context.py`

---

## 3. `config/opencode_profiles/`

See [`config/opencode_profiles/README.md`](../../config/opencode_profiles/README.md). Contains `opencode.laptop-remote.json` (current `alie` provider schema) and legacy static Profiles A/B/C/D.

---

## 4. `tests/test_edge_*.py` — Edge Test Suite

All Edge tests run locally with mocked transports/temp SQLite (no live GPU, model downloads, or internet required). Run with:
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_edge_*.py -q
```

| Test File | Covers |
|---|---|
| `test_edge_dataflow.py` | Request/response dataflow regression witnesses |
| `test_edge_governor.py` | Single-flight lease, VRAM/RAM/commit/thermal thresholds |
| `test_edge_memory.py` | Scoped SQLite FTS5 memory store & secret rejection |
| `test_edge_performance.py` | Performance runtime & context/cache helpers |
| `test_edge_proxy.py` | Loopback checks, auth, non-stream & SSE streaming proxy |
| `test_edge_rehearsal.py` | Same-machine split-workstation rehearsal checks |
| `test_edge_remote_workstation.py` | Paired remote config/profile validation |
| `test_edge_research.py` | Parallel research, pinning, redirect blocking, pruning |
| `test_edge_router.py` | Rule-based routing & stale evidence stripping |
| `test_edge_runtime_efficiency.py` | Strict six-tool profile, compaction, `num_ctx`, scoping |
| `test_edge_webrag.py` | `AdaptiveWebRAG` cache, circuit breaker, bounds |
| `test_edge_workstation.py` | Workstation setup & isolated profile generation |
| `test_edge_cli.py` | Unified `alie-edge` CLI subcommands (added with `cli.py`) |
