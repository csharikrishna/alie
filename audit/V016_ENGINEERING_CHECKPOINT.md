# v0.16.0-dev1 engineering checkpoint

Baseline: independently extracted v0.15.0-dev5; 364 manifest entries verified. The original archive is unchanged. The five-phase v0.16 brief is the scope; physical reference desktop execution is excluded, not software implementation. This checkpoint is partial and must not be labelled full phase acceptance.

## Executed evidence

- Unchanged baseline: 520 passing tests, one Windows-specific skip, exit 0.
- Bundled sqlite-vec compiled and loaded natively on Linux (see native build record).
- Updated isolated full run: 540 passing tests, one platform skip, exit 0; 20 new operational tests included.
- Subsequently added pinned CI workflow and exact release allowlist path; 49 release-related tests passed, including two additional CI tests. Thus 542 distinct passing cases across the integrated run and follow-up, not a single 542-test run.
- All 26 original test files preserved unchanged. Controlled fixtures exercise calibration trial ordering, failure rejection, reviewed budgets, typed telemetry and isolation of unavailable readings. Real subprocess handshake exercises cooperative lifecycle stop, not Windows inference. Actual Ed25519 key/signature verification and tamper rejection executed with test credentials.
- Local CLI status, telemetry and SBOM commands executed; SBOM contains 42 components in this environment (selected installed Python dependency closure and two upstream archives). Not a full native SBOM or vulnerability scan.

## Phase acceptance and issue register

| ID | Requirement / change | Evidence | Open work |
|---|---|---|---|
| P1-01 | Executable sequential calibration, baseline-first, bounded candidate count and conservative rejection (`calibration.py`, `lab_deploy.py`) | Controlled fixtures | Windows adapter execution; real memory/throughput sampling; quality and stability qualification |
| P1-02 | Hardware-bound profiles and advisory recommendation from reviewed limits | Controlled fixtures | Automatic derivation of safe limits, GPU-layer/cache/thread/batch tuning, complete dynamic governor integration |
| P1-03 | Typed telemetry, optional process GPU counters (`hardware.py`, `wddm.py`) | Linux observation and parser fixtures | Complete process-specific WDDM budget, thermal and platform telemetry, native Windows tests |
| P2-01 | Explicit offline setup and model prerequisites (`install.py`, `native_build.py`) | Controlled fixtures | Unified 17-stage resumable installer, verified prebuilt assets, full bootstrap, client configuration and calibration integration |
| P2-02 | Path alias rejection and setup lock validation (`configure.py`, `install.py`, `native_build.py`) | Regression tests | Windows ACL/alias race hardening and cross-entry-point locking |
| P3-01 | Foreground start, status, cooperative stop (`lifecycle.py`, `lab_deploy.py`, `cli.py`) | Real subprocess handshake plus fixtures | Full supervisor, restart, repair, uninstall, durable upgrade, whole-installation backup and migrations |
| P4-01 | CycloneDX installed dependency inventory and detached Ed25519 verification (`supply_chain.py`) | CLI SBOM and cryptographic fixtures | Complete binary inventory, vulnerability scan, owner signature/trust policy and OS sandbox |
| P4-02 | Existing intelligence pillars preserved | Regression suite | Multilingual parsing, semantic memory, research refinement, live ZCode/MCP and broader integration remain open |
| P5-01 | Pinned Linux/Windows CI workflow, exact release path allowlist (`.github/workflows/ci.yml`, `m5_release.py`) | YAML/pin/release tests | Actual hosted CI execution, broader static checks and scans |
| P5-02 | Calibration runner and existing benchmark alias | Fixture tests | Unified profile qualification, full comparative benchmark suite, representative autonomous tasks, physical tests deferred |

No additional mandatory model, database or resident service. Optional supply-chain tooling adds two optional dependencies. Existing runtime, ledger and qualification restrictions are preserved. No claim is made that all security issues are eliminated. No actual Windows installation, GPU calibration, hardware performance or real model intelligence result has been generated. The development package is unsigned. The calibration trials presently select among reviewed candidates rather than solve general hardware optimization; recommendation output is not authority to bypass qualification. No comparative superiority or numerical maturity uplift is asserted.

## Continuation priority

Complete measurement-backed budget derivation and safe parameter search; integrate with resumable installation and the full lifecycle supervisor. Then implement transactional schema migrations, installed upgrade/rollback, OS isolation, supply-chain scanning and qualification integration. Preserve current fail-closed contracts and all existing tests. See `docs/V016_OPERATIONS.md` for the commands actually added.
