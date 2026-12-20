# ALIE 0.3.2 — Phase 2 hardware and VRAM revalidation

**Controlled lab only.** This increment freezes the implemented Phase 2 contracts as a reproducible software checkpoint. It does not declare the entire original Phase 2 specification complete. In particular, CPU-only ALIE deployment, general hardware-class compilation, native WDDM budget admission and automatic safe-ceiling discovery are not implemented. Physical GTX 1650 and RTX 3060 measurements are pending. Do not guess ceilings, bypass gates, or treat diagnostic estimates as qualification.

## 1. Hardware and installation

Use the existing `V030_PERFORMANCE.md` installation procedure with a fresh short private Work path. The pinned UltraLight model is Qwen2.5-Coder 1.5B Instruct Q4_K_M, 1,117,320,768-byte artifact. Source revision and SHA-256 remain unchanged. The Windows SM75 build requires a compatible driver/toolkit, at least 3584 MiB device memory and 16GB-class system RAM. RTX 3060 SM86 remains the original route; it is not automatically converted to the lighter model. Unknown or ambiguous hardware is rejected. A `--list-devices` CUDA log alone is insufficient: the installed runtime must enumerate one actual visible CUDA device with consistent total/free MiB. NVIDIA temperature is mandatory for the lightweight path. Physical Windows execution of these contracts is pending.

```powershell
$work = 'D:\ALIE-032-light'
$reports = 'D:\ALIE-032-evidence'
New-Item -ItemType Directory -Path $reports -ErrorAction Stop
nvidia-smi
.\Install-ALIE.ps1 -Profile UltraLight -InstallToolchains -ReviewedUpstream -Work $work
$py = Join-Path $work 'venv\Scripts\python.exe'
& $py -B -m alie.cli hardware-profiles --path $work
& $py -B -m alie.cli doctor --work $work --full-hashes
& $py -B -m alie.cli telemetry --path $work
```

Use `-InstallToolchains` only if you authorize installation. If diagnostics fail, preserve receipts; do not attempt runtime launch. The hardware report is diagnostic-only. No new downloads or runtime engines were added by this checkpoint.

## 2. Estimate weight and context payloads

```powershell
$model = Join-Path $work 'artifacts\qwen2.5-coder-1.5b-instruct-q4_k_m.gguf'
& $py -B -m alie.cli estimate-memory --model $model --context 2048
& $py -B -m alie.cli estimate-memory --model $model --context 2048 --tensor-inventory --gpu-layers 16
```

The existing fast metadata-only path remains the default. Optional inventory reads at most 32,768 tensor descriptors within the 64 MiB GGUF header bound. It calculates quantized payloads from known GGML block layouts, checks alignment, name uniqueness, row dimensions, complete repeating-layer coverage, overlapping spans and truncation. It reads no tensor data. Unsupported encodings fail closed. This does not replace the existing pinned whole-file hash verification. The last-N repeating-layer split is hypothetical; non-layer weights remain unassigned and actual GPU/CPU placement, compute buffers, CUDA context, mapped pages, padding and WDDM headroom remain unknown. Never construct a peak budget from this diagnostic alone.

## 3. Context calibration and reviewed selection

Prepare `context-ceilings.json` only from independently reviewed physical incremental cold/warm/decode budgets. The keys are context sizes as strings, each value follows `config/peaks.template.json` with reviewed integer bytes. Default UltraLight keys are `1024`, `2048`, `4096`, output limit 512; original defaults are `8192`, `16384`, output limit 1024. Explicit invalid values are rejected rather than clamped. WDDM data is still not measured by global telemetry. Existing lab-only reserves (1 GiB VRAM, 2 GiB RAM, 2 GiB commit) remain authoritative. Stop if reviewable budgets are unavailable.

```powershell
& $py -B -m alie.cli calibration-profiles --work $work --ceilings "$reports\context-ceilings.json" --out "$reports\profiles.json" --reviewed-budgets
```

For fewer tiers, explicitly provide repeated `--context` flags and corresponding ceilings. The original route requires an 8K baseline. Use the returned baseline ID to run the existing bounded calibration command after stopping other ALIE work. Do not run the following with unreviewed ceilings.

```powershell
& $py -B -m alie.cli calibrate --work $work --profiles "$reports\profiles.json" --baseline <REVIEWED_BASELINE_ID> --out "$reports\context-trials" --reviewed-budgets --isolated-lab
```

PowerShell placeholder `<REVIEWED_BASELINE_ID>` must be replaced with the actual SHA-256 baseline from the plan output. Each trial is supervised and advisory, not a full qualification.

To choose a *cold-start* candidate for a known workload, supply its full native rendered input-token count (including tools and instructions) and desired output reserve. The example values below are illustrative inputs, not measured model usage.

```powershell
& $py -B -m alie.cli select-context --work $work --profiles "$reports\profiles.json" --input-tokens 1400 --output-tokens 256 --overhead-tokens 64 --reviewed-budgets
```

Profiles are re-bound to the exact model/runtime/host/settings identity and checked against fresh global headroom; all phase ceilings must be positive for RAM/VRAM/commit. The recommendation is the smallest compatible reviewed context, then lower reviewed VRAM and RAM cold ceilings, with deterministic tie-break. The result includes the reviewed record and settings. Use the existing explicit start path with that record if separately reviewed. There is no live context resizing, native tokenization performed by the advisor, automatic activation, or WDDM qualification. The gateway still measures native tokens before dispatch.

## 4. Iterative tuning

```powershell
& $py -B -m alie.cli worker-tuning-candidates --logical-cpus 8 --axis gpu_layers --light
# After a separately reviewed completed round, use its exact settings as anchor:
& $py -B -m alie.cli worker-tuning-candidates --logical-cpus 8 --axis threads --light --anchor "$reports\round-1\recommended.worker-settings.json"
```

Use actual host logical CPUs, not the example 8. Prepare fresh reviewed ceilings keyed by each returned recipe ID. The next plan takes the same anchor, selected context and output. Incompatible combinations are pruned. Low-memory KV and Flash remain f16 and auto until their alternatives are independently qualified. This is coordinate-style search over separately reviewed rounds; no autonomous search controller or quality equivalence is claimed. Each plan remains bounded, one axis, one active generation, and fail closed on any uncertain trial. The original worker tuning context remains 8192.

```powershell
& $py -B -m alie.cli worker-tuning-plan --work $work --axis threads --anchor "$reports\round-1\recommended.worker-settings.json" --context 2048 --output-tokens 256 --ceilings "$reports\thread-ceilings.json" --out "$reports\thread-plan.json" --reviewed-budgets
```

Use `calibrate` with this plan and its baseline ID. Successful calibration writes a recommended profile/settings; no automatic activation.

## 5. Startup and residency

```powershell
.\Start-ALIE.ps1 -Work $work -Peaks "$reports\peaks.json" -ReviewedBudgets
```

Omitting Context now uses 2048 for UltraLight and 8192 for the original route. Reviewed profile startup uses the record's context. Explicit unsupported contexts remain rejected. The Python managed CLI and restart harness follow the same omission semantics. The script update is source-reviewed, not PowerShell-executed here.

The light worker retains its model while warm. If a fresh warm admission check fails solely because of insufficient incremental headroom, one bounded unload attempt is possible **inside the existing durable request lease and shared resource lock**. It first rechecks the base reserve; it requires the owned native process to have disappeared, only the swap manager to remain, and a new cold admission check. Unknown/stale telemetry, reserve breach, failed eviction or unsafe cold headroom fail closed. It does not retry inference, unload during generation, aggressively evict when idle or establish physical GPU release from a port check. The authenticated health response exposes a pressure-eviction count and reviewed context limits. `context_probe` now accepts light worker 1K/2K/4K fixtures and checks live profile context/output identity. The actual model's ability to follow populated-context or tool fixtures remains unverified.

## 6. Reproducible software evidence

```powershell
& $py -B tests/benchmark_phase2.py --out "$reports\phase2-software.json"
& $py -B -m alie.test_runner
```

The benchmark constructs synthetic descriptor files, never a usable model. It records metadata-only vs optional inventory latency, peak traced Python allocations and context selection costs on bounded candidate sets. Physical performance must be collected using the unchanged Phase 1 profiler guide, with matching models/settings/hardware. No GPU weights, native CUDA performance or physical leak measurements are claimed.
