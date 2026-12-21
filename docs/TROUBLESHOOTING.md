# ALIE Edge & Core Troubleshooting Playbook

Consolidated failure diagnosis and recovery steps for **ALIE Edge** on Windows (GTX 1650 / RTX 3060) and common regression-suite issues.

> Always probe Ollama passively via `GET http://127.0.0.1:11434/api/tags` or `alie-edge doctor` / `scripts/edge/Test-ALIE-EdgeHealth.ps1`. Never run `ollama list` as a health probe on Windows — it auto-launches Ollama Desktop and can override tuned environment variables.

---

## Quick Triage

```powershell
# Unified CLI read-only preflight (exits non-zero on failure)
.\.venv\Scripts\python.exe -m alie.edge.cli doctor --mode single

# Health check with optional auth & project scope
.\scripts\edge\Test-ALIE-EdgeHealth.ps1 -Port 8000

# Tail recent Edge logs
.\.venv\Scripts\python.exe -m alie.edge.cli logs --lines 100
.\.venv\Scripts\python.exe -m alie.edge.cli logs --lines 100 --stderr
```

---

## 1. Cold Load, Slow Decode, or `ollama list` Auto-Start Quirk

**Symptoms:** First token is slow, GPU offload drops from `100%` (`34/34` layers) to ~`63–65%` (`~15 t/s` instead of `38–40 t/s`), or `ollama ps` shows `8192` context with `f16` KV cache instead of `16384` / `q8_0`.

**Cause:** Launching Ollama Desktop (`ollama app.exe`) directly or invoking `ollama list` when stopped starts the GUI app, which ignores `OLLAMA_FLASH_ATTENTION`, `OLLAMA_KV_CACHE_TYPE`, and `LLAMA_ARG_FIT_TARGET=256`.

**Fix:**
1. Quit Ollama Desktop / stop the unintended server cleanly.
2. Start Ollama only via the tuned script:
   ```powershell
   .\qwen35-salieri-bench\start-ollama-salieri.ps1 -Profile 16k-q8
   ```
3. Verify passive residency: `GET http://127.0.0.1:11434/api/ps` should show `100% GPU` and `context_length: 16384`.
4. See [qwen35-salieri-bench/CONFIG_REFERENCE.md](../qwen35-salieri-bench/CONFIG_REFERENCE.md) for the exact env-var values.

---

## 2. VRAM / RAM Pressure & Governor Rejections

**Symptoms:** HTTP `503` / `429` or `/dashboard` / `/status` reports pressure reasons (`soft_vram`, `critical_vram`, `soft_ram`, `critical_ram`, or `soft_temp` / `critical_temp`).

**Default thresholds (`config/alie_edge.example.yaml`):**
- VRAM: `soft_vram_free_mib: 512`, `critical_vram_free_mib: 256`
- RAM: `soft_ram_free_mib: 3072`, `critical_ram_free_mib: 2048`
- Temperature: `soft_temp_c: 82.0` (skips optional Web-RAG), `critical_temp_c: 90.0` (rejects new admissions)

**Fix:**
- Close extra browser tabs, IDEs, or secondary CUDA apps before raising any threshold.
- **Do not weaken safety reserves** to force a request through.
- For 4 GB GPUs under tight memory, pair Edge with the Ollama `8k-q8` profile (Profile D) or keep `OLLAMA_NUM_PARALLEL=1` and `OLLAMA_MAX_LOADED_MODELS=1`.
- During pytest runs on low-RAM Windows laptops, `tests/test_master_audit.py` can fail `memory_check(start=True)` below `3 GiB` free RAM, or parallel workers can hit `msvcrt.locking` contention on `resource-v1.lock`. Run single-threaded:
  ```powershell
  .\.venv\Scripts\python.exe -m alie.test_runner -j 1
  ```

---

## 3. Ollama `num_ctx` Mismatch

**Symptoms:** `alie.edge.setup --check-ollama-ctx` fails, or Edge returns HTTP `503` reporting a context mismatch, or OpenCode triggers repeated compaction loops.

**Cause:** The model's Modelfile `num_ctx` is missing or lower than the configured `context_window` (e.g., `16384`).

**Fix:**
1. Inspect read-only (never loads the model):
   ```powershell
   .\.venv\Scripts\python.exe -m alie.edge.ollama_context --model qwen3.5-4b-salieri:q4_k_m --context 16384
   ```
2. Optionally create a **new** context alias (never overwrites the original tag):
   ```powershell
   .\.venv\Scripts\python.exe -m alie.edge.ollama_context --model qwen3.5-4b-salieri:q4_k_m --context 16384 --fix-ollama-ctx
   ```
3. Update your generated `edge.yaml` and OpenCode profile to select the new alias, then restart Edge.
4. Note: `auto_heal_context` is `false` by default and should stay off unless you explicitly opt in to admitted reloads.

---

## 4. `OPENCODE_CONFIG_DIR` & Profile Isolation

**Symptoms:** OpenCode merges unexpected global MCP servers, shows extra tools beyond the strict six-tool set (`read`, `glob`, `grep`, `edit`, `write`, `bash`), or prints a missing-type warning for a search MCP.

**Cause:** Existing global/project OpenCode config merges with generated profiles unless isolated.

**Fix:**
- Always launch OpenCode Web using an isolated `OPENCODE_CONFIG_DIR` and child-process `OPENCODE_CONFIG_CONTENT` as printed by `alie.edge.setup` (or use `alie-edge start single` / `Start-OpenCode-Laptop.ps1`).
- Generate fresh profiles into a new `--state-dir` rather than editing your daily profile in place.
- Check `/status` or `/metrics` (`last_context.original_tool_costs`, `tool_costs`, `removed_tools`) to verify what OpenCode actually sent.

---

## 5. Thermal Soft/Critical Pressure

**Symptoms:** Web-RAG is skipped (`soft_temp`, `>= 82°C`) or requests are rejected with `critical_temp` (`>= 90°C`).

**Cause:** Sustained prefill/decode on laptop GPUs (GTX 1650 idle baseline is often ~`66°C`).

**Fix:**
- Allow cooldown between long context sweeps; avoid running `sweep_context.py` concurrently with Edge.
- Check cooling vents/fan curve; **do not** raise `critical_temp_c` above `90°C`.
- On soft pressure, Edge intentionally skips optional network retrieval (`research_cache_under_pressure: false`) rather than stalling or compounding load.

---

## 6. Port Conflicts & Clean Stop

**Symptoms:** `OSError: [WinError 10048]` / address already in use on `8000` (Edge), `4096` (OpenCode Web), `8001`/`4097` (rehearsal), or `11434` (Ollama).

**Fix:**
1. Stop owned Edge processes safely via PID + identity verification:
   ```powershell
   .\.venv\Scripts\python.exe -m alie.edge.cli stop
   # or legacy script:
   .\scripts\edge\Stop-ALIE-Edge.ps1
   ```
2. **Never kill by port or broad process name.** Both `alie-edge stop` and `Stop-ALIE-Edge.ps1` verify the PID's command line matches `alie.edge`, is not `ollama`/`opencode`, and matches the recorded start time (<= 60s delta).
3. If an unrelated process owns the port, choose another `--port` rather than terminating it.

---

## 7. Auth `401` / `403` Errors

**Symptoms:** `GET /ready`, `GET /v1/models`, `GET /status`, or `POST /v1/chat/completions` returns `401 Unauthorized` or `403 Forbidden`.

**Checks:**
- **Missing/wrong Bearer key:** When `gateway_api_key` / `ALIE_EDGE_API_KEY` is configured (mandatory for `allow_non_loopback: true` and `rehearsal`), every protected request must send `Authorization: Bearer <key>`.
- **DPAPI key mismatch (remote mode):** The host and laptop each store their own DPAPI-encrypted copy of the same shared secret. Re-verify both decrypt cleanly with `Start-ALIE-Host.ps1` / `Start-OpenCode-Laptop.ps1`.
- **Health script:** Pass `-KeyFile` and `-ProjectId` to `scripts/edge/Test-ALIE-EdgeHealth.ps1` (or use `alie-edge status --key-file ... --project-id ...`).
- **Diagnostics protection:** If `protect_diagnostics: true`, `/status`, `/metrics`, and `/dashboard` also require Bearer auth.
- **No proxies/redirects:** Remote clients intentionally refuse HTTP proxies and redirects so Bearer tokens are never leaked.

---

## 8. `x-opencode-session-id` & Project Scoping

**Symptoms:** `/v1/research/activity` returns empty, project memory does not recall across turns, or Edge cache is never reused.

**Cause:** Unscoped requests never receive persistent project memory or scoped cache reuse. Both project and session IDs are required.

**Fix:**
- Confirm the generated YAML's `default_project_id` / `lock_project_scope` matches the provider header `x-alie-project-id`.
- Confirm OpenCode v1 sends `x-opencode-session-id` (and `trust_opencode_session_header: true` is set in the generated profile).
- When querying `/v1/research/activity` directly, pass both `x-alie-project-id` and `x-alie-session-id` matching the active chat session.
- A different session ID intentionally returns no activity from the first session.

---

## 9. Google News Redirects & External Research Failures

**Symptoms:** Research activity logs show `redirect_blocked` or provider breaker tripped.

**Cause:** Edge strictly validates DNS answers, pins public HTTPS addresses, and **refuses all HTTP redirects** to prevent SSRF. Google News redirect links are blocked by design and count toward the per-provider breaker.

**Fix:** This is expected defense-in-depth behavior. Wikipedia hits use direct MediaWiki plaintext extracts when reachable; other failed fetches fall back to existing snippets.
