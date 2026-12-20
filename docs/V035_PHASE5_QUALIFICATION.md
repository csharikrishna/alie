# ALIE v0.3.5 — Final Phase 5 performance qualification guide

This is a frozen **software testing checkpoint** for the current five-phase performance program. It is not production approval, a completed hardware qualification, or a claim of full original specification acceptance. No physical GTX 1650 or RTX 3060 was available during development. Use a fresh short private Windows installation directory. Prior v0.3.x source archives and test contracts are preserved. A single short-message recall ranking refinement was made after profiling a regression; the relevance and integrity contracts are unchanged.

## 1. Verify source and run the software suite

Verify the downloaded ZIP with `Get-FileHash -Algorithm SHA256`. Compare with the independently provided archive checksum. Extract to a clean source folder; retain the independent manifest ID separately. In a reviewed Python environment with test, document and optional supply-chain dependencies prepared, run from the extracted root:

```powershell
& $py -B -m alie.cli version
& $py -B -m alie.cli verify-release --source . --manifest .\release.manifest.json --expected $releaseId
& $py -B -m alie.test_runner
```

For native vector tests, set `ALIE_TEST_VEC_EXTENSION` to an independently reviewed ABI-compatible local sqlite-vec extension. Do not reuse a Linux `.so` on Windows. See `alie.knowledge_native --help` and the native source guide for building supported native artifacts. Optional dependency skips are not evidence of qualification. Do not generate `.pyc` files in clean release directories before strict verification.

## 2. Reproduce the consolidated software comparison

Both v0.2.0 and v0.3.5 must be independently reviewed and extracted into distinct clean directories. Use the same interpreter, installed dependencies, native extension, and physical host for both runs. Run the harness from the **reviewed v0.3.5 source**; never execute an untrusted source package merely because its own self-reported checksums match. Use the published manifest IDs and the independently verified extension SHA-256.

```powershell
& $py -B -m alie.phase5_compare `
    --baseline D:\Sources\alie-v0.2.0 --baseline-id $baselineId `
    --candidate D:\Sources\alie-v0.3.5 --candidate-id $releaseId `
    --extension $vecPath --extension-sha $vecHash `
    --out D:\ALIE-035-evidence\paired-software.json --reviewed-sources
```

This executes a fixed inventory of disposable synthetic workloads. It uses the same external driver in two isolated Python interpreters, verifies both trees and extension before and after execution, records raw repeated wall and CPU measurements and only compares canonical-equivalent outputs. It tests archive processing at 100/1,000/10,000 records, recall at 100/1,000/10,000 messages, citations at 1,000/10,000/40,000 lines, request normalization at 1/200 KB, 16/64-agent workflows, 100/1,000-document lexical and hybrid retrieval, actual SQLite backup/restore, controlled gateway text/tool behavior, and fresh CLI startup. Hybrid retrieval uses deterministic synthetic vectors and real sqlite-vec, not neural model quality. The 30 gateway requests use reviewed native protocol fixtures and the same test source; no actual model. Process RSS and tracemalloc are different measurement classes. Tests/benchmarks do not use live user databases. No performance threshold tied to noisy shared-runner wall time. Raw results are the basis for any speedup claim. The execution inventory digest excludes audit/docs only, permitting later packaging of evidence without a circular digest; the complete release manifest is still verified. If the harness exits nonzero, do not treat an incomplete comparison as successful.

## 3. First real GTX 1650 test

Use the detailed Phase 2 guide (`docs/V032_PHASE2_HARDWARE.md`) and Phase 1 guide (`docs/V031_PHASE1_PROFILING.md`). The experimental UltraLight model is the existing pinned Qwen2.5-Coder 1.5B Instruct Q4_K_M (1,117,320,768 bytes). Initial context 2048, one generation, architect off. Use native Windows x64 with a compatible Turing SM75 driver/toolkit and 16GB-class RAM. No native binary/model weights bundled. RTX 3060 users retain the existing Minimal path with its original model and context. Do not substitute models or CUDA builds. Do not claim speedup from comparing unequal models.

```powershell
$work = 'D:\ALIE-035-light'
$reports = 'D:\ALIE-035-evidence'
New-Item -ItemType Directory -Path $reports -ErrorAction Stop
nvidia-smi --query-gpu=name,memory.total,memory.free,compute_cap,driver_version --format=csv
.\Install-ALIE.ps1 -Profile UltraLight -InstallToolchains -ReviewedUpstream -Work $work
$py = Join-Path $work 'venv\Scripts\python.exe'
& $py -B -m alie.cli doctor --work $work --full-hashes
& $py -B -m alie.cli telemetry --path $work
& $py -B -m alie.cli disk-usage --path $work
& $py -B -m alie.cli estimate-memory --model "$work\artifacts\qwen2.5-coder-1.5b-instruct-q4_k_m.gguf" --context 2048 --tensor-inventory --gpu-layers 16
```

Only include `-InstallToolchains` with explicit prerequisite installation authorization. Stop on any failed diagnostic. Theoretical memory estimates **do not authorize inference**. Independently review actual incremental cold/warm/decode RAM, dedicated VRAM and commit ceilings, maintain existing reserves and preserve WDDM as unknown when unsupported. The current software cannot discover safe resource ceilings automatically. If reviewed ceilings are unavailable, stop after diagnostics and review the evidence. Do not fill `peaks.json` with invented values or zero WDDM claims. Only after review:

```powershell
.\Start-ALIE.ps1 -Work $work -Peaks "$reports\peaks.json" -Context 2048 -ReviewedBudgets
```

Use an explicitly reviewed immutable profile/settings instead if already calibrated. The managed gateway must be healthy and authenticated. Keep its key private; do not include it in report files or shell arguments.

## 4. New integrated profiled qualification command

Run in a separate console from the source root while the managed runtime is running. The new command verifies lifecycle PID/creation time/run ID and actual loopback gateway listener ownership. It never starts a model itself, changes admission limits, promotes qualification, stops a runtime or executes tools outside the existing synthetic qualification contract. The existing desktop suite initiates controlled synthetic inference requests. The diagnostic sampler records resource observations before/after and periodically during those workloads, with stage labels when available. It records global NVIDIA VRAM, process memory, CPU/disk counters, and optional per-process Windows GPU counters. Reports are separate from live installation state. A short stage may not be sampled; unobserved stages are listed. Sampling is bounded to 600 observations, 12,000 process rows and 12,000 GPU counter rows, interval 1–300 seconds (at least 6 seconds with Windows counters). Missing counters and sample gaps are not zero usage or physical proof. No continuous model-allocation trace or WDDM budget inference.

```powershell
& $py -B -m alie.phase5_qualify collect --work $work --out "$reports\profiled-smoke" --release-id $releaseId --smoke --interval 6 --process-gpu --isolated-lab
```

This prompts for the private key (or uses the existing `ALIE_LAB_KEY` environment variable). The smoke suite is two text and two tool-protocol requests, not full acceptance. Verify the new manifest using the independently retained returned digest:

```powershell
& $py -B -m alie.phase5_qualify verify --root "$reports\profiled-smoke" --expected $smokeManifestId
```

After the smoke and independent resource/quality review, run separate fresh report directories for normal collection and extended tests. Omit `--process-gpu` if Windows process counters are unavailable; unsupported metrics stay explicitly unavailable. `--no-gpu` is diagnostic only, not GPU qualification. Keep all raw evidence private.

```powershell
& $py -B -m alie.phase5_qualify collect --work $work --out "$reports\profiled-preliminary" --release-id $releaseId --interval 10 --isolated-lab
& $py -B -m alie.engineering_eval --isolated-lab --report "$reports\reasoning.json" --release-id $releaseId
# Run separately, only after reviewing the preceding report:
& $py -B -m alie.phase5_qualify collect --work $work --out "$reports\profiled-30min" --release-id $releaseId --soak-seconds 1800 --interval 15 --isolated-lab
& $py -B -m alie.phase5_qualify collect --work $work --out "$reports\profiled-8h" --release-id $releaseId --soak-seconds 28800 --interval 90 --isolated-lab
& $py -B -m alie.phase5_qualify collect --work $work --out "$reports\profiled-24h" --release-id $releaseId --soak-seconds 86400 --interval 180 --isolated-lab
```

Intervals are coarse for long runs and may miss transient peaks; retain separate high-frequency native logs and workload-specific Phase 1 observations. The sampler requires a live managed controller with an inspectable loopback listener. Unavailable ownership checks fail closed. A cap, sampling error, changed controller, or failed desktop collection prevents a complete profiled report. Even a completed profiled collection is not a complete resource census or hardware qualification. Verify every report with its retained digest. Passing desktop protocol tests do not establish real tool use, autonomous task success or production readiness.

## 5. Shutdown, restart, physical acceptance

Use the existing cooperative `alie stop --work ...` lifecycle operation and confirm controller exit and native containment independently. Do not assume that a closed gateway proves VRAM release. Record a new post-shutdown host snapshot and compare global observations under comparable background conditions. On an independently reviewed stopped installation, run restart qualification (one cycle first, then 20 separately) with the same measured budgets and same context. See `docs/V020_HARDWARE_TESTING.md` and `docs/V032_PHASE2_HARDWARE.md` for the complete procedures. Run optional knowledge, research, embedding, populated-context, and ZCode/MCP tests independently after minimal worker qualification. Keep single-generation and all existing permissions and uncertainty restrictions.

There is no automatically authorized production activation. Hardware-specific latency/VRAM/RAM and quality results, native WDDM admission, automatic resource ceiling discovery, CPU-only ALIE deployment, full installed upgrade/rollback, Windows OS isolation, representative semantic retrieval/negative abstention, native prefix reuse and autonomous engineering workloads remain open. Use actual findings to justify any subsequent revision; do not restart feature development merely to change version numbers.
