# ALIE Edge — Test Report

> For the latest workstation branch test and benchmark evidence (Linux CPU only), see [workstation results](WORKSTATION.md#measured-development-results). Historical results below are preserved.

> **Date:** 2026-12-20  
> **Python:** `C:\ALIE-042-light\venv\Scripts\python.exe` (Python 3.12.10)  
> **Vector extension env:** `ALIE_TEST_VEC_EXTENSION=C:\ALIE-035-light\knowledge-lab\venv\Lib\site-packages\sqlite_vec\vec0.dll`

## 1. Mocked ALIE Edge Unit & Integration Tests — PASS (43/43)

Command:
```powershell
C:\ALIE-042-light\venv\Scripts\python.exe -m pytest tests/test_edge_governor.py tests/test_edge_router.py tests/test_edge_webrag.py tests/test_edge_memory.py tests/test_edge_proxy.py -q
```

Result (`repo_auditor` #86): **`43 passed, 0 failed in 14.21s`**

| Module | Passed | Coverage Highlights |
|---|---|---|
| `tests/test_edge_governor.py` | 9 | `830 MiB` free VRAM accepted as `normal`, `hardware.snapshot` normalization, soft pressure, critical VRAM/RAM rejection, `max_concurrent=1`, `queue_full`, `queue_timeout`, cancellation cleanup, circuit breaker open/close |
| `tests/test_edge_router.py` | 13 | `DIRECT` bypass for coding/file-edit/refactor/test/tool_response/title/compaction/empty, untrusted `tool` role ignored, `WEB` enabled/disabled/offline, `MEMORY` requires `project_id`, `KNOWLEDGE` flag gate, pressure bypass, rolling stats & credential redaction |
| `tests/test_edge_webrag.py` | 8 | Hard `offline_mode` block (0 calls), secret guard on query & snippet, scoped cache isolation + unscoped never cached, SSRF private URL block, URL + content-hash dedup, token budget, non-destructive `inject_evidence`, stale stripping, circuit breaker |
| `tests/test_edge_memory.py` | 6 | SQLite FTS5 CRUD/search, cross-project isolation, empty/`None` `project_id` returns `[]`, unverified/hypothesis excluded from auto-retrieve, secret rejection on write/update, expiry filtering, `format_for_context` `max_tokens` + untrusted framing |
| `tests/test_edge_proxy.py` | 7 | `EdgeConfig` loopback validation & Bearer auth, `/health`, `/ready`, `/v1/models`, non-streaming passthrough preserving `tools`/`reasoning`/`usage`/unknown fields, streaming SSE preserving fragmented `tool_calls`/`finish_reason`/`[DONE]`, upstream 404/500 passthrough, stream cancel cleanup, end-to-end `create_edge_app` wiring |

Post-review re-verification:
- `core_dev` (#97): `py_compile` exit `0` + `tests/test_edge_proxy.py`: **`7 passed in 17.28s`**
- `router_mem_dev` (#96): `py_compile` exit `0` + inline smoke checks for `critical_temp`, `bool` `expires_at` rejection, and shared executor: **`FIXES_OK`**
- `stack_auditor` (#78, #84, #95): 4/4 OpenCode profile JSONs validated with `json.load`; 4/4 `.ps1` scripts parsed with `0` syntax errors; `Switch-OpenCodeProfile.ps1 -Profile C -DryRun` exit `0`.

## 2. Existing ALIE Regression Suite (`alie.test_runner`) — PARTIAL (No Edge Regressions)

- **Discovery:** `alie.test_runner` automatically discovers all 5 `tests/test_edge_*.py` modules via `rglob('test_*.py')` (**43 passed, 0 failed**).
- **Sequential run (`python -m alie.test_runner -j 1`, `repo_auditor` #98):**
  - Modules 1–16: **`336 passed, 5 skipped, 0 failed`** (`test_agent_memory`: 13p, `test_core`: 22p, `test_edge_*`: 43p, `test_final_integration`: 9p/5s, `test_install`: 12p, `test_knowledge`: 38p, `test_lab`: 19p, `test_m2`: 77p, `test_m3`: 55p, `test_m4`: 19p, `test_m5`: 14p, `test_m6`: 15p).
  - Stopped at module 17 (`tests/test_master_audit.py`: 9 passed, 1 skipped, 2 failed) due to **host available RAM < 3 GiB** (`alie.resource_gate.memory_check(start=True)` raised `ContractError: knowledge RAM reserve unavailable`), NOT a code defect:
    - `test_git_edit_during_database_transaction_rolls_back`
    - `test_reranker_response_must_bind_to_reviewed_artifacts`
- **Parallel default run (`-j 3`, earlier):** hit transient Windows `msvcrt.locking` contention (`ResourceBusy`) on `%LOCALAPPDATA%\ALIE\resource-v1.lock`. Additional modules that passed during that run included `native_build` (13p), `phase2_revalidation` (14p), `phase3_revalidation` (28p/2s), `phase4_revalidation` (22p), `phase5_qualification` (5p), and `protocol` (18p).
- **Modules 25+:** not reached due to fail-fast stop on the host RAM reserve check (`-j 1`) and lock contention (`-j 3`).

## 3. Full Windows Regression & Live GTX 1650 Results (PR #1 `review/edge-dataflow-hardening`)

| Test | Status | Evidence |
|---|---|---|
| Full `python -m alie.test_runner -j 1` (with `ALIE_TEST_VEC_EXTENSION=...\vec0.dll`) | **PASS** | **53/53 modules, 922 passed, 13 skipped, 0 failed** (`5m24s`; total `935`, matching Linux `926 + 9 = 935`) |
| Edge pytest suite after persistent NVML optimization (`test_edge_*.py`) | **PASS** | **53 passed, 0 failed in `15.06s`** |
| OpenCode V1 config validation (`opencode debug config` on Profile C) | **PASS** | `EXIT=0` (accepted `"mcp": {"search": {"enabled": false}}`, `permission`, `compaction`) |
| Live non-destructive Edge smoke (`127.0.0.1:8000`) | **PASS** | `6/6 OK`; Edge idle RSS **`86.0 MB`** (`67.13 MB` private) |
| Live `16k-q8` cold load & GPU placement | **PASS** | `100.0% GPU` (`3032.3/3032.3 MiB`), `ctx=16384`, `3099 MiB` used / `837 MiB` free VRAM (`84.9°C`) |
| Paired warm streaming (`3× Direct` vs `3× Edge`) | **PASS** | Median decode **`37.74 t/s` Direct vs `37.66 t/s` Edge (`-0.21%`)**; `cached_tokens: 36/40` on both |
| Persistent NVML probe optimization | **PASS** | `14.86–26.04 ms` warm (`141.51 ms` cold) → **`0.078 ms` median warm** (`>190×` faster) |
| Native tool calling + SSE streaming (Edge) | **PASS** | `finish_reason: "tool_calls"`, `saw_done: true`, valid JSON args, `36.38 t/s`, `reasoning_len: 161` |
| Context overflow guard | **PASS** | `400 context_length_exceeded` before hitting Ollama |
| Streaming cancellation cleanup | **PASS** | `active: 0`, `queued: 0` immediately after canceling at 5 chunks |
| Memory CRUD & isolation (`POST`/`DELETE`, unscoped `400`) | **PASS** | Unscoped `400`, scoped `201`, `DELETE 200`, zero leakage across projects |
| Live `WEB` / `MEMORY` injection against Ollama `16k-q8` (scratch `soft_ram_free_mib=1024`, `soft_temp_c=95.0`) | **PASS** | `MEMORY` (`live-p1` saw `QUARTZ-918`; `live-p2`/unscoped `0` leaks); `WEB` returned **Python 3.15** (`errors: 0, timeouts: 0`) |
| Context estimator fix (`context.py` `3 → 4` bytes/token) + `metrics` rejection logging (`app.py`) | **PASS** | `test_edge_dataflow.py` + `test_edge_proxy.py`: **17/17 passed in `15.51s`** |
| Live browser OpenCode Web (`:4096`) Profile C (`read` + 2× `bash`) | **PASS** | **5/5 `HTTP 200`**, `0` errors, `13,639` native tokens (`13,635` cached), `last_ttft_ms: 800.9 ms`, `tool_response: 3` bypasses, `avg 55.2 µs` routing (note: model stopped cleanly at `10` tokens after 2nd shell call with no closing summary) |

> Note: Existing `C:\ALIE-035-light`, `C:\ALIE-035-evidence`, and `C:\ALIE-042-light` installations were preserved untouched throughout testing.
