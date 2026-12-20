# ALIE v0.16.0-dev3 — Phase 1 and Phase 2 operations

This release preserves the worker-only architecture and explicit lab gates. It is **not** a production-approved installation. Use a private operator-owned work directory; the application-level offline policy and path checks are not an OS sandbox. Back up private state before changing versions.

## Installation recovery

The existing `install.json` is the authoritative Python installation receipt. A native component is checkpointed immediately after its staged binary inventory is verified. A subsequent installation attempt keeps its `runtime_checkpoint` and `swap_checkpoint` as candidates for reuse; validates the current host, reviewed source catalog, backend and runtime pin; then revalidates each listed file's length/hash and the entire installed directory. A marker alone is not proof. Existing legacy receipts without checkpoints use the prior build/resume path, then acquire checkpoints after verification. The source tree and final native precheck are still checked on rerun.

If both native components and the existing source tree are available, the Python installer uses a provisional 2 GiB reserve instead of a 12 GiB build reserve; these reserves are not predictions of exact filesystem consumption. An absent toolchain is acceptable for a reverified native component. A changed driver, hardware identity, catalog or runtime binding requires explicit review and a fresh reviewed workspace rather than silently resetting state. Missing or malformed receipts for an existing installed runtime, modified artifacts and unsafe aliases fail closed. Keep the original receipt and files for recovery. Do not remove the receipt or copy a success marker from another installation.

Use the existing plan and setup commands from a prepared environment:

```powershell
python -m alie.cli setup-plan --work D:\ALIE --offline
python -m alie.cli setup --repo . --work D:\ALIE --reviewed-upstream --offline
```

The plan remains conservative: its toolchain and space estimates do not yet account for all reusable checkpoints. The installer independently evaluates reuse. `--allow-download` is the alternative explicit policy for online acquisition. Do not use direct Python setup to bypass a `bootstrap.pending` marker. Resume via the Windows wrapper. The internal bootstrap handoff flag is for the cooperating operator-owned PowerShell process, not an authentication or privilege boundary.

### Model downloads

A complete verified local model bypasses remote metadata lookup. Missing files are downloaded by the existing revision-pinned Hugging Face adapter into a private per-candidate `.model-downloads` directory. A cooperating OS file lock serializes acquisition. Verified complete staged bytes are reused, with same-volume rename only after size/hash and GGUF magic verification. The adapter's own partial-transfer cache may resume an interrupted network transfer. If a complete staged file is corrupt, preserve it for inspection and repair or explicitly remove only that invalid staged file after verifying its path. No invalid staged file is published as a final model. There is no live Hugging Face download evidence for this release. Offline setup never invokes the model downloader.

### Windows wrapper

Prepared offline Minimal or DualPreparation installs use an existing reviewed Python 3.12 x64 environment in `Work\venv`:

```powershell
.\Install-ALIE.ps1 -Profile Minimal -Work D:\ALIE -ReviewedUpstream -Offline
```

This mode does not install toolchains or invoke pip installation or optional network-dependent knowledge setup. It does run dependency and software regression checks. It is not a clean-machine offline wheelhouse installer. Missing local Go dependencies/native artifacts must be prepared separately. Windows execution and PowerShell parsing are pending; CI should parse scripts and run software tests before target use.

Online `Minimal` prepares worker inference. `Knowledge` prepares local lexical/document knowledge; `Research` additionally prepares the optional web extraction environment. `-Semantic` or explicit reviewed embedding/reranker revisions selects semantic dependencies. `DualPreparation` now requests only worker plus the explicitly selected architect; knowledge and web are separate. The optional knowledge environment has its own dependencies and does not invalidate a successfully completed core setup if it fails. Optional capability preparation is not qualification.

The Windows bootstrap retains its existing exclusive bootstrap lock and now also holds an exclusive setup lock during environment modification, then hands off under `bootstrap.pending` to Python setup. Start and calibration reject an incomplete bootstrap. The Windows file-sharing/lock handoff needs platform verification. The wrapper performs static reparse-point checks, not adversarial ACL enforcement. Normal online setup still rechecks/installs dependencies and runs software tests; hash-locked cross-platform wheelhouse and fully resumable dependency bootstrap are not implemented.

## Reviewed calibration and startup

The existing calibration commands remain authoritative. Resource observations require baseline reserves, strictly increasing timestamps and a maximum 5-second gap, including samples while waiting for the owned native listener. The watchdog serializes sampling from idle and active request monitors. These are fail-closed lab safeguards. A sampled global headroom delta cannot establish process-specific WDDM budgets or justify lowering reviewed ceilings.

A completed calibration result is still advisory. Review the result, profile and settings together, and start a **lab** explicitly using the matching files:

```powershell
python -m alie.cli start --work D:\ALIE --profile D:\trials\recommended.profile.json --worker-settings D:\trials\recommended.worker-settings.json --reviewed-budgets
```

For context-only calibration without custom tuning settings, omit `--worker-settings`. For a reviewed existing peaks file, use `--peaks ... --context 8192` instead of `--profile`. The immutable profile supplies its own context/output budget; startup recomputes its identity from the installed manifest, current host and exact settings, rejects drift and requires positive reviewed RAM/VRAM/commit ceilings for all execution phases. A profile from a fixture or another machine is not automatically authorized. No automatic calibration-result activation is provided.

Windows wrapper equivalent for a reviewed tuned profile:

```powershell
.\Start-ALIE.ps1 -Work D:\ALIE -ReviewedProfile D:\trials\recommended.profile.json -WorkerSettings D:\trials\recommended.worker-settings.json -ReviewedBudgets
```

The worker uses the managed foreground lifecycle; `alie status` and `alie stop` remain available in another terminal. Architect startup keeps its separate review requirements. Do not start from an unreviewed generated YAML, or bypass a lifecycle recovery state.

## Phase boundaries

Phase 1's software validation, reviewed tuning integration and resource-evidence controls are strengthened. Full phase acceptance remains open: automatic safe incremental budget discovery, process-specific WDDM admission, broader multi-axis adaptive optimization and representative quality/populated-context qualification are not complete. Phase 2's core native-stage recovery works in fixtures, but the complete clean-machine installer, dependency checkpointing, verified prebuilt distribution, automatic calibration/setup integration and live Windows installation remain open. Phases 3–5 retain earlier functionality and pending acceptance gates. Physical RTX 3060 testing is outside this increment's scope; no measurements are fabricated.
