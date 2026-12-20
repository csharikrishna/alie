# ALIE Edge — Verified Phase 0 Baseline

> Captured read-only on 2026-12-20 by `stack_auditor` and `repo_auditor`. No files were modified, no models were loaded, and no secrets were read.

## 1. Host Hardware & OS

| Component | Measured Value |
|---|---|
| OS | Windows 11 Home Insider Preview Single Language 10.0.26320 (Build 26320) |
| CPU | Intel(R) Core(TM) i5-10300H @ 2.50GHz (4 cores / 8 logical) |
| RAM | 15.84 GB total / 6.27 GB free at snapshot |
| Commit | 31.84 GB limit / ~14.64 GB used / 17.20 GB free |
| GPU | NVIDIA GeForce GTX 1650, driver 621.47, 4096 MiB total / 3935 MiB free / 0 MiB used, 0% util, 66.30°C idle, no compute apps |
| Disk `C:` | 374.98 GB used / 80.93 GB free |

## 2. Network Ports

| Port | Purpose | Snapshot State |
|---|---|---|
| `4096` | OpenCode Web UI | Free at initial snapshot |
| `8000` | ALIE Edge gateway (planned) | Free at initial snapshot |
| `8090` | ALIE managed `llama-swap` (`Start-ALIE.ps1`) | Free at initial snapshot |
| `8099` | Auxiliary local port | Free at initial snapshot |
| `11434` | Ollama HTTP API | Free at initial snapshot (**note:** running `ollama list` auto-launched `ollama` PID 11316 on `11434` and `ollama app` PID 24700 on `5571`; no models loaded) |

## 3. Installed Tools & Python Environments

| Tool | Version / Path |
|---|---|
| `opencode` | `1.19.6` (`C:\Users\cshar\AppData\Roaming\npm\opencode.ps1`) |
| `ollama` | `0.40.24` (`C:\Users\cshar\AppData\Local\Programs\Ollama\ollama.exe`; `v0.40.25` available) |
| `aider` | `0.86.2` (`C:\Users\cshar\.local\bin\aider.exe`) |
| `python` | `3.12.10` (`C:\Users\cshar\AppData\Local\Programs\Python\Python312\python.exe`) |
| `git` | `2.55.0.windows.5` |
| ALIE v0.4.2 venv | `C:\ALIE-042-light\venv\Scripts\python.exe` (`Python 3.12.10`) |

**Python packages** (identical in both `C:\ALIE-042-light\venv` and system Python 3.12.10):
- Installed: `fastapi`, `uvicorn`, `httpx`, `pytest`, `pydantic`, `yaml`.
- Missing: `sqlite_vec`, `fastembed`.

## 4. Installed Ollama Models (8)

| Model | Size |
|---|---|
| `qwen3.5-4b-salieri:q4_k_m` | 2.8 GB |
| `qwen2.5-coder:1.5b` | 986 MB |
| `gemma3:1b` | 815 MB |
| `llama3.2:1b` | 1.3 GB |
| `deepseek-r1:1.5b` | 1.1 GB |
| `smollm2:135m` | 270 MB |
| `qwen2.5:0.5b` | 397 MB |
| `nomic-embed-text:latest` | 274 MB |

## 5. Salieri Ollama Profiles (`qwen35-salieri-bench/start-ollama-salieri.ps1`)

| Profile | Context | KV Quant | Fit Target | Free VRAM (approx.) | Notes |
|---|---|---|---|---|---|
| `16k-q8` (default) | 16384 | `q8_0` | 256 | ~830 MiB | 34/34 GPU layers; ~3,105 MiB used; conflicts with ALIE's hardcoded 1024 MiB reserve |
| `32k-q4` | 32768 | `q4_0` | 128 | ~734 MiB | Tighter VRAM margin |
| `8k-q8` | 8192 | `q8_0` | 256 | ~1006 MiB | Fits ALIE's 1024 MiB reserve threshold (Profile D safe mode) |

Common flags: `127.0.0.1:11434`, `OLLAMA_NUM_PARALLEL=1`, `OLLAMA_MAX_LOADED_MODELS=1`, `OLLAMA_MAX_QUEUE=8`, `OLLAMA_FLASH_ATTENTION=1`, `OLLAMA_KEEP_ALIVE=15m`, `OLLAMA_NO_CLOUD=1`.  
**Warning:** Ollama Desktop (`ollama app.exe`) overrides env with `8192` ctx / `f16` KV / `fit=1024`; always launch via `start-ollama-salieri.ps1`.

## 6. Live OpenCode Workspace (`C:\Users\cshar\Documents\Test_ALIE`)

- Git: branch `master`, HEAD `226843d Baseline Test_ALIE workspace`.
- Dirty state: modified `calculator.py`, `opencode.json`; untracked `calculator_aider_test.py`, `calculator_opencode_test.py`, `compact_search_mcp.py`, `zip_bomb/`.
- `opencode.json` (V1): `enabled_providers: ["ollama"]`; disables `title`/`summary` agents; enables `read/edit/write/bash/glob/grep`; disables `webfetch/websearch/todowrite/todoread/task/skill/patch`.
- Provider `ollama`: `@ai-sdk/openai-compatible`, `baseURL: http://127.0.0.1:11434/v1`, model `qwen3.5-4b-salieri:q4_k_m` (`tool_call: true`, `reasoning: true`, `temperature: true`, `limit: {context: 16384, output: 1024}`, `options: {temperature: 0.6, top_p: 0.95}`).
- MCP `search`: `["python", "-B", "C:/Users/cshar/Documents/Test_ALIE/compact_search_mcp.py"]` (`py_compile` exit 0; `https://mcp.parallel.ai/mcp` reachable: `HEAD -> 405`, `OPTIONS -> 204`).
  - Known limits: re-runs `initialize` per search, no caching/dedup/rate-limiting, no `Mcp-Session-Id` cleanup, broad `except Exception: pass` can pass raw text up to 1800 chars, no opt-in outbound gate.

## 7. Existing ALIE Installations (Preserved Read-Only)

- `C:\ALIE-042-light`: exists, `lifecycle.json` shows `state: "stopped"` (`pid: 14120`, `run_id: 8d6a8028be564c6f878541353be47c5c`), `.lab_key` present (not read).
- `C:\ALIE-035-light`: exists (read-only confirmed).
- `C:\ALIE-035-evidence`: exists (read-only confirmed; `.lab_key` not read).
- Prior ALIE v0.4.2 test baseline (from swarm board #66, 2026-12-18): `alie.test_runner` with `vec0.dll`: **47/47 modules, 868 passed, 13 skipped, 0 failed** (`C:\ALIE-042-evidence\test_runner_vec.txt`). Live `tool_calling` on `ALIE-042-light:8090` previously failed with `503 lab_execution_failed` (`cleanup_unproven`), further justifying Option B over Option C for OpenCode coding.
- Repository `C:\Users\cshar\Downloads\ALIE_035`: `alie-local` `0.4.2`, ~96 modules in `alie/`, 49 test files in `tests/`, 8 `.ps1` in `scripts/`, `qwen35-salieri-bench/CONFIG_REFERENCE.md`.

## 8. Key Risks Observed

1. **`ollama list` auto-starts Ollama** on Windows when stopped (use `GET /api/tags` instead).
2. **Tight RAM headroom** (`6.27 GB` free / `15.84 GB` total, `14.64 GB` commit used before any model loads).
3. **Warm idle GPU** (`66.30°C` at `0%` util — monitor thermals under sustained coding loops).
4. **Hardcoded `1024 MiB` VRAM reserve** in `governor.py`, `hardware.py`, `hardware_profiles.py`, `lab_monitor.py` rejects `16k-q8` (`~830 MiB` free).
5. **Dirty `Test_ALIE` workspace** (uncommitted `opencode.json`, `calculator.py`, untracked `compact_search_mcp.py`, `zip_bomb/`).
