# v0.5 — M1–M3 supervised integration lab

## Scope and non-negotiable gates

This tranche adds an executable HTTP integration path, not a production certification. The actual upstream Windows binaries, source build, CUDA driver, RTX 3060, model weights and per-process WDDM budgets are unavailable in the development container. The two upstream endpoints are exercised through real local TCP test doubles. No remote repository has been changed. One lab profile is active per process; model changes require a stopped, reconciled lab and a new trial directory. M4 is not started.

**Do not expose the lab to ZCode, WSL2, LAN, or the internet yet.** Only trusted local synthetic fixtures. The private key is stored in a local file under the trial directory: use a directory whose inherited Windows ACL permits only the operator and required system accounts. This release does not automatically configure ACLs, firewall rules, or a Windows service. The actual runtime route/credential forwarding, child containment, shutdown and WDDM must pass target-host tests first.

## What changed

- M1: revision-specific Hugging Face pointer verification and optional download, strict hash verification after download, optional pinned source build script, preserved stock baseline probes. Runtime executable folders must have all their EXE/DLL files included in the reviewed manifest.
- M2: lab API with explicit client key, closed route surface, one SQLite lease, native token count, validated streaming, native idle check, independent watchdog, cancellation quarantine and a Windows job wrapper. `llama-swap` still owns normal model lifecycle. The job wrapper supervises the entire service tree on failure, not individual model lifecycle. The controller never executes tools.
- M3: executable configuration recipes for the pinned llama.cpp worker and three reviewed architect candidates. Native MoE cache/CPU share and KV precision parameters can be varied in separate trials. Unsupported direct-I/O, lazy loading or speculative settings fail closed. The existing comparison/evidence tools remain advisory.
- Hardening: reject malformed Unicode and deep JSON, disallow regex-based tool schema constructs in the MVP, reject conflicting usage records, enforce actual usage parity when present and enforce required/named tool selection.

## Endpoint wiring

| Caller | Endpoint | Purpose |
|---|---|---|
| Lab client | `127.0.0.1:8090/health` | Authenticated ledger status, not hardware readiness certification |
| Lab client | `127.0.0.1:8090/v1/models` | Single trial alias |
| Lab client | `127.0.0.1:8090/v1/chat/completions` | Validated JSON/SSE; no other upstream route forwarding |
| ALIE | `127.0.0.1:8091/upstream/{alias}/v1/chat/completions/input_tokens` | Model-routed preparation and native count; candidate seam |
| ALIE | `127.0.0.1:8091/v1/chat/completions` | Normal stock swap generation |
| ALIE | `127.0.0.1:8101/health`, `/v1/models`, `/slots` | Direct readiness, model identity and idle observation; never direct generation |

ALIE checks listener ownership against the outer Windows job and expected executable. Native API authentication is checked during preparation. A failed request with active lease quarantines the ledger, terminates the service tree, and requires operator reconciliation; no retry or hidden fallback. The runtime retains a warm model only after confirmed successful generation. Streamed text can be delivered incrementally; tool-call and terminal chunks are withheld until complete schema/usage/idle checks and ledger reconciliation. This trades some tool-stream latency for correctness. A client disconnect after output begins is not replayed.

The job is created with kill-on-close; the swap process is started suspended, assigned and verified before resume. A named Global mutex coordinates cooperating ALIE processes on the host. This is not an isolation boundary against malicious local processes, other inference managers, or an administrator. Native Windows nested-job behavior must be tested; failure is a lab stop, not a workaround.

## Target machine runbook

### 1. Acquire and verify software

Extract the zip into an ordinary private local folder. Use native Windows PowerShell, Python 3.11+, Git. Run `scripts/prepare-v05.ps1`. It installs the project and test extras, tests Windows job containment, reports the GPU and fetches the exact candidate source revisions. A failed source check is a stop. Review the pinned sources, licenses and binary provenance. If building yourself, review `scripts/build-reviewed.ps1` and prerequisites, then run with `-ReviewedUpstream`. This build script is unexecuted in the container. A successful build is not qualification. Retain stock runtime tests, verify CUDA libraries, and include every runtime executable and DLL in a copy of `config/trial.manifest.example.json`. A self-generated hash proves local integrity, not publisher provenance.

### 2. Get the worker

```powershell
$py = '.venv\Scripts\python.exe'
& $py -m alie.cli fetch-model --candidate worker --root C:/ALIE/artifacts
& $py -m alie.cli fetch-model --candidate worker --root C:/ALIE/artifacts --download
& $py -m alie.cli doctor
```

The first call is metadata-only; the second downloads the exact revision only after pointer validation. If metadata or hash differs, stop and research; do not edit the expected hash to make it pass. Save verified runtime and swap binaries in dedicated directories under the artifact root. Make a private manifest with actual relative paths, bytes and SHA256. Do not populate placeholders with unverified assumptions.

### 3. Create the exact lab profile

```powershell
& $py -m alie.cli lab-host --gpu GPU-YOUR-UUID
& $py -m alie.cli lab-profile --manifest C:/ALIE/trial-manifest.json --host-hash HOST_HASH --peaks C:/ALIE/peaks.json --context 8192 --out C:/ALIE/profile.json
```

The peaks record has `cold`, `warm` and `decode` objects, each with integer byte fields `ram`, `vram`, `commit`, `wddm`. These are incremental budgets from reviewed estimates or prior physical measurements, not file sizes and not generated benchmarks. No default zero budget is supplied. Global lab admission enforces the RAM/VRAM/commit fields and reserves. WDDM is deliberately unknown in the physical lab trace; the production governor still fails closed on missing WDDM. `lab-host` fingerprints the actual GPU UUID, driver, OS, CPU and RAM. Use that exact profile. The profile is bound to the artifact manifest, candidate and recipe; no arbitrary command is accepted.

### 4. Launch a single isolated trial

After reviewing ACLs, checking there are no other inference services, verifying headroom and completing source/build review:

```powershell
& $py -m alie.cli serve-lab --root C:/ALIE/artifacts --manifest C:/ALIE/trial-manifest.json --profile C:/ALIE/profile.json --state C:/ALIE/lab-worker-001 --gpu GPU-YOUR-UUID --context 8192 --isolated-lab --reviewed-upstream
```

The command prints a new lab client API key. It binds only loopback. It does not write the client key into the trial manifest. Keep the console and private key files protected. A new state directory is mandatory; never reuse a failed ledger or edit a running config. Stop with Ctrl+C and verify all children exit, ports close and resources return. If startup or generation fails, do not resume by bypassing quarantine.

### 5. Collect real protocol and performance measurements

In another native Windows PowerShell terminal:

```powershell
& $py -m alie.cli lab-bench --alias local-worker --prompts 30 --tools 100 --report C:/ALIE/lab-worker-001/bench.json --isolated-lab
```

The command prompts for the client key and stops at the first failed case. It measures end-to-end wall time and first payload time. It does not call the generated tools or fabricate a coding score. The `global-trace.jsonl` records actual global headroom, temperature and timestamps; WDDM is null, not zero and not inferred. This trace is intentionally not sufficient for the M3 complete resource-evidence gate. Validate direct native token parity, populated 8K/16K context, long sessions, development workload interference, exact process cleanup and actual repository fixtures independently. Run physical failure-injection and confirm no stale/orphan runtime after disconnect/restart.

### 6. Architect experiments

Only after physical worker admission, parity and containment are proven. Use `m3-catalog` and `m3-plan` to produce an 8K baseline settings record. Fetch one candidate at a time with `fetch-model`. Make a manifest using its exact catalog files/source/revision/quantization. Build a fresh profile and run `serve-lab` with `--candidate NAME --settings SETTINGS.json` for each trial; run `lab-bench --alias local-architect`. Never treat a larger file as guaranteed to fit. The stock recipe uses CPU-resident MoE experts, explicit native cache controls and an all-layer GPU request; actual fit remains unknown. Qwen4's large auxiliary shard and the absence of verified direct SSD paging in this tag may make the trial infeasible on 16GB RAM. If the cold budget cannot fit, reject it. Qualify a different pinned runtime in a separate reviewed adapter; do not randomly lower context/precision or weaken reserves. `tandem.cpp` and `RustingStrata` remain qualification candidates, not integrated or compiled here.

## Remaining acceptance gates — do not mark M1/M2/M3 physically done

| Gate | Current state |
|---|---|
| Pinned upstream checkout, licenses, build and dependency provenance | Git DNS blocked here; acquisition/build workflows provided |
| Actual worker 9B CUDA execution | Not run |
| Stock swap preparation route and private key forwarding | Documented API, simulated actual HTTP; native target validation outstanding |
| Windows process tree, named mutex and nested job tests | Implemented, Windows-only test skipped here |
| Global memory, thermal monitoring, cancellation | Implemented; fake telemetry tested, NVML on target pending |
| Per-inference-process WDDM budget, shared memory spill, paging/SSD metrics | Not implemented/qualified; no false global substitution |
| Atomic production switching/rollback across multiple models | Not qualified; lab uses new isolated immutable trial each time |
| Real model/quantization quality, 16K filled context and 30-min M3 trace | Not run |
| Same-checkpoint cross-runtime benchmark and 35B advantage | Advisory evaluator retained; physical evidence required |
| ZCode/WSL2 connectivity, M4 and production 8-hour soak | Out of scope for this tranche |

## Primary upstream references for the new seam

- llama-swap v282: https://github.com/mostlygeek/llama-swap/blob/v282/README.md (model-routed `/upstream/`, lifecycle routes, source build targets).
- llama.cpp v1.1.1: https://github.com/ggml-org/llama.cpp/blob/v1.1.1/tools/server/README.md (native token counting, slots, API keys, MoE flags).
- Native auth source: https://github.com/ggml-org/llama.cpp/blob/v1.1.1/tools/server/server-http.cpp (public health vs protected API endpoints).
- Windows Job Objects: https://learn.microsoft.com/windows/win32/procthread/job-objects
- DXGI budget semantics: https://learn.microsoft.com/en-us/windows/win32/api/dxgi1_4/ns-dxgi1_4-dxgi_query_video_memory_info
