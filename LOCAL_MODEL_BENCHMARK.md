# Local Model Setup & Benchmark Report: `Qwen3.5-4B-Salieri` (`Q4_K_M`)

**Date**: 2026-12-19  
**Host**: Windows 11 Home Insider Preview Single Language (Build 26320)  
**Recommended Profile**: **`16K` context, `Q8_0` KV cache, Flash Attention ON, `LLAMA_ARG_FIT_TARGET=256`** (100.0% GPU, `34/34` layers)  
**Optional Max-Context Profile**: **`32K` context, `Q4_0` KV cache, Flash Attention ON, `LLAMA_ARG_FIT_TARGET=128`** (100.0% GPU, `34/34` layers)

---

## 1. Hardware, Software & Exact Model

| Component | Verified Value |
|---|---|
| GPU | **NVIDIA GeForce GTX 1650** (Turing, Compute Capability `7.5`) |
| VRAM | `4,096 MiB` total (`161 MiB` hardware-reserved; **`3,935 MiB`** usable per `nvidia-smi`; CUDA backend reports `3,296 MiB` free before model alloc) |
| Driver / CUDA UMD | Driver `621.47` / CUDA UMD `13.5` |
| CPU | Intel Core i5-10300H @ 2.50 GHz (4 cores / 8 threads) |
| System RAM | `15.84 GB` total (~`16,220 MiB`) |
| Disk (`C:`) | `83.5 GB` free before download |
| Python | `3.12.10` |
| Ollama | Upgraded cleanly **`v0.40.22` → `v0.40.24`** via Authenticode-verified installer (`Ollama Inc.`), all 7 existing models preserved |
| Source Repo | `Jitheswar/Qwen3.5-4B-Salieri` (commit `b845b2c79980c0a3cda40bccbf120b77e51cc950`) |
| Downloaded Artifact | **`gguf/Qwen3.5-4B-Salieri-Q4_K_M.gguf`** only (`2,783,446,720` bytes / `2.592 GiB`) |
| SHA256 (verified) | `3bd1db1ad428f117d4ef77ce11d6e749839430e22356a5f7ec6da442ad3f8a8b` (`HASH_OK`) |
| Ollama Tag | **`qwen3.5-4b-salieri:q4_k_m`** (ID `8e7017a214a1`, `2.8 GB`) |
| Architecture | `qwen35` (4.3B, hybrid linear/full attention: only **8 of 32** layers hold KV cache; native max ctx `262,144`) |
| Capabilities | `tools`, `thinking`, `completion` (**no vision**) |
| Sampling Defaults | `temperature = 0.6`, `top_p = 0.95`, `top_k = 20`, `repeat_penalty = 1.0` |
| Template Source | `gguf_chat_template` (embedded inside the GGUF; no custom template override needed) |

### Vision Projector Avoided
Querying `https://hf.co/v2/Jitheswar/Qwen3.5-4B-Salieri/manifests/Q4_K_M` showed that `ollama pull hf.co/Jitheswar/Qwen3.5-4B-Salieri:Q4_K_M` would have bundled an unnecessary **`672,423,040`-byte (`641 MiB`) `mmproj-Qwen3.5-4B-Salieri-F16.gguf`** vision projector layer. Instead, only `Qwen3.5-4B-Salieri-Q4_K_M.gguf` was downloaded and imported via [Modelfile](file:///c:/Users/cshar/Downloads/ALIE_035/qwen35-salieri-bench/Modelfile).

---

## 2. Key Optimization Discovery: `LLAMA_ARG_FIT_TARGET`

By default, Ollama's `llama.cpp` runner enforces **`LLAMA_ARG_FIT_TARGET=1024 MiB`**, reserving a full 1 GiB free margin on CUDA. On a 4 GB GTX 1650 (where CUDA reports `3,296 MiB` free), that forced **~9 layers onto CPU** even though the entire 4B Q4_K_M model + 8K `q8_0` KV cache fits in `2,861 MiB`:

- Default (`fit=1024`): **`65.27%` GPU** (`2,231.2 / 3,418.4 MiB`), short TG **`15.37 t/s`** (no-think) / **`10.49 t/s`** (think).
- Tuned (`fit=256`): **`100.0%` GPU** (`34/34` layers, `2,856.3 / 2,856.3 MiB`), short TG **`39.81 t/s`** (**2.59× faster!**) / **`37.36 t/s`** (**3.56× faster!**).

Verified server flags in `llama.cpp` logs (`OLLAMA_DEBUG=1`):
- `llama_context: flash_attn = enabled`
- `--cache-type-k <q8_0|q4_0|f16> --cache-type-v <q8_0|q4_0|f16>`
- `-np 1` (`OLLAMA_NUM_PARALLEL=1`)
- `--host 127.0.0.1` (localhost-only)

---

## 3. Context Length & KV-Cache Benchmark Matrix

All runs performed on idle GTX 1650 (`0 MiB` used / `3,935 MiB` free baseline), `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_MAX_LOADED_MODELS=1`, `temperature=0.6`, `top_p=0.95`, `top_k=20`.  
Long-context verification uses a realistic synthetic Python codebase (~`151` tok/module) with 3 unique markers placed at 10%, 50%, 90% plus an arithmetic sum (`score = X/4`).

| Config (`ctx / KV / fit`) | Layers on GPU | GPU Offload | KV Cache Size | `ollama ps` Size / VRAM | Peak VRAM (`nvidia-smi`) | Peak RAM Used (Avail) | Short PP / TG t/s (no-think) | Short TG t/s (think) | Short TTFT | Long Prompt Tok | Long PP t/s | Long TG t/s | Long TTFT | Recall |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 8K `Q8_0` (`fit=default`) | ~25/34 | 65.27% | 136 MiB* | 3,418 / 2,231 MiB | 2,293 MiB | — | 57.86 / 15.37 | 10.49 | 0.863 s | *(8,355t HTTP 400)*† | — | — | — | — |
| 8K `F16` (`fit=256`) | **34/34** | **100.0%** | 256 MiB | 2,956 / 2,956 MiB | 3,027 MiB | 9.32 GB (6.52 GB) | 127.82 / 39.80 | 37.31 | 0.398 s | 6,014 | 115.84 | 33.29 | 51.99 s | **4/4** |
| 8K `Q8_0` (`fit=256`) | **34/34** | **100.0%** | 136 MiB | 2,856 / 2,856 MiB | 2,929 MiB | 9.13 GB (6.71 GB) | 123.48 / **39.81** | **37.36** | 0.425 s | 6,014 | 115.77 | **34.72** | 52.00 s | **4/4** |
| **16K `Q8_0` (`fit=256`)** | **34/34** | **100.0%** | **272 MiB** | **3,032 / 3,032 MiB** | **3,105 MiB** | **9.09 GB (6.75 GB)** | **123.11 / 38.01** | **36.28** | **0.408 s** | **11,864** | **106.49** | **31.77** | **111.48 s** | **4/4** |
| 16K `Q4_0` (`fit=256`) | **34/34** | **100.0%** | 144 MiB | 2,904 / 2,904 MiB | 2,977 MiB | 9.03 GB (6.81 GB) | 116.35 / 37.88 | 37.37 | 0.446 s | 11,864 | 110.25 | 31.20 | 107.66 s | **4/4** |
| 32K `Q8_0` (`fit=256`) | 28/34 | 73.88% | 544 MiB | 4,022 / 2,971 MiB | 3,047 MiB | 9.39 GB (6.45 GB) | 100.37 / 23.95 | 22.13 | 0.510 s | 23,564 | 91.61 | 17.05 | 257.31 s | **4/4** |
| 32K `Q4_0` (`fit=256`) | 32/34 | 80.75% | 288 MiB | 3,735 / 3,016 MiB | 3,091 MiB | 9.26 GB (6.57 GB) | 107.56 / 30.65 | 29.46 | 0.472 s | 23,564 | 94.26 | 23.18 | 250.08 s | **4/4** |
| **32K `Q4_0` (`fit=128`)** | **34/34** | **100.0%** | **288 MiB** | **3,128 / 3,128 MiB** | **3,201 MiB** | **9.40 GB (6.45 GB)** | **101.57 / 38.10** | **35.96** | **0.509 s** | **23,564** | **92.05** | **26.82** | **256.06 s** | **4/4** |

\* In default partial-offload mode, 102 MiB KV lived on CUDA0 and 34 MiB on CPU.  
† Initial uncalibrated haystack script generated 8,355 tokens (over 8,192 limit); fixed to ~155 tokens/module in subsequent runs.  
*Note*: `short(think)` prompt eval benefited from Ollama's warm prefix cache (`45` tokens at `456–855 t/s`), whereas `short` (`47` tokens) and `long` (`6K–23.5K` tokens) represent cold prefill timings.  
*Note*: `16K Q8_0` uses `272 MiB` KV — virtually the same VRAM as `8K F16` (`256 MiB`) for **double the context window**.  
*Raw data*: [results/](file:///c:/Users/cshar/Downloads/ALIE_035/qwen35-salieri-bench/results).

---

## 4. Automated Sandbox Coding, Reasoning, Structured Output & Tool Calling

Every generated code artifact was executed inside an isolated `tempfile.TemporaryDirectory()` against `unittest` with timeouts.

| Test | `16K Q8_0` (`fit=256`) | `16K Q8_0` Speed / Wall | `32K Q4_0` (`fit=128`) | `32K Q4_0` Speed / Wall | Notes |
|---|---:|---:|---:|---:|---|
| `codegen_lru_ttl` (`LRUTTLCache`, threads, TTL) | FAIL | 35.18 t/s / 64.0 s | FAIL | 31.13 t/s / 51.6 s | 16K hit `done=length` at 2,048 tok (and again at 4,096 tok!); 32K bug: `self._clock` instead of `self._clock()` |
| `codegen_intervals` (`merge_and_find_gaps` + `min_meeting_rooms`) | FAIL | 31.12 t/s / 52.2 s | **PASS** | 28.72 t/s / 71.3 s | 16K returned `3 != 2` on `min_meeting_rooms`; 32K passed all assertions |
| `debug_rate_limiter` (fix 3 bugs + concurrency) | **PASS** | 30.38 t/s / 31.9 s | **PASS** | 29.89 t/s / 41.5 s | Both fixed list-mutation, `>=` boundary, and thread lock |
| `multifile_reasoning` (3-file package JSON patch) | FAIL | 29.15 t/s / 43.3 s | FAIL | 27.65 t/s / 77.7 s | 16K emitted syntax typo (`unmatched '}'`); 32K hit `done=length` at 2,048 tok (16K also hit 4,096 tok on retest) |
| `structured_output` (JSON schema on traceback) | **PASS** | 25.44 t/s / 5.3 s | **PASS** | 25.91 t/s / 6.3 s | Exact schema compliance (`config_loader.py`, line 42, `KeyError`) |
| `tool_calling_agent` (multi-turn sandbox SWE loop) | **PASS** | 31.91 t/s / 50.8 s | **PASS** | 30.04 t/s / 57.2 s | **6/6 tool calls, 6 turns, 0 XML leaks, 0 loops**: `list_files` → parallel `read_file`×2 → `run_tests` → `write_file` → `run_tests` (pass!) → summary |
| **Total** | **3 / 6** | peak `3,105 MiB` | **4 / 6** | peak `3,201 MiB` | Single-sample runs at temp `0.6` (small variance expected) |

### Key Coding-Behavior Findings
- **Agentic SWE loop works cleanly**: No malformed `<tool_call>` XML leakage, native parallel `read_file` calls, zero action loops, verified test-before-and-after edit flow.
- **Overthinking loop risk on dense single-shot prompts**: When `num_predict` was raised from `2048` → `4096` for `codegen_lru_ttl` and `multifile_reasoning` (on `16K Q8_0`), both still hit `done=length` at `4,096` thinking tokens. For single-shot edits or strict JSON extraction, set an explicit `num_predict` cap or use `think: false` where appropriate.
- **Structured JSON quality**: Schema enforcement works reliably (`think: false`), though terse prompts caused the model to populate `fix_steps` with file/line references instead of imperative steps.

---

## 5. Recommended Configuration & Persistence

### Winner (Default): **`16K` context + `Q8_0` KV cache + Flash Attention ON + `LLAMA_ARG_FIT_TARGET=256`**
Why `16K Q8_0` is the recommended daily default over `32K Q4_0`:
1. **100.0% GPU residency (`34/34` layers)** with **`830 MiB` free VRAM headroom** on `nvidia-smi` (`3,105 / 3,935 MiB`), safer alongside browsers, VS Code, and Windows DWM.
2. **Higher-precision `q8_0` KV cache** (`272 MiB`) rather than 4-bit `q4_0` KV cache (no extra KV quantization error risk on code/identifiers).
3. **Practical interactive prefill latency**: 11.8K tokens prefills in `111.5 s` (`106.49 t/s`), vs **`256.1 s` (4 min 16 s)** for 23.5K tokens at 32K.
4. **When you truly need 32K**: Switch to the verified **`32k-q4`** profile (`OLLAMA_CONTEXT_LENGTH=32768`, `OLLAMA_KV_CACHE_TYPE=q4_0`, `LLAMA_ARG_FIT_TARGET=128`), which also runs **100.0% GPU (`34/34` layers)** with `734 MiB` free VRAM and `4/4` recall at 23.5K tokens.

### Persisted User-Scope Environment Variables
Applied cleanly at Windows `User` scope via [apply-persistent-env.ps1](file:///c:/Users/cshar/Downloads/ALIE_035/qwen35-salieri-bench/apply-persistent-env.ps1):

```text
OLLAMA_HOST=127.0.0.1:11434
OLLAMA_NUM_PARALLEL=1
OLLAMA_MAX_LOADED_MODELS=1
OLLAMA_MAX_QUEUE=8
OLLAMA_FLASH_ATTENTION=1
OLLAMA_KV_CACHE_TYPE=q8_0
OLLAMA_CONTEXT_LENGTH=16384
OLLAMA_KEEP_ALIVE=15m
OLLAMA_NO_CLOUD=1
LLAMA_ARG_FIT=on
LLAMA_ARG_FIT_TARGET=256
```

### Scripts Created (No Existing Project Files Modified)
- [start-ollama-salieri.ps1](file:///c:/Users/cshar/Downloads/ALIE_035/qwen35-salieri-bench/start-ollama-salieri.ps1) — Start Ollama localhost-only with `-Profile 16k-q8` (default), `32k-q4`, or `8k-q8`
- [run-salieri-tests.ps1](file:///c:/Users/cshar/Downloads/ALIE_035/qwen35-salieri-bench/run-salieri-tests.ps1) — Quick GPU-residency check, or `-Full` for the 6-test sandbox suite
- [apply-persistent-env.ps1](file:///c:/Users/cshar/Downloads/ALIE_035/qwen35-salieri-bench/apply-persistent-env.ps1) — Apply or `-Rollback` persistent User env vars
- [benchmark_ctx.py](file:///c:/Users/cshar/Downloads/ALIE_035/qwen35-salieri-bench/benchmark_ctx.py) / [bench_matrix.py](file:///c:/Users/cshar/Downloads/ALIE_035/qwen35-salieri-bench/bench_matrix.py) / [test_coding_suite.py](file:///c:/Users/cshar/Downloads/ALIE_035/qwen35-salieri-bench/test_coding_suite.py)

### Common Commands
```powershell
# Start default recommended 16K Q8_0 profile (100% GPU)
.\qwen35-salieri-bench\start-ollama-salieri.ps1

# Switch temporarily to 32K Q4_0 profile (100% GPU)
.\qwen35-salieri-bench\start-ollama-salieri.ps1 -Profile 32k-q4

# Verify live GPU residency & sampling
.\qwen35-salieri-bench\run-salieri-tests.ps1

# Run full automated coding/tool-calling sandbox suite
.\qwen35-salieri-bench\run-salieri-tests.ps1 -Full -NumCtx 16384

# Roll back persistent env vars if desired
.\qwen35-salieri-bench\apply-persistent-env.ps1 -Rollback
```

---

## 6. Remaining Limitations & Operational Audit Note

> [!WARNING]
> **Post-setup live audit (2026-12-19 23:11)**: Opening **Ollama Desktop (`ollama app.exe`)** directly overrode our tuned defaults with its `db.sqlite` GUI setting (`context_length=8192`) and launched without `OLLAMA_FLASH_ATTENTION`, `OLLAMA_KV_CACHE_TYPE`, or `LLAMA_ARG_FIT_TARGET` — silently falling back to **`24/34` layers (`63.36%` GPU, `f16` KV, `fit=1024`)**. Always start the server via [start-ollama-salieri.ps1](file:///c:/Users/cshar/Downloads/ALIE_035/qwen35-salieri-bench/start-ollama-salieri.ps1) (or update Context Length in Ollama Desktop Settings after sign-out/reboot) and confirm **`100% GPU`** via [run-salieri-tests.ps1](file:///c:/Users/cshar/Downloads/ALIE_035/qwen35-salieri-bench/run-salieri-tests.ps1). See [CONFIG_REFERENCE.md](file:///c:/Users/cshar/Downloads/ALIE_035/qwen35-salieri-bench/CONFIG_REFERENCE.md) for the complete setting-by-setting reference.

1. **Prefill latency on GTX 1650**: Turing memory bandwidth limits cold prompt processing to **`92–116 t/s`** (`~52 s` for 6K tokens, `~111 s` for 11.8K tokens, `~256 s` for 23.5K tokens). Prefix caching helps warm multi-turn conversations significantly.
2. **VRAM contention with other local workloads**: On a 4 GB GPU, running another CUDA server (e.g., `ALIE-042-light`) or heavy browser GPU workloads simultaneously will push `LLAMA_ARG_FIT` back to partial CPU offload (`10–15 t/s`).
3. **4B thinking loops**: Hard single-shot coding/JSON prompts with `think: true` can hit `4,096`-token thinking limits without emitting final code. Prefer iterative tool-calling workflows or `think: false` for direct structured extraction.
4. **Abliterated base model**: As noted in the upstream model card, `Qwen3.5-4B-Salieri` has reduced refusals — always keep tool execution sandboxed with explicit approvals.
5. **GPU thermals**: Idle GPU temperatures logged by `nvidia-smi` during runs ranged `79.4–85.7 °C` (typical of a warm laptop chassis under repeated load); sustained long prefills may trigger laptop thermal throttling over time.
6. **Optional cleanup**: The raw source GGUF (`qwen35-salieri-bench\models\Qwen3.5-4B-Salieri-Q4_K_M.gguf`, `2.59 GiB`) can be deleted safely if desired, since Ollama stores its own verified blob copy at `C:\Users\cshar\.ollama\models\blobs\sha256-3bd1db1ad428f117d4ef77ce11d6e749839430e22356a5f7ec6da442ad3f8a8b`.
