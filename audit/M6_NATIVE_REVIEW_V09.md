# M6 native integration audit — v0.9.0

## Evidence obtained

- Existing v0.8.1 reconstruction restored 2,016 source files; no new source archive required for the observed baseline server build.
- New verified offline builder configured pinned llama.cpp, current llama.cpp, Betelgeuse and tandem.cpp, on separate Linux CPU workspaces. See per-candidate receipts.
- Separate resumed native build of pinned llama-server reached 100%, exit 0. Binary SHA-256 `4cc2adc04efcbe2424ce5c2495f86bc2a8b204be78607c346c5824b4d2194ac3`. This is a local Linux CPU binary with stripped Git identity, not a release binary or Windows CUDA build.
- Two real direct CPU inference tests with upstream-generated random-weight Llama and Qwen4exp fixtures: native input counts 11 and 25, respectively; both matched nonstream/stream prompt usage, with 8 generated tokens. Native Qwen4 historical tool-call argument string conversion produced a valid rendered count of 190. No semantic tool-call accuracy claimed; Qwen4 fixture generated reasoning, not normal answer text. CPU timings in reports are test-fixture diagnostics only.
- 257 regression tests passed, 1 Windows-only test skipped (31.17s); includes existing simulated HTTP integrations and new mixed-runtime binding and native build recipe contract tests. Separate CPU smoke tests above are not part of the 257 count.

## Changes and rationale

- Offline build uses isolated reviewed source, exact supplied hash/commit label, explicit toolchains, receipts and artifact inventory. No Git dependency or implicit Go download. Headless llama-swap Go source supports no UI embed; compilation remains blocked by Go 1.23.2 versus go.mod 1.27.3.
- Context overflow formerly poisoned an otherwise healthy service; now reject with HTTP 400 / stream error after proving residency and idle state. Unknown state remains quarantined. Waiting queue wakes on events with bounded fallback; read-only ledger lookups no longer acquire write transactions. No measured production speedup claimed.
- Source-specific Qwen PLE shard recipe, current native direct I/O capability, Betelgeuse bel-server and tandem candidate recipes. Different worker/architect executables require a common exact manager and verified binding under the single lease. Only software doubles have exercised the complete dual-runtime lifecycle.
- 32K lab context tier and actual usage/expected-output probe. No fake context advertisement. Paired ranking separates controlled single-axis tests from whole-runtime bundle comparisons.
- Native source converts OpenAI string arguments into structured template values. Tested historical tool-call conversion using random Qwen4 fixture. Actual generated structured calls on the trained model still require validation.
- No CUDA kernels copied from other forks. No additional scheduler. No source-merging license obligations assumed; review each engine's licensing before distributing it. No unsupported optimization promoted.

## Gate disposition

| Gate | Status |
|---|---|
| Supplied snapshot reconstruction and integrity | Pass (content hashes, not authenticated Git history) |
| Four C++ top-level configure steps | Pass Linux CPU |
| Pinned full server compilation | Pass Linux CPU |
| Pinned direct native API / Qwen template smoke | Pass synthetic CPU fixtures |
| Full current llama.cpp / Betelgeuse / tandem builds | Pending; configure only |
| Native llama-swap build and actual end-to-end lifecycle | Blocked: Go version and module acquisition |
| Windows MSVC/CUDA build, Job Object and WDDM shared-memory telemetry | Pending physical desktop; WDDM enforcement incomplete |
| Actual Ornith/Qwen4 downloads and inference | Pending actual weights and GPU |
| Physical mixed runtime transitions, cancellation and rollback | Pending |
| Populated 16K/32K, ZCode compaction and agent workflow | Pending |
| Paired real engineering quality, optimized recipes and speed comparisons | Pending |
| Eight-hour physical soak and release acceptance | Pending |

Do not describe this as production-qualified or proven best-in-class. The next meaningful evidence comes from a native Windows build and real desktop trials, not additional simulated architecture. No additional user source upload is needed immediately; required toolchains, verified model weights and access to the target hardware remain separate.
