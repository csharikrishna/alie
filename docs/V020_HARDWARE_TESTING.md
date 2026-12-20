# ALIE 0.2.0 — first physical qualification runbook

**Release class: final source handoff for controlled hardware testing, NOT production-qualified.** This release uses the owner-requested 0.2.0 numbering after the 0.16 development checkpoints. It is not a claim of semantic-version upgrade compatibility (0.2.0 sorts below 0.16.0.dev5). Use a fresh extracted source tree, fresh private Work directory and Python environment. Preserve earlier installations and databases; do not run an in-place downgrade/upgrade. No physical Windows, GPU, live-model, live MCP or ZCode test has been performed in this increment.

## 1. Prepare the desktop

- Native Windows x64, RTX 3060 12 GiB, at least the 16 GB RAM class; working NVIDIA driver and `nvidia-smi`. Use a short private NTFS SSD path (not a share, WSL path, junction or synchronized folder). Close heavy GPU applications. Keep the service loopback-only. Do not install on the secondary laptop. Allow around 100 GB free for preparation, but honor the installer’s actual storage checks.
- Review the bundled upstream license notices and `INSTALL.md`. The package contains source archives, not compiled Windows binaries or model weights. Toolchain setup and model download require internet, explicit authorization and potentially vendor prompts. The pinned worker is roughly 7.56 GB; do not install the optional architect at first.
- Verify the ZIP against the separately supplied SHA-256. On Windows `Get-FileHash -Algorithm SHA256 -LiteralPath '<downloaded ZIP>'`. Do not accept an unexpected digest. Extract to a fresh private directory; open PowerShell there. `release.manifest.json` records the source inventory. The separate manifest digest is supplied in the release handoff. `verify-release` requires ALIE's Python dependencies; run only from a clean source tree using `-B` and a prepared environment. The archive is unsigned; a hash establishes integrity relative to a separately trusted value, not publisher identity.

## 2. Install worker only

```powershell
$work = 'D:\ALIE-020'
$reports = 'D:\ALIE-020-evidence'
New-Item -ItemType Directory -Path $reports -ErrorAction Stop
$env:PYTHONDONTWRITEBYTECODE = '1'
nvidia-smi
.\Install-ALIE.ps1 -Profile Minimal -InstallToolchains -ReviewedUpstream -Work $work
$py = Join-Path $work 'venv\Scripts\python.exe'
& $py -B -m alie.cli version
& $py -B -m alie.cli doctor --work $work --full-hashes
& $py -B -m alie.cli telemetry --path $work
```

Use `-InstallToolchains` only if authorized to install missing official prerequisites. If setup requests a reboot, follow it and rerun the exact command. Preserve `bootstrap.pending`, install receipts and build logs; never delete markers to make a failed install appear complete. The offline option requires prepared artifacts and Python environment, not a clean offline machine. Refer to `V0164_PHASE23_OPERATIONS.md` for verified native bundle reuse and `V0163_PHASE12_OPERATIONS.md` for installer recovery. Stop if doctor returns a blocked check; its successful exit is not GPU qualification. Save output privately; it can include hardware identifiers/paths.

## 3. First worker lab — resource review required

Do **not** invent memory budgets. `config/peaks.template.json` intentionally contains nulls. Follow `INSTALL.md` section 4 and `M6_NATIVE_RUNTIME_V09.md` for reviewed initial resource estimates or controlled measurements and the existing admission policy. The architecture does not yet automatically discover safe incremental peak ceilings or enforce process-specific WDDM budgets. Obtain and review a valid machine-specific `peaks.json` outside the source tree; its cold/warm/decode resource fields are byte quantities. Maintain the existing reserves (2 GiB RAM, 1 GiB dedicated VRAM, 2 GiB commit). Global snapshots are not WDDM evidence. The appropriate first profile is worker-only, 8192 context. If you cannot establish defensible reviewed budgets, stop after installation and return the diagnostics for review.

```powershell
.\Start-ALIE.ps1 -Work $work -Peaks D:\ALIE-020-evidence\peaks.json -Context 8192 -ReviewedBudgets
```

Or use the exact reviewed immutable profile/settings from the calibration guide. Keep the foreground launcher open. The client endpoint is `http://127.0.0.1:8090/v1`. Keep the printed private lab key out of logs, screenshots, source and chat. Do not expose the endpoint to LAN, WSL, SSH or other clients during isolated tests. Never force-release a lease or kill a process by name. Refer to `V0162_OPERATIONS.md` and `V0163_PHASE12_OPERATIONS.md` for bounded calibration and tuning. On uncertain load/cleanup, preserve trial evidence and stop.

## 4. In a second PowerShell: protocol and correctness evaluation

Use the same extracted repository, `$work`, `$reports` and `$py`. Set `$releaseId` to the externally supplied source manifest digest (not the ZIP hash). The commands prompt for the private key; avoid storing the key in a shell transcript. Each output path must be new. Do not run collectors concurrently with each other or ZCode. These reports are lab evidence, never authorization.

```powershell
& $py -B -m alie.desktop_acceptance --isolated-lab --smoke --output "$reports\smoke" --release-id $releaseId
& $py -B -m alie.desktop_acceptance --isolated-lab --output "$reports\worker-bench" --release-id $releaseId
& $py -B -m alie.engineering_eval --isolated-lab --report "$reports\reasoning.json" --release-id $releaseId
```

The smoke stage sends two text and two synthetic tool requests. The normal benchmark sends 30 text and 100 synthetic tool requests. The reasoning benchmark sends 30 frozen exact-answer questions (five each in Python, SQL, API, concurrency, security and retrieval). It never executes model-produced code or tools, and a completed report can contain wrong answers. Review `correct`, `incorrect`, token accounting and timing. It is not a representative autonomous coding benchmark. Context tests accept explicit reviewed `--context-fixture` files; see `alie/context_probe.py` for the fixture schema. The collection CLI prints the `evidence_bundle.manifest_id`; save that digest separately before sharing or moving the evidence. Verify a report later:

```powershell
& $py -B -m alie.qualification_bundle --root "$reports\smoke" --expected '<manifest_id from collector>'
```

This verifies hashes, inventory, stage sequence and scope; it does not certify physical truth. The release ID is an operator-supplied association, not a signature. A missing/failed collection is not sealable.

## 5. Sustained and restart qualification

Only after the smoke run and reviewed physical telemetry pass, progress to 30 minutes, then eight hours, then 24 hours if feasible. A run must use a new evidence directory. Do not leave an unqualified machine unattended. The collector checks the same gateway instance, request sequence, token evidence, timing gaps and duration. It cannot independently attest WDDM, shared-memory pressure, actual containment or secure client behavior. Monitor actual GPU, RAM, commit and shared GPU memory via trusted Windows telemetry separately. Stop on resource violations, thermal issues, uncertain cleanup, or any failed stage.

```powershell
& $py -B -m alie.desktop_acceptance --isolated-lab --soak-seconds 1800 --output "$reports\soak-30m" --release-id $releaseId
# Only after reviewing the shorter run:
& $py -B -m alie.desktop_acceptance --isolated-lab --soak-seconds 28800 --output "$reports\soak-8h" --release-id $releaseId
# Optional extended run after successful review:
& $py -B -m alie.desktop_acceptance --isolated-lab --soak-seconds 86400 --output "$reports\soak-24h" --release-id $releaseId
```

Stop the foreground worker normally with Ctrl+C and check `alie.cli status`. Confirm native children and listeners have exited. Only then run the bounded restart harness (starts and stops a new reviewed worker per cycle, verifies authenticated API health and exact controller exit, stops on the first failure, never stores the generated key). Start with one cycle; use a separate report for 20. A failed cycle can leave the controller live/uncertain and requires manual review, not automatic cleanup or retry.

```powershell
& $py -B -m alie.restart_qualification --work $work --peaks D:\ALIE-020-evidence\peaks.json --context 8192 --cycles 1 --report "$reports\restart-one.json" --reviewed-budgets --isolated-lab
& $py -B -m alie.restart_qualification --work $work --peaks D:\ALIE-020-evidence\peaks.json --context 8192 --cycles 20 --report "$reports\restart-twenty.json" --reviewed-budgets --isolated-lab
```

## 6. Optional intelligence and security gates

Only after core qualification, prepare Knowledge and Research in their independent profiles; semantic dependencies and reviewed model assets remain optional. Do not parse hostile documents on Windows: its Job Object restrictions do not provide full filesystem/network isolation. Linux libseccomp parser restrictions do not provide full filesystem isolation either. Web access remains explicit and bounded. Qualify actual MCP and ZCode separately, including client context ownership and permission enforcement. Do not activate the architect until independent worker and architect qualification plus switching checks. Use actual `m5-assess` independent gate review; the worker profile does not require an architect but all other gates remain. A software regression, collector pass or signed digest is not production approval.

## 7. What to return for debugging

Keep the exact source ZIP hash, release manifest ID, version, install receipt, native precheck output, redacted doctor/telemetry output, trial resource evidence, failed-stage diagnostic, qualification summaries/manifests/digests, reasoning and restart reports. Review all files for credentials, private paths, prompts, model outputs and personal information before sharing. Do not send keys, auth YAML, unredacted database state, raw user documents, or model files. Report the exact failed command and exit status. Never erase an uncertain-state marker merely to retry.
