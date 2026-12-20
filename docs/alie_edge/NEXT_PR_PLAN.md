# ALIE Edge — Next PR Plan & Handoff

Date: 2026-12-20
Base branch: `main` (`75ef500`, includes PR #1, PR #2, PR #3)
Current branch: `fix/upstream-context-safeguard` (`becefd5`)

---

## 1. Included on `fix/upstream-context-safeguard`

| Commit | Summary | Verification |
| --- | --- | --- |
| `2b4c268` | Two-layer Ollama `context_length` drift safeguard (`GET /api/ps` cached 10s in `alie/edge/proxy.py`; `/ready` surfaces `context_mismatch`; proactive & reactive `400 → 503 upstream_context_mismatch` rewrite in `alie/edge/app.py` to prevent OpenCode Web infinite auto-compaction loops) | `tests/test_edge_dataflow.py`: 15/15 passed |
| `1b463c5` | One-shot `ensure_context_length()` auto-heal via `POST /api/generate` (`prompt: ""`, `keep_alive: "30m"`, `options.num_ctx`) before falling back to `503` | `tests/test_edge_dataflow.py`: 15/15 passed |
| `becefd5` | Emit `[ALIE Web Research • X ms • N sources]` and inspected URLs as the first SSE `delta.reasoning_content` chunk so OpenCode Web displays live research inside its native **Thinking** block (no OpenCode fork, zero extra tokens, silent on `DIRECT` turns) | `tests/test_edge_research.py`: 18/18 passed |

### Live environment fix already applied locally
- Baked `PARAMETER num_ctx 16384` directly into Ollama model `qwen3.5-4b-salieri:q4_k_m` via `POST /api/create` (same GGUF blob, zero extra disk space).
- Verified `POST /v1/chat/completions` without `num_ctx` stays at `context_length: 16384` (`100% GPU`, `3,099 MiB` used / `837 MiB` free VRAM).
- Verified live `"who is cm of tamil nadu"` through ALIE Edge returned `200 OK` in `11s` (`683` prompt / `177` completion tokens) and kept `context_length: 16384`.

---

## 2. Prioritized Updates for Next PR

### P0 — Cut cold prefill latency (biggest UX win)
- **Observed:** On a fresh OpenCode Web chat, `qwen3.5-4b-salieri:q4_k_m` took **`1m 18s`**:
  - Web research (`parallel` + `wikipedia`, 5 sources): **`1.39s`**
  - Generation (`184` tokens): **`~4.8s`**
  - Cold prefill of **`9,759` native prompt tokens** on GTX 1650: **`71.9s`** (92% of total latency)
- **Root cause:** `last_context` showed **`tool_count: 11`** (`3,715` est. tokens) and **`system_tokens_est: 4,641`** even though `opencode.alie.json` disabled 10 tools (`read`, `edit`, `write`, `bash`, `glob`, `grep` = 6 tools; 5 extra tools still reached the model).
- **Required work:**
  1. Audit the exact 11 tool names and `4,641` system tokens OpenCode v1.19.6 sends on a fresh chat.
  2. Suppress/exclude any unused built-in or globally merged tools and trim duplicated prompt instructions (without breaking permissions/approvals).
  3. Extend `compact_tools()` in `alie/edge/workstation.py` if any remaining OpenCode v1.19.6 tools have recognized safe shapes.
  4. Target: cut fresh-chat prompt from `9,759` → `~4,500–6,000` native tokens (cuts cold TTFT roughly in half on GTX 1650).

### P1 — Modelfile `num_ctx` guard in setup/startup scripts
- **Observed:** Ollama Desktop (`ollama app.exe`) ignores `options.num_ctx` on `/v1/chat/completions` and resets models to `8192` unless `PARAMETER num_ctx 16384` is baked into the model's Modelfile.
- **Required work:**
  1. Add a check (and opt-in `--fix-ollama-ctx` flag) in `alie/edge/setup.py` and `scripts/edge/Start-ALIE-Edge.ps1` that checks `POST /api/show` for `num_ctx >= context_window` and prints/applies the exact `POST /api/create` command if missing.
  2. Remove the now-redundant `auto_heal` `POST /api/generate` retry or gate it behind an explicit config flag (`auto_heal_context: bool = False`), since `/v1/chat/completions` on Ollama Desktop overrides `num_ctx` back to the Modelfile/env default anyway.
  3. Add a unit test verifying `setup.py` flags missing `num_ctx`.

### P2 — Fix `tests/test_edge_proxy.py` coupling to live host GPU/RAM
- **Observed:** Running `pytest tests/test_edge_proxy.py` immediately after heavy GPU load failed 5 mocked unit tests with `503 critical_temp` because `create_edge_app(cfg, provider=prov)` instantiates the real `ResourceGovernor` reading live `nvidia-smi` (`91.9°C`).
- **Required work:**
  1. Inject a deterministic mock `ResourceGovernor(probe_fn=...)` in `tests/test_edge_proxy.py` so unit tests never depend on host GPU temperature or RAM.
  2. Keep hardware-coupled checks strictly in live benchmark/smoke scripts.

### P3 — Optional `emit_research_in_reasoning` config toggle + `reasoning_effort` tuning
- **Observed:**
  - `becefd5` always emits `[ALIE Web Research ...]` in `delta.reasoning_content` for streaming `WEB` hits.
  - Pure factual `WEB` questions finish in **`~2.1s`** with `reasoning_effort: "none"` vs exhausting `max_tokens` inside `<think>` when thinking is unconstrained.
- **Required work:**
  1. Add `emit_research_in_reasoning: bool = True` to `EdgeConfig` and `config/alie_edge.example.yaml`.
  2. Consider exposing a separate fast-mode option (or per-route default `web_reasoning_effort: "none"` opt-in) for pure `WEB` factual lookups while keeping full reasoning on coding turns.
  3. Do not silently strip reasoning on coding tasks without benchmark evidence.

### P4 — Fix/improve `news` RSS and large HTML `page_fetch` handling
- **Observed in live research benchmark:**
  - `parallel` anonymous MCP: `ok` (`10` results, `~1.5s`)
  - `wikipedia`: `ok` (`6` results, `~1.15s`)
  - `news` (Google News RSS): `error` (`ContractError: public source unavailable (no redirects)`)
  - `page_fetch` on Wikipedia HTML: `error` (`ContractError: response too large or invalid` — exceeds `MAX_WIRE = 512 KiB`)
- **Required work:**
  1. Check whether `news` returns `302` or `403` and handle cleanly (or drop/deprioritize Google News RSS on failure with faster backoff).
  2. For Wikipedia URLs in `page_fetch`, optionally use the MediaWiki `action=query&prop=extracts&explaintext=1` JSON endpoint (tiny, clean text, well under `512 KiB`) instead of downloading full HTML.
  3. Keep `MAX_WIRE` and no-redirect SSRF guards strictly intact.

### P5 — Clean up OpenCode Web MCP config warning & observability
- **Observed in `opencode.log`:**
  - `Ignoring MCP config entry without type key=search` (harmless, from `mcp.search: {"enabled": false}`).
- **Observed in `/status`:**
  - `pressure_bypass` is a boolean header/counter; exposing the exact trigger reason (`ram`, `vram`, `temp`) makes laptop tuning much easier.
- **Required work:**
  1. Confirm the clean OpenCode v1.19.6 syntax for disabling a globally configured MCP server without logging an error.
  2. Expose `pressure_reason` (`"ram" | "vram" | "temp" | "normal"`) in `/status` and `/dashboard`.
  3. Wire `--enable-memory` / `--memory-db` flags directly into `scripts/edge/Start-ALIE-Edge.ps1`.
  4. Document `x-alie-project-id` / `x-opencode-session-id` verification steps in `docs/alie_edge/DEPLOYMENT.md`.

---

## 3. Acceptance Gates Before Merging Next PR
1. `python -m pytest tests/test_edge_*.py -q` passes even when host GPU is hot or RAM is low.
2. `python -m alie.test_runner -j 1` passes on Windows (`0` failed) and GitHub CI passes on both `ubuntu-24.04` and `windows-2025`.
3. Fresh-chat OpenCode Web native `prompt_tokens` measured below `9,759` with **6** essential coding tools and all approvals intact.
4. `GET http://127.0.0.1:8000/ready` reports `ready: true` and `loaded_models` matching `context_window`.
5. Live `WEB` question shows `[ALIE Web Research ...]` inside OpenCode Web's **Thinking** block, returns grounded citations, and emits zero trace on `DIRECT` coding turns.
6. Direct Ollama rollback (`opencode.json.bak` / unsetting `OPENCODE_CONFIG_CONTENT`) remains intact.
