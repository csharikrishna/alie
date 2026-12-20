# ALIE v0.9 — Native runtime runbook

Status: experimental lab. The original and supplemental ZIPs are sufficient for the observed top-level C++ build. Source commit labels are supplied manifest claims, not independently authenticated Git history. No production enablement is authorized. This document supersedes earlier native-build status reports.

## Architecture ownership

ZCode owns repository tools and agent execution. ALIE handles bounded admission, model/runtime identity, context counting, stream verification, safety and qualification. llama-swap owns model loading, eviction and normal process lifecycle. Native runtime processes own inference, tensor placement, KV and expert caches. A Windows Job Object provides outer containment, not a second scheduler. One resident inference process and one generation lease. A mixed runtime plan retains the exact same llama-swap executable and manifest; executable binding changes only after the manager-only process topology is proven. No engine fallback or generation replay.

## Restore and build from supplied archives

Install Python 3.11+, MSVC/CMake/CUDA for the Windows lab, and Go satisfying the pinned go.mod (1.27.3). Use native developer PowerShell from this project directory. Review upstream source/licenses before executing builds. The build wrapper expects an existing `.venv`.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[test,windows,download]'
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m alie.cli m6-restore --archive .\ALIE_Upstreams_20261213_133408_lightweight.zip --supplement .\ALIE_Core_Missing_Files.zip --destination .\restored-source --snapshot llama.cpp-pinned --snapshot llama.cpp-current --snapshot llama-swap-pinned --snapshot Betelgeuse --snapshot tandem.cpp --report .\state\restored.json
.\scripts\build-restored.ps1 -SourceRoot .\restored-source -Work .\state\pinned-cuda -Candidate llama.cpp-pinned -Backend cuda -ReviewedUpstream
.\scripts\build-restored.ps1 -SourceRoot .\restored-source -Work .\state\swap-build -Candidate llama-swap-pinned -Backend cpu -ReviewedUpstream
```

Keep the source archive and restored tree immutable. Each build uses a fresh, separate workspace, validates the restored source hash, copies the source, rechecks it and records logs and build receipts. A build receipt does not approve deployment. The Go build disables automatic toolchain upgrades and uses the local module cache by default. `-AllowGoDownload` permits Go dependency retrieval explicitly if the cache is missing, after obtaining a compatible toolchain. Headless Go build requires no UI embedding tags. Do not reduce the required Go version to force compilation. The C++ candidate builder uses CPU mode on Linux or CUDA SM86 on native Windows; it does not build every possible optional backend. `ggml/ggml.pc.in` is still missing for standalone packaging, not observed to block the top-level pinned server build.

## Native CPU evidence

The pre-existing isolated pinned Linux build directory was resumed with `cmake --build ... --target llama-server -j 2`; it completed exit 0. This was a separate build from the new configure-only receipts. `test-llama-archs` was built and run with `-a '^llama$' -s 42 -o <fixture-dir>` and `-a '^qwen4exp$' -s 42 -o <fixture-dir>`. The generated models have random weights and no quality relevance. A direct loopback CPU server was started with a private test key, one slot, small context and no GPU layers. The Qwen4 test used the restored `models/templates/Qwen4-35B-A3B.jinja`. HTTP health, alias, native input token count, generation usage, SSE validation, idle state and historical JSON tool argument conversion were checked. The reports and native logs are in `audit/native-v09`. No native llama-swap, CUDA or full model execution was performed. The server reports unknown Git commit because the supplied trees omit Git metadata.

## Candidate sequence and acceptance

1. Build the pinned worker baseline and swap on the desktop. Verify binary/DLL inventories and model revisions. Follow `M1_M2_M3_LIVE_LAB.md` and `M4_MULTI_AGENT.md` with regenerated recipe profiles; the prior recipe hashes are obsolete.
2. Obtain real Windows resource traces, WDDM process-local budget and shared GPU memory evidence; verify containment and cancellation. Global NVML is not WDDM. Qualify 8K then populated 16K. The additional 32K lab tier is for investigating client compaction compatibility; it is not guaranteed to fit.
3. Compare the same Qwen4 artifact in pinned llama.cpp versus current llama.cpp (native direct-I/O override only in the supported current revision). Use `runtime_bundle` when entire recipes differ and `runtime` only for a controlled same-settings engine comparison. Run identical prompts, tools, output budgets, fixtures, and measured telemetry. No promotion without paired engineering task evidence.
4. Betelgeuse is an experimental `bel-server` executable, not llama-server. Its recipe uses the supplied legacy Qwen4 IQ4_XS placement, explicit PLE shard, lazy mode and expert cache. tandem.cpp has a separate constrained recipe, not a claimed Windows SSD direct-I/O implementation. Both are only configured on Linux so far; verify all arguments against the compiled native binaries and test actual loading before integration. No source transplant or unsupported speculative decode/BasinKV switches.
5. Verify model switches in a mixed runtime plan. Keep the exact shared llama-swap executable/manifest, exact model artifacts and a single lease. Exercise failed unload, cold pressure, wrong executable, and cancellation. Run worker/architect benchmarks, ZCode compatibility and real code tasks, then eight-hour soak, security, physical install/rollback. Do not expose the lab API publicly.

`m6-context-probe` uses a JSON fixture with schema=1, alias, context (8192/16384/32768), max_tokens, target_input_tokens, messages and exact expected_text; pass the live plan ID and host hash and `--isolated-lab`. The measured prompt usage, expected output and service identity are checked, not just an advertised context length. This is supplementary evidence, not a substitute for continuous physical memory traces.

## Stop conditions

Any uncertain runtime identity, cleanup or resource state remains fail-closed. Ordinary context overflow can be rejected without quarantining only after native idle/residency and admission checks. Production activation remains disabled until physical qualification passes. No upstream model weights, native executables or third-party source are redistributed here.
