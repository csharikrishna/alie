# ALIE Edge — Architecture Decision Records (ADRs)

> **Status:** Phase 0 baseline decisions (pre-implementation).

## ADR-001: Explicit External-Inference Gateway Mode
- **Context:** Existing `alie/governor.py` (L9), `alie/hardware.py` (L164), `alie/hardware_profiles.py` (L294), and `alie/lab_monitor.py` (L5) enforce a hardcoded `1024 MiB` VRAM reserve for managed `llama-swap` deployments (`C:\ALIE-035-light`, `C:\ALIE-042-light`). Under Ollama `16k-q8` (`qwen3.5-4b-salieri:q4_k_m`), the model already occupies `~3,105 MiB` VRAM on a `4,096 MiB` (`3,935 MiB` usable) GTX 1650, leaving `~830 MiB` free.
- **Decision:** Add an explicit `external-inference` / gateway mode inside `alie/edge/` rather than modifying global `RESERVE` constants in `governor.py`, `hardware.py`, or `lab_monitor.py`.
- **Consequences:** Existing managed lab invariants and `C:\ALIE-035-light` / `C:\ALIE-042-light` tests remain 100% unchanged and fail-closed.

## ADR-002: Gateway Port `8000` (vs `8090`)
- **Context:** Managed ALIE v0.4.2 (`Start-ALIE.ps1` / `LabService`) uses `127.0.0.1:8090`. OpenCode Web uses `127.0.0.1:4096`. Ollama uses `127.0.0.1:11434`. At Phase 0 snapshot, ports `4096`, `8000`, `8090`, `8099`, and `11434` were all free.
- **Decision:** Bind ALIE Edge to **`127.0.0.1:8000`** by default. Keep `8090` strictly reserved for ALIE managed `llama-swap` lab runs.
- **Consequences:** Both stacks can coexist without port collision or accidental traffic cross-wiring; operators can switch OpenCode cleanly between `11434` (Option A) and `8000` (Option B).

## ADR-003: Session & Project Isolation Fallback Strategy
- **Context:** OpenAI-compatible clients like OpenCode (`@ai-sdk/openai-compatible`) do not guarantee custom ALIE headers (`x-alie-operation-id`, `x-alie-project-id`).
- **Decision:** Derive scope deterministically in priority order:
  1. Explicit `x-alie-project-id` / `x-alie-session-id` header (validated against strict scope regex).
  2. Configured default workspace scope in Edge config (e.g., `opencode-default`).
  3. Never silently share mutable memory/state across distinct declared scopes; fail closed on invalid scope identifiers.
- **Consequences:** Clean isolation when headers are present; predictable single-workspace behavior for stock OpenCode V1.

## ADR-004: SQLite FTS5 Before Vector Retrieval (`sqlite-vec` / `fastembed`)
- **Context:** Both `C:\ALIE-042-light\venv\Scripts\python.exe` and system Python 3.12.10 have `fastapi`, `uvicorn`, `httpx`, `pytest`, `pydantic`, and `yaml`, but **neither** has `sqlite_vec` or `fastembed`. System free RAM at snapshot was `6.27 GB / 15.84 GB` with `14.64 GB` commit used. `alie/knowledge_embed.py` requires `>=3 GiB` RAM and pinned local assets.
- **Decision:** Phase 5 knowledge retrieval uses **`alie/knowledge_store.py` in FTS5-only mode** (zero extra Python dependencies, zero extra VRAM, negligible RAM). Native `sqlite-vec` and CPU `fastembed` remain strictly opt-in deferred work.
- **Consequences:** Reliable, deterministic local code/doc search immediately without risky native DLL builds or RAM pressure.

## ADR-005: Resident-Model-Aware Resource Governor
- **Context:** A naive VRAM check (`free_vram >= 1024 MiB`) rejects valid `16k-q8` (`~830 MiB` free) requests even when the model is *already loaded* and needs 0 additional VRAM. Conversely, uncontrolled host RAM/commit pressure can trigger Windows paging or OOM on a 15.84 GB host (`6.27 GB` free before model load).
- **Decision:** Gate requests in `external-inference` mode using:
  - **Single-flight lease:** max 1 active generation (`429`/`503` or bounded queue wait with timeout on contention).
  - **Host RAM & commit floor:** reuse `hardware.windows_commit()` / `psutil` checks (configurable warn/block thresholds, e.g., warn `< 2.0 GiB`, reject `< 1.0 GiB` free RAM/commit so Windows stays responsive).
  - **Resident-aware VRAM check:** query `nvidia-smi` / `GET /api/ps` to distinguish *model already resident* (`free >= 256 MiB` thermal/WDDM floor) vs *cold load* (`free >= model_headroom`).
  - **Thermal guard:** warn at `>= 82°C`, pause/reject new dispatches at `>= 90°C` (baseline idle GPU temp was `66.3°C` at 0% util).
- **Consequences:** Allows `16k-q8` (`~830 MiB` free) to run safely while still protecting the laptop from paging, thermal runaway, or concurrent GPU contention.

## ADR-006: Permissive Passthrough for OpenAI/Ollama `/v1` Fields
- **Context:** `alie/requests.py::normalize_body` enforces a closed `ALLOWED` field set, `len(tool_calls) <= 1`, and `model == profile.alias` (`local-worker`/`local-architect`), which rejects valid OpenCode/Ollama fields (`reasoning`/`thinking`, `parallel_tool_calls`, multiple tool calls, `qwen3.5-4b-salieri:q4_k_m`).
- **Decision:** Do **not** route Edge traffic through `requests.normalize_body`. Use a dedicated bounded JSON passthrough validator in `alie/edge/` that enforces size limits, loopback/model checks, message hygiene, and single-flight leasing while preserving valid Ollama/OpenAI tool and reasoning fields.
- **Consequences:** Full compatibility with OpenCode V1 (`tool_call: true`, `reasoning: true`) without weakening `requests.py` for managed `llama-swap`.

## ADR-007: OpenCode V1 Profiles (A / B / C / D)
- **Context:** Operators need clear, reproducible modes for rollback, daily coding, low-VRAM safety, and optional web/knowledge research.
- **Decision:** Define four explicit OpenCode V1 profiles (applied via `opencode.json` or helper config, never overwriting user configs silently):
  - **Profile A — Rollback (Direct Ollama):** `baseURL: http://127.0.0.1:11434/v1`, `qwen3.5-4b-salieri:q4_k_m`, `16k-q8`, no Web-RAG, no ALIE Edge.
  - **Profile B — Default Edge Coding (Recommended):** `baseURL: http://127.0.0.1:8000/v1`, ALIE Edge enabled with single-flight lease, stale-evidence cleanup, telemetry, Web-RAG **off** by default.
  - **Profile C — Edge + Opt-in Research:** Same as B with explicit Web-RAG routing enabled (`zcode_compat.route_query` + SSRF-guarded fetch + cache/circuit breaker) and/or MCP knowledge search.
  - **Profile D — Low-VRAM Safe Mode:** `baseURL: http://127.0.0.1:8000/v1` paired with Ollama `8k-q8` (`~1,006 MiB` free VRAM) for heavy desktop multitasking or elevated GPU thermals.
- **Consequences:** Every profile is local-only, reversible, and matched to measured GTX 1650 headroom.

## ADR-008: Passive Health Probes Only
- **Context:** During Phase 0 auditing, running `ollama list` when Ollama was stopped auto-launched the Ollama desktop/server (`ollama.exe` + `ollama app.exe`), which also risks Ollama Desktop overriding env settings to `8192` ctx / `f16` KV / `fit=1024`.
- **Decision:** ALIE Edge and all scripts must probe Ollama via `GET http://127.0.0.1:11434/api/tags` (or `/api/ps`) with short HTTP timeouts, never by shelling out to `ollama list`. Launch Ollama only explicitly via `qwen35-salieri-bench/start-ollama-salieri.ps1`.
- **Consequences:** No accidental daemon launches or silent KV-cache profile overrides.

## ADR-009: Routing Decision Taxonomy (Inspired by `H:\ISH` StateGate)
- **Context:** `H:\ISH\stategate\router.py` uses latent model probes (requires internal weights/activations), which are unavailable behind an HTTP proxy to Ollama.
- **Decision:** Adopt only the **routing decision schema / action taxonomy** (`route` in `direct|rag|knowledge|verify|abstain`, `confidence`, `reason`, `latency_ms`) for telemetry and rule-based routing in `alie/edge/router.py`. Do not copy code or assume latent probe access.
- **Consequences:** Clean structured telemetry and future extensibility without pulling in heavy ML dependencies.
