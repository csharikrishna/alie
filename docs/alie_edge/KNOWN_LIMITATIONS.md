# ALIE Edge — Known Limitations

> Grounded in Phase 0–8 audits, hostile review (#91), and test runs (#86, #98).

## Security & Network

1. **Pinned public providers**: Edge validates all DNS answers, pins the selected public address and verifies TLS against the original host. Redirects are rejected; the OS resolver itself can still outlast the bounded retrieval wait. Returned citation URLs are format-validated, not fetched or certified. Web-RAG remains disabled by default.
2. **Scope is explicit**: Unscoped requests receive no persistent project memory or scoped Edge cache reuse. Both project and session identifiers are required for reuse; caller-provided labels are not tenant authentication. Explicit private configuration may pin scope for a single project.
3. **Optional Bearer auth on loopback**: `gateway_api_key` is optional when bound to `127.0.0.1` (`allow_non_loopback: false`). Setting `allow_non_loopback: true` without `gateway_api_key` fails closed with `ValueError` (`alie/edge/config.py`).

## Streaming & Proxy

4. **SSE keepalive boundary**: Edge validates upstream status/headers before emitting downstream headers. It can keep alive first-token prefill after those headers, but cannot do so while waiting for Ollama to return HTTP headers, during retrieval, or during the admission queue. Mid-stream failures are not replayed.
5. **No semantic / vector memory in default venv**: Both `C:\ALIE-042-light\venv` and system Python 3.12.10 lack `sqlite_vec` and `fastembed`. Project memory (`alie/edge/memory.py`) uses SQLite + FTS5 only; vector retrieval (Level 3) is intentionally deferred.

## Host & Upstream Environment

6. **Tight Windows host RAM headroom**: Baseline free RAM was `6.27 GB / 15.84 GB` (~`14.64 GB` commit used), and dropped `< 3 GiB` during regression testing (`repo_auditor` #98), causing `alie.resource_gate.memory_check(start=True)` to fail in `tests/test_master_audit.py`. Heavy concurrent runs should be avoided; run `alie.test_runner -j 1` with `>3 GiB` free RAM.
7. **Warm idle GPU baseline**: GTX 1650 idle temperature was `66.30°C` at `0%` util. `ResourceGovernor` enforces `critical_temp_c=90.0` (rejects new admissions with `critical_temp`) and `soft_temp_c=82.0` (disables optional retrieval).
8. **`ollama list` auto-start quirk**: Invoking `ollama list` on Windows when Ollama is stopped auto-launches `ollama.exe` and `ollama app.exe`, and Ollama Desktop overrides env vars with `8192` ctx / `f16` KV / `fit=1024`. Always probe via passive `GET http://127.0.0.1:11434/api/tags` and start Ollama only via `qwen35-salieri-bench/start-ollama-salieri.ps1`.
9. **Windows `msvcrt.locking` contention under `test_runner -j 3`**: Parallel test workers can hit transient `ResourceBusy` on `%LOCALAPPDATA%\ALIE\resource-v1.lock`. Use `-j 1` for deterministic regression runs.
10. **Upstream `compact_search_mcp.py` in `Test_ALIE`**: Untracked outside this repo; re-initializes per search, lacks caching/dedup/rate-limiting and `Mcp-Session-Id` cleanup. Profile C replaces it with backend `AdaptiveWebRAG` (`mcp: {}`).

## Packaging & Release Hygiene

11. **Legacy release manifest is not resealed**: GitHub source checkout lacks the pinned upstream-core.zip required by the managed ALIE inventory. Do not bypass the inventory gate or claim managed-runtime package verification. Edge source installation does not require that archive.
12. **New workstation changes need physical requalification**: the previous main has owner-reported live GTX 1650 results; this branch has CPU/mock regression evidence only. Run the paired benchmark and fresh OpenCode smoke test on Windows before promoting this branch.

13. **Estimated context only**: the dashboard also displays native usage if emitted by the upstream, but estimates are not exact. no native tokenizer endpoint is used by Edge. Overestimation may reject valid prompts; underestimation may still overflow Ollama. Client compaction remains authoritative. Optional tool description shortening is for recognized OpenCode tool shapes only; it can affect model behavior and must be tested. Existing OpenCode global/project configuration can merge with generated profiles. Generated locked-project profiles accept the native OpenCode v1.19.6 session header; other versions or clients need an explicit session header, and the physical integration remains to be verified.
14. **Knowledge adapter deferred**: KNOWLEDGE routing is not wired to a repository index in Edge; use native OpenCode grep/glob/read or an explicitly configured knowledge MCP.
15. **GPU telemetry advisory**: NVML reports global GPU values, not per-process WDDM budgets or proof of GPU residency. Ollama manages model placement. Physical performance and cancellation need verification.
