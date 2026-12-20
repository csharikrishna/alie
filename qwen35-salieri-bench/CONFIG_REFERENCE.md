# `Qwen3.5-4B-Salieri` (`Q4_K_M`) — Configuration & Operations Reference

Clean reference for every tuned parameter, profile, measured limit, and operational check on your Windows GTX 1650 (4 GB VRAM / 15.84 GB RAM) setup.  
For full raw benchmark evidence, see [LOCAL_MODEL_BENCHMARK.md](../LOCAL_MODEL_BENCHMARK.md).

---

## 1. Quick Health Check (Run Anytime)

```powershell
.\qwen35-salieri-bench\run-salieri-tests.ps1
```

**What "all good" looks like** (default `16k-q8` profile):
- Ollama version: `0.40.24`
- Bound address: `127.0.0.1:11434` (localhost only — never `0.0.0.0`)
- Residency: **`100% GPU (3032.3 / 3032.3 MiB)`** | `context_length=16384`
- `nvidia-smi`: **`~3,099–3,105 MiB` used / `~830–837 MiB` free** (with no other CUDA apps running)

> [!WARNING]
> **Live catch found on 2026-12-19 23:11**: Launching **Ollama Desktop (`ollama app.exe`)** directly overrode our optimized settings with its own `db.sqlite` GUI setting (`context_length = 8192`) and started **without** `OLLAMA_FLASH_ATTENTION`, `OLLAMA_KV_CACHE_TYPE`, or `LLAMA_ARG_FIT_TARGET` — silently dropping GPU offload from **`34/34` (`100%`)** down to **`24/34` (`63.36%`, `f16` KV, `fit=1024`)**.  
> **Always launch with `.\qwen35-salieri-bench\start-ollama-salieri.ps1`** (or sign out/reboot *and* set Context Length to `16K` in Ollama Desktop Settings). Always check `/api/ps` / `ollama ps` if speed ever feels slow!

---

## 2. Every Persistent Setting Explained

All values below are stored at **Windows `User` scope** (`HKCU\Environment`) by [apply-persistent-env.ps1](./apply-persistent-env.ps1) and applied explicitly by [start-ollama-salieri.ps1](./start-ollama-salieri.ps1).

| Variable | Recommended Value (`16k-q8`) | What It Does | Why This Value |
|---|---|---|---|
| `OLLAMA_HOST` | `127.0.0.1:11434` | Bind address and port | Keeps the API strictly local (never exposed to LAN/internet). |
| `OLLAMA_NUM_PARALLEL` | `1` | Max concurrent requests per model | Single-request mode avoids multiplying KV cache VRAM on a 4 GB GPU. |
| `OLLAMA_MAX_LOADED_MODELS` | `1` | Max models kept in memory at once | Prevents a second model from evicting or pushing Salieri onto CPU. |
| `OLLAMA_MAX_QUEUE` | `8` | Max queued requests when busy | Fails fast instead of piling up memory/timeouts under accidental bursts. |
| `OLLAMA_FLASH_ATTENTION` | `1` | Enables Flash Attention (`--flash-attn on`) | Required for quantized KV caches and lower attention compute/memory overhead. Confirmed `flash_attn = enabled` in llama.cpp logs. |
| `OLLAMA_KV_CACHE_TYPE` | `q8_0` | Quantizes K and V cache tensors | Cuts 8K KV from `256 MiB` (`f16`) → `136 MiB` (`q8_0`); 16K `q8_0` is just `272 MiB` (nearly identical VRAM to 8K `f16` for 2× context). |
| `OLLAMA_CONTEXT_LENGTH` | `16384` | Default server context window (`n_ctx`) | Largest context with `q8_0` KV cache, **100% GPU (`34/34`)**, and comfortable VRAM headroom (`830 MiB` free). |
| `OLLAMA_KEEP_ALIVE` | `15m` | Time model stays resident in VRAM after last call | Avoids reload latency during active coding while freeing VRAM when idle. |
| `OLLAMA_NO_CLOUD` | `1` | Disables Ollama cloud/remote inference features | Keeps execution strictly local and avoids unnecessary cloud calls. |
| `LLAMA_ARG_FIT` | `on` | Enables llama.cpp memory fitting | Automatically protects VRAM instead of crashing with CUDA OOM if another app grabs GPU memory. |
| `LLAMA_ARG_FIT_TARGET` | `256` | Free-VRAM margin (MiB) kept inside CUDA | Default `1024 MiB` unnecessarily pushed ~9 layers onto CPU (`65%` GPU, `15.37 t/s`). `256 MiB` unlocks **100% GPU (`34/34`, `38–40 t/s`)** while keeping real safety margin. |

### Model Parameters (Baked into `qwen3.5-4b-salieri:q4_k_m`)

| Parameter | Value | Source / Note |
|---|---|---|
| Base File | `Qwen3.5-4B-Salieri-Q4_K_M.gguf` | `2,783,446,720` bytes (`2.592 GiB`), SHA256 `3bd1db1ad428f117d4ef77ce11d6e749839430e22356a5f7ec6da442ad3f8a8b` |
| Ollama Model ID | `8e7017a214a1` | Stored in `C:\Users\cshar\.ollama\models\blobs\sha256-3bd1db1a...` |
| Vision Projector | **Excluded** | Saved `672 MB` (`641 MiB`) disk & VRAM; capabilities are `tools`, `thinking`, `completion` only |
| `temperature` | `0.6` | Upstream Salieri recommendation & user requirement |
| `top_p` | `0.95` | Upstream Salieri recommendation & user requirement |
| `top_k` | `20` | Upstream Salieri recommendation & user requirement |
| `repeat_penalty` | `1.0` | Neutral default (recommended for Qwen3.5 thinking models to avoid penalizing code tokens) |
| Template Source | `gguf_chat_template` | Built-in Qwen3.5 chat/tool/thinking template embedded in the GGUF |
| Native Architecture | `qwen35` (4.3B, 262K max ctx) | Hybrid linear + full attention: only **8 of 32** layers hold KV cache |

---

## 3. Profile Comparison (All Tested at 100% GPU)

Use `start-ollama-salieri.ps1 -Profile <name>` to switch temporarily, or `apply-persistent-env.ps1 -Profile <name>` to persist.

| Profile | `n_ctx` | KV Cache Type (Size) | `FIT_TARGET` | Layers on GPU | Peak VRAM (`nvidia-smi`) | Free VRAM | Short TG (no-think / think) | Long TG (tokens) | Long Cold PP | Multi-Needle | Best For |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| **`16k-q8` (Default)** | **16,384** | **`q8_0` (`272 MiB`)** | **`256`** | **34/34 (100%)** | **3,105 MiB** | **830 MiB** | **38.01 / 36.28 t/s** | **31.77 t/s (11.8K)** | **106.49 t/s (~111 s)** | **4/4** | Daily coding, agents, IDE use |
| `32k-q4` | 32,768 | `q4_0` (`288 MiB`) | `128` | 34/34 (100%) | 3,201 MiB | 734 MiB | 38.10 / 35.96 t/s | 26.82 t/s (23.5K) | 92.05 t/s (~256 s) | 4/4 | Large multi-file context (close browsers first) |
| `8k-q8` | 8,192 | `q8_0` (`136 MiB`) | `256` | 34/34 (100%) | 2,929 MiB | 1,006 MiB | 39.81 / 37.36 t/s | 34.72 t/s (6.0K) | 115.77 t/s (~52 s) | 4/4 | Tight VRAM / browsers & other apps open |

**Why `32K Q8_0` is NOT a profile**: Its KV cache is `544 MiB` (projected total `3,389 MiB` vs `3,296 MiB` CUDA free), forcing `28/34` layers (`73.88%` GPU) and cutting speed to `17.05 t/s` at 23.5K tokens.

### KV Cache Memory Formula (Measured on This Model)
- **Model weights (`CUDA0`)**: `2,572.86 MiB` (fixed for `Q4_K_M`, 34/34 layers)
- **Recurrent state (`RS`, hybrid linear layers)**: `50.25 MiB` (fixed regardless of `n_ctx`)
- **KV cache (8 full-attention layers)**:
  - `f16`: `256 MiB` @ 8K (`32.0 MiB / 1K tokens`)
  - `q8_0`: `136 MiB` @ 8K → `272 MiB` @ 16K → `544 MiB` @ 32K (`17.0 MiB / 1K tokens`)
  - `q4_0`: `144 MiB` @ 16K → `288 MiB` @ 32K (`9.0 MiB / 1K tokens`)
- **Compute buffer**: ~`95 MiB` @ 8K, `135 MiB` @ 16K, `215 MiB` @ 32K

---

## 4. Practical Tuning & Client Usage

### Ollama Native API (`http://127.0.0.1:11434/api/chat`)
```json
{
  "model": "qwen3.5-4b-salieri:q4_k_m",
  "messages": [{ "role": "user", "content": "Explain this traceback..." }],
  "think": true,
  "options": {
    "num_ctx": 16384,
    "num_predict": 2048,
    "temperature": 0.6,
    "top_p": 0.95,
    "top_k": 20
  }
}
```

### OpenAI-Compatible Endpoint (`http://127.0.0.1:11434/v1`)
- Base URL: `http://127.0.0.1:11434/v1`
- Model: `qwen3.5-4b-salieri:q4_k_m`
- API Key: `ollama` (ignored locally; no real secret needed)

### When to Use `think: true` vs `think: false`
- **`think: true` (default for Salieri)**: Best for debugging, code review, and **multi-turn tool-calling agents** (verified 6/6 clean tool calls, 0 XML leaks, 0 action loops).
- **`think: false`**: Best for **fast short answers** (`< 1 s` TTFT), **strict JSON schema extraction** (`format: { ... }`), or avoiding the 4B overthinking loop seen on dense single-shot codegen/multi-file prompts (which hit `4,096` thinking tokens in our retest).

---

## 5. Common Commands & Rollback

```powershell
# Start recommended 16K Q8_0 server (localhost, 100% GPU)
.\qwen35-salieri-bench\start-ollama-salieri.ps1

# Switch temporarily to 32K Q4_0 (100% GPU) or 8K Q8_0 (max VRAM headroom)
.\qwen35-salieri-bench\start-ollama-salieri.ps1 -Profile 32k-q4
.\qwen35-salieri-bench\start-ollama-salieri.ps1 -Profile 8k-q8

# Verify server, localhost bind, and 100% GPU residency
.\qwen35-salieri-bench\run-salieri-tests.ps1

# Re-run full 6-test automated coding/debugging/tool-calling sandbox suite
.\qwen35-salieri-bench\run-salieri-tests.ps1 -Full -NumCtx 16384

# Roll back persistent User-scope env vars
.\qwen35-salieri-bench\apply-persistent-env.ps1 -Rollback
```

### Safety & Cleanup Notes
- **Abliterated model**: Upstream card notes reduced refusals — always keep tool execution sandboxed with explicit approvals.
- **VRAM contention**: Running another GPU server (such as `ALIE-042-light`) simultaneously on this 4 GB GTX 1650 will trigger partial CPU offload.
- **Optional disk cleanup**: `qwen35-salieri-bench\models\Qwen3.5-4B-Salieri-Q4_K_M.gguf` (`2.592 GiB`) is a duplicate of the blob already stored in `C:\Users\cshar\.ollama\models\blobs\`; deleting that raw source copy reclaims `2.59 GiB` on `C:` (currently `83.4 GB` free) without affecting Ollama.
- **Do not touch `ALIE_035` source files**: All setup, scripts, and logs live isolated inside `qwen35-salieri-bench/`.
