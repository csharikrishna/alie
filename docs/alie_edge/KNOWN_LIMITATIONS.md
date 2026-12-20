# ALIE Edge — Known Limitations

> Grounded in Phase 0–8 audits, hostile review (#91), and test runs (#86, #98).

## Security & Network

1. **No DNS-rebinding IP pinning in `AdaptiveWebRAG` (`alie/edge/webrag.py:23,267`)**: Outbound URLs are validated with `alie.knowledge_web.public_url`, which does not pin resolved IP addresses at connect time (unlike `alie.knowledge_web.PinnedHTTPS`). Web-RAG remains **disabled by default** (`enable_web_rag: false`).
2. **Default scope sharing for unscoped OpenCode clients (`alie/edge/app.py:47-60`)**: Standard OpenAI-compatible clients do not send `x-alie-project-id` / `x-alie-session-id`. When absent, `app.py` falls back to `default_project_id="default"` and `default_session_id="default"`, so unscoped requests share the `("default", "default", qhash)` Web-RAG cache bucket and default memory scope. Acceptable for single-user OpenCode; multi-project isolation requires explicit headers.
3. **Optional Bearer auth on loopback**: `gateway_api_key` is optional when bound to `127.0.0.1` (`allow_non_loopback: false`). Setting `allow_non_loopback: true` without `gateway_api_key` fails closed with `ValueError` (`alie/edge/config.py`).

## Streaming & Proxy

4. **Pre-first-chunk `: keepalive` disabled by `first_item` pre-fetch (`alie/edge/app.py:534-564`)**: `app.py` awaits the first upstream SSE chunk before returning `StreamingResponse` so non-200 upstream HTTP errors propagate with their exact status code and body (and never retry mid-stream). Tradeoff: `sse_with_keepalive` does not emit `: keepalive\n\n` during slow Ollama prompt eval / cold model load.
5. **No semantic / vector memory in default venv**: Both `C:\ALIE-042-light\venv` and system Python 3.12.10 lack `sqlite_vec` and `fastembed`. Project memory (`alie/edge/memory.py`) uses SQLite + FTS5 only; vector retrieval (Level 3) is intentionally deferred.

## Host & Upstream Environment

6. **Tight Windows host RAM headroom**: Baseline free RAM was `6.27 GB / 15.84 GB` (~`14.64 GB` commit used), and dropped `< 3 GiB` during regression testing (`repo_auditor` #98), causing `alie.resource_gate.memory_check(start=True)` to fail in `tests/test_master_audit.py`. Heavy concurrent runs should be avoided; run `alie.test_runner -j 1` with `>3 GiB` free RAM.
7. **Warm idle GPU baseline**: GTX 1650 idle temperature was `66.30°C` at `0%` util. `ResourceGovernor` enforces `critical_temp_c=90.0` (rejects new admissions with `critical_temp`) and `soft_temp_c=82.0` (disables optional retrieval).
8. **`ollama list` auto-start quirk**: Invoking `ollama list` on Windows when Ollama is stopped auto-launches `ollama.exe` and `ollama app.exe`, and Ollama Desktop overrides env vars with `8192` ctx / `f16` KV / `fit=1024`. Always probe via passive `GET http://127.0.0.1:11434/api/tags` and start Ollama only via `qwen35-salieri-bench/start-ollama-salieri.ps1`.
9. **Windows `msvcrt.locking` contention under `test_runner -j 3`**: Parallel test workers can hit transient `ResourceBusy` on `%LOCALAPPDATA%\ALIE\resource-v1.lock`. Use `-j 1` for deterministic regression runs.
10. **Upstream `compact_search_mcp.py` in `Test_ALIE`**: Untracked outside this repo; re-initializes per search, lacks caching/dedup/rate-limiting and `Mcp-Session-Id` cleanup. Profile C replaces it with backend `AdaptiveWebRAG` (`mcp: {}`).

## Packaging & Release Hygiene

11. **`release.manifest.json` not rebuilt**: Local `alie/edge/`, `config/opencode_profiles/`, `scripts/edge/`, `tests/test_edge_*.py`, and `docs/alie_edge/` additions have not been sealed into `release.manifest.json`. Rebuild from `alie.m5_release.inventory` only during a deliberate release step.
12. **Live qualification pending**: Physical OpenCode Web → ALIE Edge → Ollama `16k-q8` E2E, decode overhead benchmarking, and full `alie.test_runner -j 1` re-run with `>3 GiB` free RAM are not yet completed (see [TEST_REPORT.md](TEST_REPORT.md)).
