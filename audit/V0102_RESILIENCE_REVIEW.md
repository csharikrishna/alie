# ALIE v0.10.2 — Resilience and failure-boundary review

**Disposition: lab installation candidate, not production approved.** This is a targeted code and execution review of the actual v0.10.1 archive. Native inference remains delegated to the supplied llama.cpp source; llama-swap is the intended lifecycle owner; no inference kernels or duplicate agent frameworks added.

## Defects reproduced and closed

| Boundary | Original failure | Corrected behavior / evidence |
|---|---|---|
| HTTP response lifetime | Completed tasks release capacity even while a client blocks response delivery | Eight full HTTP scopes (body through delivery), independent execution-task limit. A ninth client is rejected without dispatch; capacity returns after drain. |
| Downstream write | Unbounded blocked ASGI send after successful generation | 15-second send limit, total request deadline derived from queue and generation limits. Cancel still-active execution; do not quarantine a fully reconciled request merely because delivery failed. No automatic replay. |
| Watchdog cancellation | Guard waits for cancellation-resistant operation before containment starts | Immediate in-memory fault latch and containment attempt, even while operation unwinds. Subsequent health/generation rejected; active lease quarantined on reconciliation. This does not guarantee that a pathological operation or native stop returns. |
| Artifact identity | Internal symlink accepted as verified named artifact | Reject links and Windows reparse-point attributes at checked path components. Static checks assume private, operator-owned roots; not protection against concurrent privileged file replacement. |
| Windows filename aliases | CONIN$, CONOUT$ and device stems with spaces before extension allowed | Reject portable device aliases before writes. |
| Bootstrap failure | A failed toolchain/dependency update can leave an older usable receipt | `bootstrap.pending` created under setup lock before updates, removed only after successful setup; worker launch blocks on leftover marker. Rerun setup, do not bypass. |
| Ledger growth | Active-queue queries scan all historical requests | Partial index on active queued rows, verified with SQLite query plan and 10,000 terminal records. No latency or throughput benchmark claim; audit history still grows and requires an eventual retention policy. |
| Upstream HTTP response | Automatic decompression before body limit | Request identity encoding, reject encoded private responses, consume raw bytes; preserve low-latency SSE delivery. |
| SSE parser | Repeatedly scan/copy growing fragments and unlimited tiny-line floods within byte limit | Byte-line parser, incremental bounded buffer, UTF-8 validation, byte/frame/line caps. Native fixture streams re-fragmented at every byte boundary and validated. |
| Queued cancellation storage failure | Cancellation error could be swallowed before lease acquisition | Independent fail-closed latch on SQLite error. |
| Test orchestration | Multiple modules share interpreters and inherited external plugins; stalls difficult to isolate | One bounded subprocess per module, no external plugin autoload/inherited pytest options, diagnostic stack dumps. Does not establish root cause of previous stalls. |

## Verification

The 12 new targeted fault witnesses were executed against the untouched v0.10.1 code from the ZIP: all 12 failed, including the ninth-client dispatch and the watchdog health/abort race. The same witnesses passed on v0.10.2. This is regression evidence, not proof of complete coverage. Logs: `v0102-original-faults.txt` and `v0102-regression.txt`.

The final code was tested in three independent batches (200 pure/build/restore cases, 45 protocol/fault cases, 51 socket/lifecycle cases and one Windows-only skip). The earlier attempt to run the new per-module runner end-to-end was interrupted by the local tool execution window; its early modules completed. The remaining modules were separately verified; the new wrapper itself remains to be run end-to-end on Windows. No claim that the original intermittent stall was diagnosed.

The existing compiled pinned native Linux llama-server was rerun with the previously generated Llama and Qwen4exp random-weight GGUF fixtures. Direct authenticated HTTP inference, input-token parity, complete SSE, byte-by-byte UTF-8 fragmentation and post-generation idle were observed. See `v0102-native-sse.json`. This did not exercise real llama-swap or the production model weights. No CUDA or inference quality claims.

## Operating rules and remaining risks

- Keep Windows host, work directory, release artifacts and API credentials private. Loopback lab only. Do not bypass artifact checks, resource budgets, pending marker or quarantine. No auto-replay of uncertain requests.
- Setup installs vendor dependencies and source-built runtimes; requires native Windows, driver, sufficient free space, and network for packages/models. Windows PowerShell/WinGet, Go build and CUDA DLL closure still require actual execution. Candidate toolchain/package pins are not an independently authenticated reproducible build image.
- Physical WDDM process-specific budget and shared GPU spill telemetry remain incomplete. Global memory telemetry cannot substitute. Native driver hangs, watchdog/OS stalls, Job Object containment, crash restart, disk-full behavior and actual process eviction require physical fault injection. The watchdog remains in-process; no hard real-time guarantee.
- 9B/35B weights, mixed-runtime configuration, context tiers, actual ZCode tool schemas/compaction, LAN transport, real agent coding quality and eight-hour physical soak are unqualified. The architect download does not grant activation. Measure against a stock upstream baseline before claiming performance or best-in-class quality.
- Artifact checks are static and do not provide authentication of upstream publisher or full protection from a malicious local writer. No line-by-line audit or perfect security claim. Release-store selection is offline source rollback, not live runtime rollback.
