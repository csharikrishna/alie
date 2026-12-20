# ALIE Edge — Progress Log

## Completed (2026-12-20)

| Phase / Track | Status | Summary |
|---|---|---|
| **Phase 0: Discovery & Architecture** | **DONE** | Read-only audits (`stack_auditor` #72, `repo_auditor` #73). Created `ARCHITECTURE.md`, `ARCHITECTURE_DECISIONS.md`, `REUSE_MAP.md`, `IMPLEMENTATION_PLAN.md`, `BASELINE.md`, `PROGRESS.md`. |
| **Phase 1: Core Gateway (`alie/edge/`)** | **DONE** | Created `alie/edge/{__init__,config,proxy,app,__main__}.py` and `config/alie_edge.example.yaml` (`core_dev` #79, #85). Zero new pip deps; zero existing `alie/*.py` modified. |
| **Phases 3–6: Governor, Router, Web-RAG, Memory** | **DONE** | Created `alie/edge/{governor,router,webrag,memory}.py` (`router_mem_dev` #80). Wired into `app.py` with `create_edge_app(...)` default construction. |
| **Phase 7–8: Windows Scripts, Profiles & Deployment Docs** | **DONE** | Created `config/opencode_profiles/opencode.profile-{a,b,c,d}-*.json`, `scripts/edge/{Start-ALIE-Edge,Stop-ALIE-Edge,Test-ALIE-EdgeHealth,Switch-OpenCodeProfile}.ps1`, and `docs/alie_edge/DEPLOYMENT.md` (`stack_auditor` #78, #84, #90). |
| **Hostile Security & Reliability Review** | **DONE** | Read-only review (`architect` #91) identified 2 HIGH, 4 MEDIUM, 5 LOW items; targeted fixes landed and verified (`stack_auditor` #95, `router_mem_dev` #96, `core_dev` #97). |
| **Mocked Test Suite** | **DONE** | `tests/test_edge_{governor,router,webrag,memory,proxy}.py`: **43/43 passed, 0 failed** (`repo_auditor` #86). |
| **Regression Check** | **PARTIAL** | `alie.test_runner -j 1` passed modules 1–16 (**336 passed, 5 skipped, 0 failed**) including all 5 Edge modules; stopped at module 17 on host `<3 GiB` free RAM reserve (`repo_auditor` #98). |

## Hostile Review Fixes Applied (#91 → #95, #96, #97)

1. **HIGH #1 (`app.py`, `proxy.py`)**: Shielded `_cleanup_stream(...)` guarantees `upstream_iter.aclose()` and `slot_cm.__aexit__()` run on every exit path; `sse_with_keepalive` awaits cancelled `next_task`.
2. **HIGH #2 (`app.py`)**: Documented tradeoff of `first_item` pre-fetch (preserves real upstream HTTP status/body without mid-stream retry; see `KNOWN_LIMITATIONS.md`).
3. **MEDIUM #3 (`webrag.py`)**: Replaced per-request `ThreadPoolExecutor(max_workers=1)` with lazy shared executor (`max_workers=2`); documented `public_url` DNS-rebinding limit.
4. **MEDIUM #4 (`Stop-ALIE-Edge.ps1`)**: Removed unsafe `^python` fallback; now fails closed unless `$cmdLine` matches `alie.edge` and `CreationDate` matches `edge.meta.json` `started_at` (within 60s).
5. **MEDIUM #5 (`app.py`)**: Changed untrusted project memory injection from `role: "system"` to shallow-copy `user` message (`_inject_user_context`).
6. **MEDIUM #6 (`memory.py`)**: Rejects `bool` `expires_at` with `ValueError` in `add()` and `update()`.
7. **LOW #7 (`governor.py`)**: Promoted `critical_temp` (`>=90°C`) to `critical_reasons` and enforced `AdmissionRejected('critical_temp')`.
8. **LOW #8 (`config.py`)**: Fails closed if `allow_non_loopback=True` without `gateway_api_key`.
9. **LOW #9 (`app.py`)**: Tracks `queued_requests` separately from `active_requests` until admission is acquired.
10. **LOW #11 (`app.py`)**: Runs synchronous `edge_memory.retrieve` via `asyncio.to_thread`.

## Pending Verification & Next Steps

1. **Live non-destructive Edge smoke test** on `127.0.0.1:8000` (in progress by `stack_auditor`, #99): start, measure idle RSS, probe endpoints, health table, clean stop.
2. **Full `alie.test_runner -j 1` re-run** once host has `>3 GiB` free RAM (baseline: 868 passed, 13 skipped, 0 failed).
3. **Live OpenCode Web (`:4096`) → ALIE Edge (`:8000`) → Ollama (`:11434/v1`) E2E** (Profile C/D) with streaming, tool calling, reasoning, and direct-Ollama vs Edge decode benchmark.
4. **Rebuild `release.manifest.json`** via `alie.m5_release.inventory` if packaging a formal release.

See [TEST_REPORT.md](TEST_REPORT.md), [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md), and [DEPLOYMENT.md](DEPLOYMENT.md).
