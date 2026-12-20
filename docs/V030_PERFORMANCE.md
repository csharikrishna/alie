# ALIE 0.3.0 — experimental low-VRAM and performance checkpoint

This is a software-verified development checkpoint, **not qualified on a physical GPU**. Use a fresh private source and Work directory, not an in-place migration from 0.2.0. The original RTX 3060 path remains the default. Read the earlier installation and hardware qualification guides for security and recovery; where they say only RTX 3060 is supported, the new explicit experimental SM75 path below supersedes that limitation. No production gates are waived.

## 1. GTX 1650 test procedure (Windows x64)

The UltraLight profile selects Qwen2.5-Coder 1.5B Instruct Q4_K_M (1,117,320,768 bytes), exact pinned Hugging Face revision and SHA-256; metadata must be reverified by the downloader before any transfer. Use a compatible native Windows NVIDIA driver, working `nvidia-smi` including compute_cap, SM75/Turing CUDA compiler and 16 GB-class RAM. A compatible GPU must expose at least 3584 MiB total and be unambiguous. No architect or legacy SM86 prebuilt bundle. No CUDA compiler version was tested in this environment. The current installer uses a Python 3.12 x64 venv. Install native toolchains only with authorization and check vendor compatibility before accepting installer prompts. Allow generous SSD space for toolchains, model, build intermediates and interrupted attempts. All examples below use a new short local path; change D: if required.

```powershell
$work = 'D:\ALIE-030-light'
$reports = 'D:\ALIE-030-evidence'
New-Item -ItemType Directory -Path $reports -ErrorAction Stop
nvidia-smi --query-gpu=name,memory.total,memory.free,compute_cap,driver_version --format=csv
.\Install-ALIE.ps1 -Profile UltraLight -InstallToolchains -ReviewedUpstream -Work $work
$py = Join-Path $work 'venv\Scripts\python.exe'
& $py -B -m alie.cli doctor --work $work --full-hashes
& $py -B -m alie.cli telemetry --path $work
& $py -B -m alie.cli disk-usage --path $work
& $py -B -m alie.cli estimate-memory --model "$work\artifacts\qwen2.5-coder-1.5b-instruct-q4_k_m.gguf" --context 2048
```

If the native toolchains are prepared, omit `-InstallToolchains`. No native build or model weights are supplied. The separate read-only `setup-plan --work ... --worker-model qwen-coder-1.5b` command can be used from an existing ALIE Python environment before installing. Stop on a failed artifact check, unsupported hardware, interrupted bootstrap or native precheck. Keep all receipts; do not edit pins or skip gates. The offline flag still requires prepared dependencies and verified local weights. A real model download is not authorized by the release itself.

## 2. Reviewed first inference

Do not create guessed peaks. `config/peaks.template.json` is deliberately incomplete. See `INSTALL.md` and `V020_HARDWARE_TESTING.md` for the review procedure. The 1 GiB dedicated VRAM, 2 GiB RAM and 2 GiB commit reserves remain in force. Review cold/warm/decode incremental ceilings in bytes and ensure observed headroom. If you cannot establish defensible values, stop after the diagnostics and return them for review. The estimate command gives theoretical KV payload, not a complete peak or an admission grant. The initial recipe allocates 2K tokens (1K and 4K available), 512 output-token limit, 16 layers offloaded, <=4 CPU threads, batch 128, microbatch 64, f16 KV, Flash Attention auto, one active generation. These are unmeasured starting candidates, not guaranteed optimal or safe on every GTX 1650.

```powershell
.\Start-ALIE.ps1 -Work $work -Peaks "$reports\peaks.json" -Context 2048 -ReviewedBudgets
```

Or use the reviewed immutable profile and its settings. On failure preserve evidence, shut down cooperatively and do not replay uncertain operations. Use the existing local-only gateway and private key. Never share the key. Low-VRAM worker still uses the existing API and six pillars; optional knowledge/research can be operated separately only with their own prepared prerequisites and permissions. UltraLight installation does not install optional model dependencies. The dedicated model is not yet integrated into a combined Knowledge/Research bootstrap profile.

## 3. Measure resource use

Identify the ALIE controller PID from `alie status --work ...` for a managed start (see lifecycle docs); verify the process identity and tree before sampling. In a second console, use the actual PID, not the profiler PID. `resources` with no PID describes only the command's own process. Collect separate labels during idle, model load, short generation, longer generation and shutdown. Sampling may terminate if the root exits; run a new idle host snapshot after shutdown. The default sampling interval is one second and the maximum is 600 observations/12,000 process rows; no permanent service. `--gpu` samples global NVIDIA telemetry; `--process-gpu` is a one-shot optional Windows CIM diagnostic, not a WDDM admission budget. PSS/USS are reported only when supported. RSS sums overlap shared pages. The actual GPU allocation categories for weights, KV and buffers remain null until native attribution is implemented. A sampled peak is not an allocation maximum. CPU percentages represent one-core equivalents over matching consecutive process identities only.

```powershell
$controller = 12345 # replace with the actual verified controller PID
& $py -B -m alie.cli resources --pid $controller --path $work --gpu --samples 60 --interval 1 --label model-load --out "$reports\load-resources.json"
& $py -B -m alie.cli resources --pid $controller --path $work --gpu --process-gpu --label process-gpu --out "$reports\gpu-once.json"
& $py -B -m alie.cli worker-tuning-candidates --logical-cpus 8 --axis gpu_layers --light
```

Calibration remains bounded and operator-reviewed. For context tuning, provide a JSON object mapping each chosen context string to full cold/warm/decode reviewed ceilings, then use `calibration-profiles --context 1024 --context 2048 --output-tokens 512` with the existing required arguments. The calibration runner picks default lightweight settings for these profiles; tuning plans bind reviewed ceilings to exact settings digests. Unsupported Flash/KV tuning is rejected on this path. Actual model eviction and context reallocation are not automatically optimized.

Protocol smoke tests and reasoning tests use existing commands in `V020_HARDWARE_TESTING.md`, with this release's manifest ID. Do not treat a smoke pass as full low-VRAM qualification. The existing populated-context probe and final physical approval policy are still designed around the RTX 3060 tiers; full low-VRAM qualification is not yet implemented.

## 4. Reproduce software comparisons

Use the same interpreter and machine, no other active workloads, clean extracted roots. Run the benchmark script from this release against both roots. It executes reviewed local Python source; do not point it at untrusted code. Outputs must not already exist. Synthetic data does not contain user records. Results include warmup, repeated wall/CPU times, traced Python allocations and output checks; fresh CLI subprocesses also report RSS. For actual GPU inference, use the existing hardware collectors with equivalent model/runtime/settings; 0.2.0 did not admit the GTX 1650, so its physical comparison on that GPU is unsupported.

```powershell
& $py -B alie/performance_eval.py --repo D:\source\alie-v0.2.0 --out "$reports\before.json"
& $py -B alie/performance_eval.py --repo D:\source\alie-v0.3.0 --out "$reports\after.json"
& $py -B -m alie.test_runner
```

See `audit/V030_PERFORMANCE_CHECKPOINT.md` for results, trade-offs, and incomplete requirements. No model downloads or paid APIs are needed for the software benchmarks. The source release is unsigned.
