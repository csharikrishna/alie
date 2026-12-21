# ALIE API & Unified CLI Reference

Reference for **ALIE Edge** HTTP endpoints, the unified `alie-edge` CLI, and legacy managed-core CLIs.

---

## 1. ALIE Edge HTTP API (`127.0.0.1:8000`)

When `gateway_api_key` (`ALIE_EDGE_API_KEY`) is configured, protected endpoints require `Authorization: Bearer <key>`. If `protect_diagnostics: true`, diagnostic endpoints (`/status`, `/metrics`, `/dashboard`) also require Bearer auth.

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Basic liveness check (never loads a model) |
| `GET` | `/ready` | Readiness check including passive upstream reachability |
| `GET` | `/v1/models` | Proxied model catalog from upstream |
| `GET` | `/v1/models/local` | Passive local Ollama inventory (`/api/tags`) and loaded VRAM slot (`/api/ps`) |
| `POST` | `/v1/models/hf/inspect` | Read-only Hugging Face GGUF listing with file sizes and VRAM fit badges (blocked offline) |
| `POST` | `/v1/models/hf/pull` | Opt-in NDJSON streaming pull into loopback Ollama (`hf.co/<org>/<repo>:<quant>`, blocked offline) |
| `POST` | `/v1/chat/completions` | OpenAI-compatible chat/tool/reasoning proxy (non-stream & SSE with keepalive) |
| `POST` | `/v1/research` | Explicit research endpoint (supports NDJSON streaming) |
| `GET` | `/v1/research/activity` | Session-scoped research activity feed (requires `x-alie-project-id` & `x-alie-session-id`) |
| `GET` / `POST` / `DELETE` | `/v1/memory` | Scoped project memory CRUD (SQLite FTS5, when `enable_memory: true`) |
| `GET` | `/status` | Live lease, upstream, governor pressure, and `last_context` summary |
| `GET` | `/metrics` | Structured JSON metrics counters and latency snapshots |
| `GET` | `/dashboard` | Same-origin HTML workstation dashboard + HF model-slot importer (no CDN, no polling) |

### Scoping Headers
- `x-alie-project-id`: Project scope identifier (`[A-Za-z0-9._-]{1,64}`).
- `x-alie-session-id`: Explicit session identifier.
- `x-opencode-session-id`: OpenCode v1 session header (accepted when `trust_opencode_session_header: true`).

Unscoped requests receive no persistent project memory or scoped cache reuse.

---

## 2. Unified `alie-edge` CLI

Invoke via `alie-edge <command>` (inside `.venv`), `python -m alie.edge.cli <command>`, or `.\scripts\edge\alie.ps1 <command>` (Windows PowerShell wrapper; keeps pure-PS `start client` path with no Python required on thin laptops).

Default state directory: `~/.alie/edge` (override with `--state-dir`).

| Command | Summary |
|---|---|
| `install [--extras test,windows]` | Checks Python >= 3.11, creates `.venv` if missing, installs with `config/python-constraints.txt` |
| `doctor [--mode single\|server\|client] [--config ...] [--profile ...] [--upstream ...]` | Read-only preflight (deps, OpenCode v1, passive Ollama `/api/tags`, loopback check, `num_ctx`, ports, key presence); exits non-zero on failure |
| `setup --mode single\|server --workspace <dir> [--model ...] [--bind-host ...] [--online] [--parallel-search] [--fix-ollama-ctx]` | Thin wrapper over `alie.edge.setup`; never overwrites existing files |
| `start single\|server\|client [--config ...] [--profile ...] [--workspace ...] [--key-file ...] [--foreground]` | Launches Edge (detached with PID + metadata + logs) or delegates `client` to `Start-OpenCode-Laptop.ps1` |
| `stop [--state-dir ...]` | Stops ONLY owned Edge PID after strict identity + creation-time verification (never kills by port/name) |
| `restart [...]` | Verified `stop` followed by `start` with saved metadata |
| `status` / `health [--config ...] [--port ...] [--key-file ...] [--project-id ...]` | Probes `/health`, `/ready`, `/v1/models`, passive Ollama `/api/tags`, PID liveness, RAM/VRAM; exits non-zero if unhealthy |
| `logs [--lines 100] [--follow] [--stderr]` | Tails `edge.stdout.log` / `edge.stderr.log` |
| `test [--mode unit\|smoke\|rehearsal] [--model ...]` | Runs Edge unit pytest, rehearsal `--smoke-only`, or full rehearsal |
| `update` | Verifies clean git tree, runs editable reinstall with constraints, then runs `doctor` |
| `model list\|search\|inspect\|pull` | Passive Ollama slot listing, live HF Hub search, GGUF inspection w/ VRAM fit, and streamed `hf.co/...` pull |
| `bench --compare --model <id> [--runs 3]` | Alternating warm benchmark table comparing Direct Ollama vs ALIE Edge on this GPU |

### Direct Module CLIs (Still Supported)
- `python -m alie.edge --config <edge.yaml>` — run Uvicorn gateway directly
- `python -m alie.edge.setup --help` — generate isolated Edge + OpenCode profiles
- `python -m alie.edge.remote --help` — validate & run remote RTX host pair
- `python -m alie.edge.rehearsal --help` — isolated same-machine split-workstation lab
- `python -m alie.edge.ollama_context --help` — read-only `num_ctx` check (opt-in `--fix-ollama-ctx`)
- `python -m alie.edge.benchmark --help` — synthetic/mocked Edge benchmarks
- `python -m alie.edge.research_benchmark --help` — synthetic parallel research benchmark

---

## 3. Legacy Managed Core Interfaces

- **Inference:** authenticated loopback `GET /health`, `GET /v1/models`, `POST /v1/chat/completions` (see [OPERATIONS_V0131.md](./OPERATIONS_V0131.md)).
- **Managed context:** `python -m alie.agent_cli --help` (see [AGENT_MEMORY.md](./AGENT_MEMORY.md), [MEMORY.md](./MEMORY.md)).
- **Knowledge & MCP:** `python -m alie.knowledge_cli --help`, `alie.knowledge_mcp` (see [KNOWLEDGE.md](./KNOWLEDGE.md), [RESEARCH.md](./RESEARCH.md)).
- **Operations:** `python -m alie.cli --help` (`version`, `doctor --work <path> [--full-hashes]`, `backup`, `restore`; see [RECOVERY.md](./RECOVERY.md)).
