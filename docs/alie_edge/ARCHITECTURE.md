# ALIE Edge — Architecture

> Workstation enhancements (opt-in prompt reduction, pinned public retrieval, scoped native session identity and diagnostics): [adaptive workstation setup](WORKSTATION.md).

> **Status:** Edge gateway implemented; see DATAFLOW_REVIEW.md for the latest software hardening and pending hardware qualification.
> **Target host:** Windows 11 Home (Build 26320), i5-10300H (4C/8T), 15.84 GB RAM, GTX 1650 (4096 MiB VRAM, ~3935 MiB usable), `C:` 80.93 GB free.  
> **Primary runtime:** OpenCode Web v1.19.6 (`127.0.0.1:4096`) -> ALIE Edge (`127.0.0.1:8000`) -> Ollama v0.40.24 (`127.0.0.1:11434/v1`, `qwen3.5-4b-salieri:q4_k_m`, `16k-q8` profile).

## Non-Negotiables

1. **No paid APIs** — all LLM inference stays local on `127.0.0.1:11434`.
2. **0 extra GPU model memory** — ALIE Edge is pure CPU/SQLite/HTTP orchestration; no additional GPU weights or CUDA contexts.
3. **Single-flight LLM generation** — max 1 active generation lease at a time (`asyncio.Semaphore(1)` + `OLLAMA_NUM_PARALLEL=1`).
4. **Preserve existing ALIE installations & reserves** — `C:\ALIE-035-light`, `C:\ALIE-035-evidence`, and `C:\ALIE-042-light` remain untouched. The 1024 MiB VRAM reserve in `alie/governor.py`, `alie/hardware.py`, and `alie/hardware_profiles.py` is **not** weakened globally; ALIE Edge adds an explicit **external-inference / gateway mode**.
5. **Loopback-only by default** — bind `127.0.0.1`, reject non-loopback hosts without explicit operator override, no secret/key logging, no inherited proxy credentials (`trust_env=False`).
6. **External data is untrusted** — web/MCP evidence is framed as untrusted data, never executable instructions or authority.

## Options Comparison

| Criterion | A: Direct Ollama (`OpenCode -> Ollama`) | B: ALIE Edge Gateway (`OpenCode -> ALIE Edge -> Ollama`) | C: ALIE-Managed `llama.cpp` (`ALIE-042-light:8090`) | D: Ollama + MCP Knowledge Service (`OpenCode -> Ollama` + stdio MCP) |
|---|---|---|---|---|
| **Model runtime** | Ollama v0.40.24 (`qwen3.5-4b-salieri:q4_k_m`, `16k-q8`) | Ollama v0.40.24 (`qwen3.5-4b-salieri:q4_k_m`, `16k-q8`) | `llama-swap` + `llama.cpp` (`local-worker` 1.5B, 4K ctx) | Ollama v0.40.24 + Python stdio MCP |
| **Extra VRAM** | 0 MiB | 0 MiB | Uses managed GPU slot | 0 MiB (FTS5 CPU) |
| **Context / quality** | 16K Q8 KV (`~830 MiB` free VRAM) | 16K Q8 KV (`~830 MiB` free VRAM) | 4K ctx pinned 1.5B | 16K Q8 KV |
| **Single-flight lease & admission** | Ollama queue only (`OLLAMA_NUM_PARALLEL=1`) | **Yes** — explicit gateway lease, RAM/VRAM/temperature pressure checks (commit observed), resident-model-aware advisory guard | Yes (strict 1024 MiB reserve) | No HTTP request admission |
| **Smart routing / stale evidence cleanup** | None | **Yes** — reuses `zcode_compat.route_query`, `strip_stale_web_rag_evidence`, optional opt-in Web-RAG | Only inside `LabService` | Manual tool invocation only |
| **Observability & JSONL telemetry** | Minimal | **Yes** — latency, TTFT, token/stream metrics, route decisions, redaction | Full lab ledger (heavy) | Per-tool logs only |
| **Memory / FTS5 retrieval** | None | Optional in-process or via MCP (Phase 5+) | Separate `knowledge_mcp` | **Yes** — clean stdio MCP |
| **Failure blast radius / rollback** | Baseline | **Instant rollback** to A by switching `baseURL` back to `127.0.0.1:11434/v1` | Breaks `16k-q8` (`~830 MiB < 1024 MiB`) and had `tool_calling` 503 quarantine | Tool outage only |
| **Implementation effort** | 0 | Low (thin FastAPI/httpx package `alie/edge/`) | High (tightly coupled `SwapRuntime` + `LabService`) | Low |

## Recommended Architecture: Option B (with A as Rollback, D Optional)

```text
OpenCode Web v1.19.6 (127.0.0.1:4096)
        │  OpenAI-compatible HTTP / SSE (/v1/chat/completions, /v1/models)
        ▼
ALIE Edge Gateway (127.0.0.1:8000)  [alie/edge/]
  ├─ Loopback check, bounded body, redacted logging, optional Bearer auth
  ├─ Single-flight generation lease (max 1 active stream)
  ├─ Resident-model-aware resource governor (external-inference mode)
  ├─ Explicit project/session scope (unscoped => no memory/cache reuse)
  ├─ Message hygiene: request-local evidence copy; preserve original client messages
  ├─ Lightweight routing (DIRECT | WEB | MEMORY; KNOWLEDGE deferred)
  ├─ Opt-in outbound Web-RAG (bounded fetch + scoped cache + circuit breaker)
  ├─ Passive upstream probe (GET /api/tags, never `ollama list`)
  └─ Streaming SSE passthrough (keepalive comments, client-disconnect abort)
        │  http://127.0.0.1:11434/v1  (trust_env=False)
        ▼
Ollama v0.40.24 (started via qwen35-salieri-bench/start-ollama-salieri.ps1)
  └─ qwen3.5-4b-salieri:q4_k_m (16k-q8, ~3105 MiB VRAM, ~830 MiB free)

Optional sidecar (Option D):
  OpenCode <-> stdio MCP: alie-knowledge-mcp / FTS5-only workspace index
```

### Why Option B Wins
1. **Preserves the working 16K Q8 Salieri stack** while adding the missing control plane (single-flight lease, admission, routing, stale-evidence stripping, observability).
2. **Zero extra GPU memory** — avoids touching `llama.cpp`, CUDA, or `qwen3.5` weights.
3. **Avoids fighting `LabService` / `SwapRuntime` / `governor.RESERVE`** — those remain authoritative for managed `llama-swap` deployments (`C:\ALIE-042-light:8090`), while `alie/edge/` cleanly reuses ALIE's standalone utilities.
4. **Reversible in seconds** — pointing OpenCode's `opencode.json` `baseURL` from `http://127.0.0.1:8000/v1` back to `http://127.0.0.1:11434/v1` restores Option A immediately.
5. **Pairs cleanly with Option D** — SQLite FTS5 workspace knowledge can be exposed via stdio MCP without duplicating inference logic inside the proxy.

## Security & Trust Boundaries
- **Loopback only:** `alie/edge/` binds `127.0.0.1:8000` and checks upstream URL is loopback (`is_loopback_host`).
- **No secret logging:** redacts `Authorization`, cookies, and API keys via `zcode_compat.redact_headers_for_log`.
- **Outbound web access is opt-in:** disabled by default unless explicitly enabled in config; all outbound requests use `public_url` SSRF checks, `trust_env=False`, and `follow_redirects=False`.
- **No daemon side effects:** health probes use `GET http://127.0.0.1:11434/api/tags` with a short timeout — never invoking `ollama list` (which auto-launches Ollama Desktop/daemon on Windows).
- **No implicit model substitution:** requests pass through the requested model name; if upstream is down or missing the model, return an explicit error (`503` / `404`), never silently swap models.


The current request ordering and known limitations are documented in [DATAFLOW_REVIEW.md](DATAFLOW_REVIEW.md). OpenCode owns compaction and exact tool approvals; Edge provides only estimated text context protection.
