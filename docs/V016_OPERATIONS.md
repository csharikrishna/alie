# v0.16 development operations

This is a software engineering checkpoint, not a qualified Windows installation.
Existing launch scripts and reviewed lab procedures remain supported. New commands
are available via `python -m alie.cli`; inspect each command's `--help` first.

## Calibration

`calibration-profiles --work WORK --ceilings CEILINGS --context 8192 16384 --output-tokens 256 --out PROFILES --reviewed-budgets` prepares hardware/model/runtime-bound worker candidates from operator-reviewed limits. See command help for accepted context argument syntax. `calibrate --work WORK --profiles PROFILES --baseline BASELINE_DIGEST --out NEW_OUTPUT --reviewed-budgets --isolated-lab --deadline-seconds 1800` executes sequential reviewed lab trials on supported Windows installations. The baseline digest is reported by profile generation. Candidate contexts are currently drawn from 8192, 16384 and 32768. The runner starts with the baseline, stops conservatively on failure, persists trial records, and writes advisory recommended profile/peaks artifacts only on successful evaluation. It uses the existing lab, ledger, resource and containment path; it does not activate a production profile. Ceilings are supplied reviewed values, not automatically discovered safe memory limits. Deadline checks are not a guarantee of a hard wall-clock bound across all startup, hashing and cleanup operations. The actual Windows adapter has not been executed in this release review.

## Installation and lifecycle

`setup --repo SOURCE --work WORK --reviewed-upstream --offline` uses the existing installation implementation with explicit offline acquisition policy. Use `--allow-download` instead only if approved. Prepare the Python environment and reviewed prerequisites first. Offline policy is application-level, not OS network isolation. The existing PowerShell bootstrap has not been replaced or qualified.

`start --work WORK --peaks PEAKS --context 8192 --reviewed-budgets` starts a foreground reviewed worker lab. `status --work WORK` reports managed state without creating it. `stop --work WORK --wait-seconds 30` cooperatively requests shutdown. An abandoned or uncertain lifecycle state requires reconciliation; do not delete lock/state files to force startup. No detached supervisor, automatic restart or installed upgrade is claimed.

`models`, `telemetry --path WORK`, and `telemetry --path WORK --pid PID` expose reviewed model inventory and typed diagnostic observations. Windows process GPU counters are diagnostic, not a substitute for inference-process WDDM budget evidence. Missing observations remain unavailable. `benchmark` is an alias for the existing lab benchmark, not a new cross-platform performance claim.

## Supply chain

Optional `supplychain` dependencies enable `sbom --repo SOURCE --out OUTPUT --extra EXTRA` and `verify-signature --source SOURCE --manifest MANIFEST --signature SIGNATURE --public-key PUBLIC_KEY --trusted-key-sha256 TRUSTED_DIGEST`. Check command help for exact repeatable argument syntax. The SBOM describes selected installed Python dependency closure and bundled upstream source identities; it does not enumerate every native binary dependency. Signature verification requires an independently trusted public-key digest. This development package is unsigned. Vulnerability scanning and publisher signing remain pending.

## Verification

See `audit/V016_ENGINEERING_CHECKPOINT.md` for executed tests and outstanding gates. The CI workflow is prepared, not executed. Physical qualification, complete automatic resource calibration, full installation automation and final production approval remain open.
