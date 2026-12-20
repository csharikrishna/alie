# ALIE Edge Deployment & Operations Guide

> For the new model-independent setup CLI, lean build profile, dashboard and paired benchmarking, start with [adaptive workstation setup](WORKSTATION.md).

Concise operator runbook for running OpenCode Web v1.19.6 -> ALIE Edge (`127.0.0.1:8000`) -> Ollama v0.40.24 (`127.0.0.1:11434/v1`) on Windows 11 with a 4 GB GTX 1650 (`qwen3.5-4b-salieri:q4_k_m`, `16k-q8` profile).

## 1. Prerequisites & Runtime Avoidance Notes

- **Do NOT use Ollama Desktop (`ollama app.exe`)**: the desktop app overrides environment variables with `8192` ctx / `f16` KV / `fit=1024`. Always start Ollama via `qwen35-salieri-bench\start-ollama-salieri.ps1`.
- **Do NOT use `ollama list` as a passive health check**: on Windows, calling `ollama list` when the server is stopped auto-launches Ollama Desktop and the daemon. Use a passive HTTP check (`GET http://127.0.0.1:11434/api/tags`) instead.
- **No concurrent LLM generations**: `start-ollama-salieri.ps1` sets `OLLAMA_NUM_PARALLEL=1` and `OLLAMA_MAX_LOADED_MODELS=1`; ALIE Edge enforces `max_concurrent: 1` (`max_queue: 8`).

## 2. Startup Sequence

Run from `C:\Users\cshar\Downloads\ALIE_035` in PowerShell.

### Step 1: Start Ollama (`16k-q8` default profile)

```powershell
.\qwen35-salieri-bench\start-ollama-salieri.ps1 -Profile 16k-q8
```

- Binds `127.0.0.1:11434` (`qwen3.5-4b-salieri:q4_k_m`, `ctx=16384`, `kv=q8_0`, `fit_target=256`, `~830 MiB` free VRAM).
- Alternative low-VRAM safe profile: `-Profile 8k-q8` (`~1,006 MiB` free VRAM).

### Step 2: Start ALIE Edge (`127.0.0.1:8000`)

Offline mode (no outbound Web-RAG):

```powershell
.\scripts\edge\Start-ALIE-Edge.ps1 -Profile offline
```

Online mode (enables backend Web-RAG):

```powershell
.\scripts\edge\Start-ALIE-Edge.ps1 -Profile online
```

Key flags:
- `-Port 8000` (default)
- `-Upstream http://127.0.0.1:11434/v1` (default)
- `-Config config\alie_edge.example.yaml` (optional YAML overrides)
- `-StateDir C:\ALIE-042-evidence` (writes `edge.pid`, `edge.meta.json`, `edge.stdout.log`, `edge.stderr.log`)
- `-Foreground` (run interactively instead of hidden background process)

Direct CLI equivalent (using the ALIE venv):

```powershell
C:\ALIE-042-light\venv\Scripts\python.exe -m alie.edge --config config\alie_edge.example.yaml --offline
```

### Step 3: Start OpenCode Web (`127.0.0.1:4096`)

```powershell
opencode web --hostname 127.0.0.1 --port 4096
```

## 3. Health Check

```powershell
.\scripts\edge\Test-ALIE-EdgeHealth.ps1
```

Checks:
- `GET http://127.0.0.1:8000/health`
- `GET http://127.0.0.1:8000/ready` (checks upstream health, circuit breaker, and non-critical resource pressure)
- `GET http://127.0.0.1:8000/v1/models`
- `GET http://127.0.0.1:11434/api/tags` (passive HTTP probe; never invokes `ollama` CLI)
- `nvidia-smi` (VRAM used/free/total, temperature, utilization)
- Free RAM and Windows commit headroom

## 4. Profile Switching & Instant Rollback

Profiles live in `config\opencode_profiles\` and match OpenCode V1 schema (`enabled_providers`, `agent.title.disable`, `agent.summary.disable`, `tools`, `mcp` object map, `provider.ollama`, `limit: {context: 16384, output: 1024}`).

| Profile | File | Endpoint | Web MCP | Use Case |
| --- | --- | --- | --- | --- |
| `A` | `opencode.profile-a-direct-online.json` | `http://127.0.0.1:11434/v1` | `search` (`compact_search_mcp.py`) | Direct Ollama baseline / **instant rollback** |
| `B` | `opencode.profile-b-direct-offline.json` | `http://127.0.0.1:11434/v1` | named search disabled; inspect inherited MCP config | Direct Ollama offline |
| `C` | `opencode.profile-c-edge-online.json` | `http://127.0.0.1:8000/v1` | named search disabled; inspect inherited MCP config | ALIE Edge online (backend Web-RAG handles search) |
| `D` | `opencode.profile-d-edge-offline.json` | `http://127.0.0.1:8000/v1` | named search disabled; inspect inherited MCP config | ALIE Edge offline |

Preview a switch without modifying `opencode.json`:

```powershell
.\scripts\edge\Switch-OpenCodeProfile.ps1 -Profile C -DryRun
```

Switch to ALIE Edge Online (backs up existing `opencode.json` to `opencode.json.bak` first):

```powershell
.\scripts\edge\Switch-OpenCodeProfile.ps1 -Profile C -Workspace C:\Users\cshar\Documents\Test_ALIE
```

Instant rollback to direct Ollama (Profile A):

```powershell
.\scripts\edge\Switch-OpenCodeProfile.ps1 -Profile A -Workspace C:\Users\cshar\Documents\Test_ALIE
```

Restart OpenCode Web after switching profiles so the updated `opencode.json` is loaded.

## 5. Clean Stop

```powershell
.\scripts\edge\Stop-ALIE-Edge.ps1
```

Stops **only** the PID recorded in `C:\ALIE-042-evidence\edge.pid` after verifying the process name/command line matches `alie.edge` and is never `ollama` or `opencode`. Removes stale PID/meta files on exit.

## 6. Security Posture & Environment Variables

- **Loopback-only binding**: `host` defaults to `127.0.0.1`. Non-loopback binds are rejected by `EdgeConfig` unless `allow_non_loopback: true` is explicitly set.
- **No paid APIs / no cloud routing**: all LLM inference runs locally on Ollama (`OLLAMA_NO_CLOUD=1`). Outbound Web-RAG is opt-in (`enable_web_rag: true`, disabled when `offline_mode: true`).
- **Environment variables** (keep secrets out of YAML files):
  - `ALIE_EDGE_API_KEY`: optional Bearer token required by ALIE Edge endpoints (verified via constant-time `hmac.compare_digest`).
  - `ALIE_EDGE_UPSTREAM_API_KEY`: optional Bearer token forwarded to the upstream OpenAI-compatible server.
- **Optional persistent project memory (`memory_db_path`)**:
  - Disabled by default (`enable_memory: false`, `memory_db_path: null`).
  - When enabling SQLite FTS5 memory, pass `--enable-memory --memory-db <path>` or set `enable_memory: true` and `memory_db_path: "<path>"` in your YAML config (e.g., under `C:\ALIE-042-evidence\edge_memory.sqlite`).
  - Memory is strictly project-scoped via `x-alie-project-id` (empty/missing project ID never retrieves across projects).
- **Resource reserves**: ALIE Edge uses resident-model-aware thresholds (`soft_vram_free_mib: 512`, `critical_vram_free_mib: 256`, `soft_ram_free_mib: 3072`, `critical_ram_free_mib: 2048`) without modifying `alie/governor.py` or `C:\ALIE-035-light` / `C:\ALIE-042-light`.

## Hardened Edge profiles (review branch)

- Use D (Edge offline) first with the verified 16k-q8 Ollama profile; use B (direct offline) for rollback. C enables opt-in external retrieval.
- The supplied templates disable the named `search` MCP, but OpenCode can merge global/project settings; inspect all effective providers, MCPs, plugins and permission rules. This is not an OS/network sandbox. Never run both inference engines concurrently.
- The local Python API accepts an optional `ALIE_EDGE_API_KEY`. If set, configure the matching local credential in OpenCode's provider options; do not commit or log it.
- Memory operations need an explicit `x-alie-project-id` header or an intentionally pinned default project ID in private gateway config. Web cache reuse also needs a reliable session ID. Ordinary OpenCode requests without those headers will not receive persistent memory or cross-session cached evidence.
- The context guard uses an estimate, not the native Qwen tokenizer. Match `context_window` and OpenCode's context declaration to Ollama's actual profile, and compact before the limit. Avoid full-file/large terminal output.
- Use Ctrl+C in the foreground launch console; the Stop script is intended for a tracked background Edge process. Validate the actual PowerShell workflow on Windows before promoting this branch.

### Optional runtime-efficiency profile

See [GTX 1650 runtime validation](RUNTIME_EFFICIENCY.md) for strict tool
offers, Ollama context verification, and header scope checks. The project
header must match `default_project_id`; native OpenCode session header
trust is enabled only for a locked workspace. Verify actual
`x-opencode-session-id` on the local request and use the corresponding
`x-alie-session-id` for session-scoped activity checks. Do not share complete
prompt or authorization-header captures.
