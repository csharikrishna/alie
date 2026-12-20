# GTX 1650 Edge request dataflow review

Base commit: ef34323ad5225e104cc37b201e9fe54b0a8a0614.

## Architecture decision

Keep OpenCode Web v1 + Ollama + existing Salieri 16K-Q8 profile. Edge is a CPU-only optional gateway, not an additional inference engine. Direct Ollama remains the fallback.

```text
OpenCode Web — user-approved read/edit/grep/glob/bash
  | OpenAI-compatible requests
Edge: validate/auth + bounded JSON body
  | conservative estimated context and scope checks
  | bounded queue -> one lease -> one fresh resource probe
  | deterministic router (DIRECT default)
  | opt-in WEB or project MEMORY, only when pressure permits
  | temporary bounded evidence; drop optional evidence on estimated overflow
  | pooled HTTP/SSE -> validate status -> stream / cancellation cleanup
Ollama (single resident model; verified startup script)
  | CUDA inference on GTX 1650
```

## Corrected defects

- Admission no longer races on the active counter: reserve semaphore capacity before awaiting and count waiters only when full. Retrieval runs *inside* the admitted lease, not before admission.
- One resource snapshot per admitted generation, off the async event loop; use NVML directly when available, otherwise existing hardware diagnostics. Optional retrieval uses the lease's snapshot. This does not replace Windows WDDM accounting.
- The default queue is two, plus one active generation; the default request body cap is 2 MiB for the intended text-only model.
- Unscoped requests no longer share a fake project/session. Both scope identifiers are needed for cache reuse; memory management requires project scope. These are single-operator scope labels, not multi-user ACLs.
- Edge sends cleaned short queries to fixed public providers rather than raw IDE wrappers. Reject recognizable secrets, private paths and code-like inputs; disable the inherited unscoped web cache and unsolicited loopback search. Limit pending web worker jobs and response sizes. This is not complete DLP or DNS pinning.
- Fast estimated context accounting includes messages and tool schemas and reserves output/safety margin; optional evidence is discarded if it would exceed the estimate. No silent client history truncation.
- Separate upstream SSE HTTP headers from first bytes so status errors remain HTTP errors, and first-token keepalive works after upstream headers are available. Transport failures and incomplete streams are not successful terminal outcomes; cleanup releases the lease. Client disconnection is monitored during pre-response work.
- Profiles explicitly request shell/edit approvals, disable external-directory tooling, avoid sharing/autoupdate, preserve compaction, and disable the known search MCP in Edge/offline profiles. These templates need live OpenCode validation and do not sandbox arbitrary shell commands.
- Restored fail-closed legacy authoritative schema handling for unreviewed dialects and repeated alternation patterns; add the small URI validator dependency for the existing validation test. Edge does not execute tools or run managed inference.

## Remaining release gates

- Windows 11 + real GTX 1650 + Ollama + OpenCode Web qualification remains mandatory. Measure direct versus Edge prefill/decode, VRAM, working set, actual context, edit/tool approval reliability, cold/warm startup and sustained cancellation.
- No claims of latency, VRAM or task-success improvement without physical measurement. Resource probes are best-effort global telemetry, not model-specific WDDM admission.
- No automatic repository index/embedding and no extra inference pass. Project memory is opt-in and unscoped requests abstain. Web provider coverage is limited; do not treat snippets as authoritative software documentation.
- No native upstream ZIP in this Git checkout; managed-runtime release inventory fails closed. Historical release manifest is deliberately not re-sealed with fabricated source bytes. Restore the independently reviewed archive before attempting a managed release.
- Native vector test requires reviewed extension and SQLite development headers; optional vector support is not required for Edge.

## Software validation (Linux audit environment, Python 3.12)

- Original Edge baseline: 43 passed.
- Full isolated runner (`python -m alie.test_runner -j 2`): 926 passed, 9 skipped, 0 failed across 53 modules. The optional native vector build could not run because this environment lacks sqlite3ext.h.
- Final focused rerun after resource-probe and bounded fetch changes: 78 passed (Edge, legacy schema compatibility/finalization).
- Dependency check: no broken requirements. Diff whitespace check and compile checks passed.
- Native Windows / physical GPU / browser-based OpenCode end-to-end tests were not run in this Linux review environment.

## Windows 11 GTX 1650 Verification & Optimization (PR #1 follow-up)

- **Full Windows regression suite (`python -m alie.test_runner -j 1`, `ALIE_TEST_VEC_EXTENSION=...\vec0.dll`, `5.26 GB` free RAM):** **53/53 modules, 922 passed, 13 skipped, 0 failed** (`5m24s`; total `935`, matching Linux `926 + 9 = 935`).
- **OpenCode V1 profile validation:** `opencode debug config` accepted `opencode.profile-c-edge-online.json` (`EXIT=0`), including `"mcp": {"search": {"enabled": false}}`, `permission`, `compaction`, `share: "disabled"`, and `autoupdate: false`.
- **Measured optimization (`alie/edge/governor.py`):** replaced per-request `pynvml.nvmlInit()` + `nvmlShutdown()` (**`14.86–26.04 ms` warm, `141.51 ms` cold**) with a thread-safe persistent NVML session (`atexit` shutdown + single retry on `NVMLError`): **`0.078 ms` median warm** (`>190×` faster probe). All 6 Edge pytest modules re-passed: **53/53 in `15.06s`**.
- **Live `16k-q8` stack (`qwen3.5-4b-salieri:q4_k_m`, Ollama `0.40.24`, ALIE Edge `86.0 MB` RSS / `67.13 MB` private):**
  - Cold load: `100.0% GPU` (`3032.3 / 3032.3 MiB`), `context_length: 16384`, `3099 MiB` used / `837 MiB` free VRAM (`84.9°C`), `cold_ms: 12095.9 ms` (`ttft: 8809.2 ms`).
  - Paired warm streaming (`3× Direct` vs `3× Edge`, identical prompt, `128` completion tokens): median decode **`37.74 t/s` Direct vs `37.66 t/s` Edge (`-0.21%`)**; median total **`3759.3 ms` Direct vs `3896.0 ms` Edge**; prefix cache preserved (`cached_tokens: 36/40`).
  - Tiny warm TTFT after persistent NVML fix (`3×`): Direct `[749.8, 368.2, 318.6] ms` vs Edge `[478.0, 332.7, 319.3] ms`.
  - Native tool calling + SSE streaming (`read` tool): `finish_reason: "tool_calls"`, `saw_done: true`, valid JSON `{"filePath":"calculator.py"}`, `id` preserved, `36.38 t/s`.
  - Context overflow guard: `60,000`-char prompt rejected with `400 context_length_exceeded` before hitting Ollama.
  - Streaming cancellation: canceled after 5 chunks → `active: 0`, `queued: 0`.
  - Memory CRUD & isolation: unscoped `POST /v1/memory` → `400`, scoped `POST` → `201`, `DELETE` → `200`, zero leakage to `live-p2` or unscoped requests.
  - Router latency: `avg_latency_us: 61.71 µs` (`max: 234 µs`).
  - **Live `MEMORY` & `WEB` injection verified (in-process `TestClient` against real Ollama `16k-q8`, `soft_ram_free_mib=1024`, `soft_temp_c=95.0` strictly in scratch test):**
    - `MEMORY` (`live-p1`): routed `MEMORY` (`explicit_memory_query`), injected `[UNTRUSTED_PROJECT_MEMORY]`, model saw `QUARTZ-918`; `live-p2` and unscoped had zero cross-project leakage.
    - `WEB`: routed `WEB`, fetched live web evidence (`errors: 0`, `timeouts: 0`, `cache_entries: 1`), model returned **Python 3.15** (October 2026).
    - Router latency: `avg 141.5 µs` (`max 293 µs`).
  - **Live browser OpenCode Web (`:4096`) Profile C bug caught & fixed:**
    - `context.py` at `3 UTF-8 bytes/token` falsely rejected OpenCode v1.19.6 fresh chats (`13,639` real native tokens) with `400 context_length_exceeded`. Fixed to `4 UTF-8 bytes/token` (still rejects genuinely oversized `60K`-char requests) and recorded `context_length_exceeded` rejections in `metrics` (`app.py`).
    - Re-ran `tests/test_edge_dataflow.py` + `tests/test_edge_proxy.py`: **17/17 passed in `15.51s`**.
    - Live browser retry (`"Read calculator.py and run python calculator.py to verify it passes."`): **5/5 `HTTP 200`**, `0` errors, `0` rejections, `active: 0`, `queued: 0`; native `read` + 2× `bash` tool calls executed; `by_route: {"DIRECT": 5}`, `by_reason: {"direct_task_cue": 1, "pressure_bypass": 1, "tool_response": 3}`, `avg_latency_us: 55.2 µs`; Ollama `n_tokens = 13,639` (`13,635` cached, `last_ttft_ms: 800.9 ms`). Minor model behavior note: after the 2nd shell call, `Qwen3.5-4B-Salieri` stopped cleanly at `10` tokens (`truncated = 0`) without printing a final text summary.
  - **Thermal/RAM observation:** default port `8000` thresholds (`soft_ram_free_mib=3072`, `soft_temp_c=82.0`) accurately entered `pressure: "soft"` on this laptop during warm/low-RAM moments, firing `pressure_bypass` as designed.
