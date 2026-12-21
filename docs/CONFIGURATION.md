# ALIE Configuration Reference

Configuration files and environment-variable matrix for **ALIE Edge** (active) and **Ollama** / legacy core settings.

---

## 1. Configuration Files

| Path | Purpose |
|---|---|
| `config/alie_edge.example.yaml` | Complete annotated ALIE Edge gateway configuration (Profile B baseline) |
| `config/opencode_profiles/` | Static OpenCode v1 profile templates (A/B/C/D + `opencode.laptop-remote.json`); see [README](../config/opencode_profiles/README.md) |
| `config/python-constraints.txt` | Exact tested Python dependency versions (use with `pip install -c config/python-constraints.txt ...`) |
| `config/knowledge-agent-tools.json` | Legacy managed-core knowledge tool schema |
| `config/*.example.json` | Legacy managed-core model, runtime, and artifact manifest examples |

---

## 2. Environment Variable Matrix

### ALIE Edge (`ALIE_EDGE_*`)
| Variable | Purpose | Default / Note |
|---|---|---|
| `ALIE_EDGE_API_KEY` | Sets `gateway_api_key` (Bearer auth) | Optional on loopback; **required** when `allow_non_loopback: true` or in rehearsal/remote mode |
| `ALIE_EDGE_UPSTREAM_API_KEY` | Sets `upstream_api_key` (Bearer auth to upstream) | Unset (loopback Ollama needs no key) |
| `ALIE_TEST_VEC_EXTENSION` | Optional path to a trusted native vector extension for legacy tests | Unset (capability skipped unless supplied) |

### OpenCode Client Isolation
| Variable | Purpose |
|---|---|
| `OPENCODE_CONFIG_DIR` | Isolates OpenCode config directory so global/project MCPs do not leak into generated profiles |
| `OPENCODE_CONFIG_CONTENT` | Passes generated OpenCode JSON strictly to the child `opencode web` process |

### Tuned Ollama Variables (GTX 1650 `16k-q8` Reference)
Applied by `qwen35-salieri-bench/start-ollama-salieri.ps1` (see [CONFIG_REFERENCE.md](../qwen35-salieri-bench/CONFIG_REFERENCE.md)):

| Variable | Recommended (`16k-q8`) | Why |
|---|---|---|
| `OLLAMA_HOST` | `127.0.0.1:11434` | Loopback-only binding |
| `OLLAMA_NUM_PARALLEL` | `1` | Single-request mode avoids multiplying KV VRAM |
| `OLLAMA_MAX_LOADED_MODELS` | `1` | Prevents second model from evicting or spilling |
| `OLLAMA_MAX_QUEUE` | `8` | Fails fast instead of piling up memory |
| `OLLAMA_FLASH_ATTENTION` | `1` | Required for quantized KV caches |
| `OLLAMA_KV_CACHE_TYPE` | `q8_0` | Fits 16K KV cache in ~272 MiB |
| `OLLAMA_CONTEXT_LENGTH` | `16384` | Verified 100% GPU (`34/34` layers) on GTX 1650 |
| `OLLAMA_KEEP_ALIVE` | `15m` | Keeps model resident during active coding |
| `OLLAMA_NO_CLOUD` | `1` | Disables Ollama cloud inference |
| `LLAMA_ARG_FIT` | `on` | Protects VRAM against CUDA OOM |
| `LLAMA_ARG_FIT_TARGET` | `256` | Unlocks 100% GPU vs default `1024` (which spilled ~9 layers to CPU) |

---

## 3. Key `edge.yaml` Settings (`config/alie_edge.example.yaml`)

| Group | Key Settings & Defaults |
|---|---|
| Binding & Auth | `host: "127.0.0.1"`, `port: 8000`, `allow_non_loopback: false`, `protect_diagnostics: false` |
| Upstream | `upstream_base_url: "http://127.0.0.1:11434/v1"`, `upstream_kind: ollama`, `runtime_model: null`, `reasoning_profile: legacy` |
| Scoping | `default_project_id: null`, `default_session_id: null`, `lock_project_scope: false`, `trust_opencode_session_header: false` |
| Research (opt-in) | `offline_mode: false`, `enable_web_rag: false`, `web_research_mode: auto`, `research_deadline_s: 4.0`, `research_early_exit: false`, `parallel_search: false`, `searxng_url: null` |
| Memory | `enable_memory: false`, `enable_knowledge: false`, `memory_max_tokens: 400` |
| Admission | `max_concurrent: 1`, `max_queue: 2`, `queue_timeout_s: 30.0`, `request_timeout_s: 300.0`, `sse_keepalive_s: 4.0`, `max_body_bytes: 2097152` |
| Governor Thresholds | `soft_vram_free_mib: 512`, `critical_vram_free_mib: 256`, `soft_ram_free_mib: 3072`, `critical_ram_free_mib: 2048`, `soft_temp_c: 82.0`, `critical_temp_c: 90.0` |
| Token Optimization | `compact_tool_descriptions: false`, `strict_core_tools: false`, `auto_heal_context: false`, `context_window: 16384`, `default_output_tokens: 1024`, `context_safety_tokens: 512` |
| Metrics | `metrics_log_path: null`, `metrics_max_bytes: 5242880`, `metrics_backup_count: 3` |

---

## 4. Legacy Core Knowledge CLI Options
`--live-repository-root` and `--live-repository-alias` must be supplied together and match the approved Git root used for sync. `adaptive_search` accepts `query`, `k` (1–12), `budget` (1024–24000 bytes), and `semantic` (bool). `web_research` accepts `query`, `external`, `pages` (1–2), and `max_age` (0–86400). See [KNOWLEDGE.md](./KNOWLEDGE.md) and [RESEARCH.md](./RESEARCH.md).
