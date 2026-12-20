> **v0.3.0 experimental GTX 1650 path:** Follow [the new low-VRAM guide](V030_PERFORMANCE.md). The original RTX 3060 instructions below remain the default. Physical support is unverified for both paths.

> **v0.15.0.dev5:** See [current Phase 5 operations and qualification guide](PHASE5_OPERATIONS.md) for release verification, stronger backup checks, worker-only review eligibility and the 24-hour collector option. All existing physical safety gates remain in force.

> **v0.13 update:** See [current deployment guide](DEPLOYMENT_V013.md). Historical capability and pending-work statements below refer to earlier releases and are superseded where explicitly described.

# ALIE v0.10 — Windows setup and operating guide

**Release status: installation candidate / isolated lab only.** Native Linux CPU execution of the pinned llama-server was previously verified with small random-weight fixtures. The RTX 3060 Windows setup, actual Ornith model, llama-swap binary, CUDA DLL layout, nested containment, WDDM, ZCode and eight-hour physical soak are not yet validated. This installer does not certify performance or production readiness.

## 1. Quick start (desktop, not laptop or WSL)

Target: Windows x64, RTX 3060 12GB, approximately 16GB physical RAM, current working NVIDIA display driver, SSD with sufficient free space, internet connection to WinGet, PyPI, Go module proxy and Hugging Face. Use your normal user account with a private local directory; vendor toolchain installers may request elevation and a restart. Do not run the inference service as administrator. Review bundled upstream source/licenses before using the review flag. No paid API or cloud inference service is used.

Extract the **complete setup ZIP**. It includes ALIE and `upstream-core.zip` (the two reviewed upstream source trees, without downloaded model weights or compiled executables). Open native PowerShell in the extracted `alie-v0.10` directory:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Setup-ALIE.ps1 -InstallToolchains -ReviewedUpstream
```

The execution-policy option applies only to this process. It does not change your machine policy. The script does not disable security controls, configure firewall rules, expose a port, or silently change the GPU driver. The CUDA vendor installer may present driver-related choices; review its prompts. WinGet is required only if automatic toolchain installation is requested. If already installed, omit `-InstallToolchains` for dependency verification without vendor installations. Choose a short private path on your SSD if disk space/path length is a problem, e.g. `-Work D:\ALIE` (the same `-Work` must be used for every subsequent command). The default is `%LOCALAPPDATA%\ALIE\v0.10`. Ensure inherited ACLs restrict access to your user and trusted system accounts; do not use a public/shared directory.

If a vendor installer requests restart, open a fresh terminal after completing it and run the same command. Failed build attempts are retained for diagnosis; completed builds are rechecked and reused. The script intentionally stops on missing/mismatched source, dependencies, device, artifacts, tests or native checks. Do not edit expected hashes to make a failure pass.

## 2. What the script installs

| Component | Installation source / policy |
|---|---|
| Python 3.12 x64 | Existing compatible interpreter or WinGet `Python.Python.3.12` |
| CMake | Existing or WinGet `Kitware.CMake` |
| Go | Existing >=1.27.3, otherwise WinGet `GoLang.Go` 1.27.3; exact Go modules via upstream go.mod/go.sum |
| MSVC C++ toolchain | VS 2022 x64 workload or WinGet Build Tools; existing incomplete installations may need Visual Studio Installer modification |
| CUDA Toolkit | Existing nvcc or WinGet `Nvidia.CUDA`; the actual compiler and build must work with VS 2022 and SM86; no driver downgrade or automatic compatibility override |
| Python packages | Isolated venv, candidate constraints in `config/python-constraints.txt`; PyPI wheels, pip check and regression suite; complete resolved version list recorded |
| Native inference | Source-built pinned llama.cpp, CUDA SM86, one server executable and its DLLs |
| Model manager | Source-built headless pinned llama-swap, Go dependencies verified against go.sum |
| Worker | Ornith-1.5-9B Q6_K, exact revision, 7,558,901,696 bytes, pinned SHA-256 |

Toolchain versions other than the minimum/explicit Go and Python major/minor are not fully pinned. WinGet resolves the available vendor package, and the build records tool versions. This is not a fully reproducible, hash-locked toolchain image. Windows package pins and the complete setup workflow require the first physical test. Package version constraints are derived from the tested Linux Python 3.13 environment, with candidate Windows pins; Windows Python 3.12 resolution is not yet executed. No npm, Node, Docker, WSL or Git is required for the bundled-core setup. Python, Go and CUDA installers may be large; have additional disk space for their caches and system-drive files.

The work volume must have the requested missing model bytes plus a provisional 12 GiB build reserve. It is not a guarantee that vendor installs or all compile intermediates fit. Plan at least ~25–35 GB free for worker setup after toolchains, more if retaining several failed builds. For the complete 35B IQ4_XS download, allow another ~32 GB. Model bytes are not the same as inference RAM or VRAM.

### Optional architect weights

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Setup-ALIE.ps1 -InstallToolchains -ReviewedUpstream -Architect qwen4-iq4xs
```

Alternatives: `qwen4-iq3xxs` or `ornith35-q4km`. The default intentionally downloads only the worker. The selected architect is downloaded and integrity-checked, not activated. The pinned runtime may not fit it into the 16GB system. Evaluate native current llama.cpp/Betelgeuse/tandem.cpp separately via `docs/M6_NATIVE_RUNTIME_V09.md`. Do not download all large-model candidates merely to complete setup. Re-running with an architect option reuses the verified worker and completed builds.

### Reuse the two original source ZIPs (optional)

For the small code-only package, place the original two ZIPs on disk and pass `-SourceArchive <original-lightweight.zip> -Supplement <missing-files.zip>` to Setup. For the complete package this is unnecessary. The compact pack is generated from the exact restored user-provided core trees and checked against `config/core-pack.json` and `config/upstream-restored.json`. The commit labels are archive provenance, not independently authenticated Git history. Preserve source licenses. `ggml/ggml.pc.in` remains absent for standalone packaging; the top-level pinned server CPU build was successful.

## 3. Setup workflow and receipts

```
Setup-ALIE.ps1 -> prerequisite check / optional WinGet -> isolated venv
 -> pip check -> pytest -> alie.install setup
 -> target GPU + storage check -> verify and restore source pack
 -> CMake native CUDA build -> Go headless build
 -> verify/stage executable + DLL inventory -> pinned model download
 -> verify SHA-256, bytes, GGUF headers and shard completeness
 -> native --list-devices / swap -version / swap -validate
 -> install.json = installed_unqualified (no running inference)
```

Core archive and per-tree hashes are checked before any upstream build. An interrupted or failed attempt remains in a separate build folder; it is never silently reclassified as successful. Successful build receipts and exact binary hashes are checked on resume. CUDA `cudart`, `cublas`, `cublasLt` DLLs are staged from the selected compiler toolkit, because ALIE's process supervisor intentionally strips unrelated PATH entries. The actual Windows loader and driver still must pass the device query. The installer validates the real generated swap configuration without starting a listener. It does not prove model loading, resource fit or proxy behavior. Model download uses pinned public Hugging Face revisions and verifies published size and ETag plus the complete local SHA-256; no remote code execution or API credentials. Already-present valid model files are reused offline; invalid files are not overwritten. Official vendor installers and package repositories remain external dependencies; they can fail or require user action.

| Path under Work | Purpose |
|---|---|
| `venv/`, `python-installed.txt` | Local packages and resolved version inventory |
| `source/` | Immutable verified source trees |
| `builds/lc/attempt-*`, `builds/ls/attempt-*` | Native build workspaces and receipts/logs |
| `artifacts/runtime/`, `artifacts/swap/` | Staged verified binary sets |
| `artifacts/*.gguf` | Verified downloaded model files |
| `worker.manifest.json` | Exact artifact binding |
| `native-precheck.json` | Device discovery and configuration check results |
| `install.json` | Current setup stage and result; no production approval |
| `trials/` | Unique lab session directories, private credentials, SQLite ledger, traces |

Cooperating PowerShell setup/start wrappers serialize through a file lock; Python setup/launch also has a lock. The runtime separately takes its Windows host-wide named mutex. Do not launch multiple manual inference managers or edit installed files during a trial. This is not isolation against malicious same-user or administrator processes.

## 4. First physical worker lab — deliberately separate safety gate

Setup downloads and installs everything needed for the initial worker trial. **It does not guess RAM/VRAM/commit requirements or automatically start GPU inference.** The 8K worker must first have reviewed incremental cold, warm, and decode resource budgets. Obtain them from reviewed model metadata/runtime estimates or actual controlled measurements on this machine, keeping the reserve policy (1 GiB dedicated VRAM, 2 GiB physical RAM, 2 GiB commit headroom). Do not enter zero just to bypass admission. `config/peaks.template.json` lists fields with null placeholders; nulls are intentionally rejected. Each phase uses integer bytes for `ram`, `vram`, `commit`, `wddm`. The current physical lab uses only global measurements; WDDM remains unmeasured and production admission remains disabled. A WDDM estimate is not a substitute for actual process-local WDDM telemetry.

Once the budgets have been reviewed, save the filled JSON outside the source tree and run:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Start-ALIE.ps1 -Peaks .\peaks.json -ReviewedBudgets
```

Or combine setup and explicit worker launch into one invocation with `-StartLab -Peaks .\peaks.json -ReviewedBudgets` appended to Setup. Start uses a new trial directory, rechecks host identity and artifacts, prints a new private client key, and serves on `http://127.0.0.1:8090/v1` only. It never enables the architect automatically. Close with Ctrl+C; verify all supervised runtime children exit and ports close before another trial. If quarantine or uncertain cleanup is reported, stop and inspect evidence; never reuse the trial directory or force-release a lease. See `M1_M2_M3_LIVE_LAB.md` for physical test sequence, and `M4_MULTI_AGENT.md` only after both models qualify.

In another native PowerShell terminal, after a successful isolated launch (adjust Work if needed):

```powershell
$py = "$env:LOCALAPPDATA\ALIE\v0.10\venv\Scripts\python.exe"
& $py -m alie.cli m5-security --isolated-lab --report .\security.json
& $py -m alie.cli lab-bench --alias local-worker --prompts 30 --tools 100 --isolated-lab --report .\worker-bench.json
```

The commands prompt for the client key. Keep secrets local and never share native.key, auth.yaml or terminal key output. Do not bind to `0.0.0.0` or expose through LAN, WSL or SSH until physical tests and client security checks pass. The remote ZCode connection and context-compaction behavior are still acceptance gates, not preapproved production features.

## 5. Troubleshooting

| Symptom | Action |
|---|---|
| WinGet unavailable / installer exits nonzero | Install App Installer or official missing tool manually, reopen terminal and rerun |
| Go below 1.27.3 | Correct executable on PATH or install supported Go; do not edit go.mod |
| VS C++ workload missing | Modify VS 2022 installation to include C++ x64 build tools/SDK |
| nvcc unavailable or MSVC rejected | Use compatible official CUDA + VS toolchain, check build receipt and logs; do not disable compiler compatibility checks |
| CUDA DLL missing / device check fails | Inspect selected toolkit and `native-precheck.json`; don't copy random DLLs or loosen restricted PATH |
| Source/weights hash mismatch | Preserve suspect file for investigation, obtain correct reviewed file; never change pin to pass |
| Disk reserve failure | Choose a larger private Work volume; move/cache artifacts only with re-verification |
| Model cannot fit | Stop, qualify smaller model/context or another runtime using measured evidence |
| Test fails on Windows | Preserve the full console log and stop setup; don't skip failed tests |
| ZCode cannot connect or compacts repeatedly | Keep API local, validate 8K/16K then 32K if feasible and actual client buffer behavior |
| Context overflow | Reduce input/output budget; ordinary verified overflow should not quarantine a healthy service |
| Failed switch, timeout or uncertain cleanup | Preserve ledger/trace, verify process tree and resource release, start new isolated trial only after reconciliation |
| Long path / non-ASCII username | Use a short private ASCII path such as `D:\ALIE` and rerun |

To remove: stop ALIE, verify ports 8090/8091/8101 and runtime processes are gone, back up wanted logs and manifests, then delete the dedicated Work directory yourself. Vendor tools may be used by other projects; uninstall them through Windows settings only if no longer needed. The setup does not automatically remove any external packages, model cache, or user data. For rollback, retain a separate release and Work directory, re-verify it and follow M5 offline release instructions; no live binary hot-swap is claimed.

## 6. Release gates before everyday use

Target-host setup must run without skipped Windows tests; verify actual swap→native prepare/count/generate/idle, GPU layer placement, real tool calls, safe disconnect/restart, WDDM and shared GPU telemetry, populated contexts, paired worker/architect quality and switching, ZCode end-to-end, security and eight-hour soak. A successful `installed_unqualified` receipt is installation evidence only. Do not claim best-in-class performance without physical comparison.

Official toolchain references: https://learn.microsoft.com/en-us/visualstudio/install/use-command-line-parameters-to-install-visual-studio ; https://developer.nvidia.com/cuda-downloads ; https://go.dev/dl/ ; https://www.python.org/downloads/windows/ ; https://learn.microsoft.com/en-us/windows/package-manager/winget/ .


## v0.10.1 hardening notes

The setup command is unchanged. Extract the new ZIP separately; its default work folder remains `%LOCALAPPDATA%\ALIE\v0.10` to reuse verified model/build bytes. Setup runs the regression inventory in two subprocess groups with a 600-second bound per group and diagnostic stack dumps after 60 seconds. Any nonzero exit blocks setup. A failure or timeout is not an instruction to bypass tests.

The lab accepts a bounded text-only tool schema subset: ordinary object properties, arrays, scalar enums/const, basic length/range constraints and annotations; branch composition, regex, references, `uniqueItems`, and other expensive or unsupported keywords are rejected. This intentionally restricts compatibility; do not advertise unrestricted OpenAI/JSON Schema support. Real ZCode tool schemas must be tested.

An unrecoverable gateway or ledger fault permanently trips the current trial. Health and model discovery return 503; stop the trial and investigate its ledger and resource trace before launching a new operator-reviewed trial. A final memory sample is required before releasing successful tool-call or terminal output. Storage lock waits are intentionally short; don't edit or hold the live SQLite database open for writes. No automatic retry or model substitution is performed.

See `audit/V0101_QUALITY_REVIEW.md` for the actual fault witnesses, results and remaining release blockers.

## v0.10.2: interrupted setup and bounded validation

The same PowerShell command and default `%LOCALAPPDATA%\ALIE\v0.10` work directory are retained. Before modifying tools or the virtual environment, the setup wrapper creates `bootstrap.pending`. A failed update (including dependency installation or regression failure) leaves that marker and the worker launch refuses to trust an older successful receipt. Rerun the same setup command after checking vendor processes and resolving the reported failure; do not manually remove the marker.

Regression modules now run in separate interpreters, with third-party pytest plugin autoload and inherited test options disabled, diagnostic stack dumps after 60 seconds, and a 300-second bound per module. Any failure blocks setup. This supersedes the earlier two-group workflow.

The gateway holds an admission slot through HTTP response delivery, bounds individual downstream writes, and starts containment on watchdog failure before waiting for upstream cancellation to unwind. A completed and reconciled generation whose response cannot be delivered is not automatically replayed. The SSE parser counts bytes and lines, does not rescan previously buffered fragments, and rejects compressed private runtime responses. Keep the work directory private to the operator. Artifact and staged-source checks reject symbolic links and Windows reparse points; do not share a mutable artifact directory between unrelated installers.

These changes do not certify native Windows/CUDA, WDDM accounting, model quality, ZCode, or physical stability.

## v0.11 — Managed-agent and dual-model lab

See [AGENT_MEMORY.md](AGENT_MEMORY.md). Setup downloads the optional architect; the new `Start-ALIE.ps1` architect arguments build an explicit dual lab after reviewed individual trials. Default startup remains worker-only. Managed-agent JSON state is stored separately from the gateway and is private plaintext; do not mix it with ZCode-owned conversation state.
