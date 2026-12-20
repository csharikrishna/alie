# ALIE v0.2.0 — final source handoff / qualification boundary

## Release identity and evidence

Owner-requested version label: 0.2.0. It follows the 0.16.0-dev5 engineering checkpoint in project history but sorts lower under conventional semantic versions. Use a fresh extracted source and separate private Work/venv for testing; no in-place downgrade or migration is authorized. Prior archives remain unchanged. This is a controlled first-hardware-test release, not a production-approved release. No physical evidence or completed production acceptance is inferred.

Baseline `ALIE_v0.16.0-dev5_Phase3_Phase4_Resilience_Security.zip` SHA-256 `386daa762b3645c54c1b8c1c53fe4a53f188f4eada280d206c30f9d642e2bf2b`, 430 manifest entries verified. Fresh baseline: 645 passed, 1 skipped, 32 modules. Final isolated regression: 666 passed, 1 skipped (Windows-specific), 0 failures, 33 modules, exit 0. All 32 original test files are byte-for-byte unchanged. Native sqlite-vec rebuilt and exercised. The intermediate complete run had 665 passed, 1 failed, 1 skipped because a new returned digest changed the established collector-summary equality contract. Correction preserves the saved summary/result equality and prints the separate bundle verification receipt only at the CLI boundary. The subsequent 40-case compatibility recheck and final integrated run passed. See raw logs, native build evidence, witness source and isolated runner in this audit folder. The runner text is a reproducibility reference: save as Python and supply source root, log path and a locally built vec0.so alongside it.

## Increment issue register

| Issue | Resolution | Evidence |
|---|---|---|
| Missing native token usage allowed successful benchmark | Validate completion/usage counts, output ceilings, finish reason, timing | Independently reproduced on dev5 and rejected on v0.2.0 |
| Aliased qualification evidence | Reject hard links in release-review evidence | Independently reproduced on dev5 and rejected on v0.2.0 |
| Size-only diagnostics missed aliased model artifacts | Reject hard-linked receipt/artifact paths in doctor | Independently reproduced on dev5 and rejected on v0.2.0 |
| Desktop evidence could not be independently inventory-verified | Sealed report inventory, scope, plan/host/instance identity, exact benchmark request accounting and digest; incomplete or modified evidence cannot pass | Real TCP fixture and tamper/failure tests |
| Sustained report validation duplicated eligibility concerns | Shared soak validation checks request identity, native usage, full duration and missing timeline spans; short legacy accelerated fixtures retained, strict sustained collection enabled | Prior qualification regressions and new gap test |
| No separate frozen reasoning benchmark | 30 synthetic exact-answer questions over six categories, no actual execution of model answers or tools, preserves failed/incorrect cases | Fixture tests; no real-model scores |
| No bounded physical restart-cycle collector | Explicit reviewed worker start, health, protocol completion, cooperative stop and verified exit; no forced termination, auto-retry or persisted credentials | 20-cycle controlled fixture and uncertain-start test |
| Collector summary compatibility | Preserve saved/returned record equality; report separate manifest receipt at CLI | Initial full-run failure, corrected integration test and final full run |

## Acceptance matrix — actual software status

| Phase | Verified in software regression / implementation | Remaining requirements (not waived) |
|---|---|---|
| 1 adaptive runtime | Deterministic governor, reviewed host/profile tuning, monitored lab/calibration controls | Automatic safe resource-ceiling discovery, process-specific WDDM admission, broader adaptive optimization and automatic calibration activation; actual physical measurements deferred |
| 2 installation | Verified native/source/artifact identity, staged publication, partial resumability, reviewed native bundle reuse, prepared offline path | Full dependency bootstrap recovery, hash-locked clean-machine wheelhouse, automatic calibration orchestration and full client configuration; actual clean Windows install pending |
| 3 operations | Managed detached/foreground lab, explicit restart, reversible retirement, copy-forward agent/knowledge migrations, detached recovery | Transactional installed-runtime upgrade/rollback, full installation recovery and migration coverage, automatic restart policy, full repair/uninstall and retention |
| 4 security and intelligence | Prior local authorization, bounded research, SQLite integrity, native Linux parser syscall restrictions, isolated imports, signed-release verification, alias rejection, SBOM and scanner integration; new qualification hardening | Full Windows filesystem/network isolation, complete native dependency inventory and actual vulnerability scan, owner signing identity, multilingual syntax, richer semantic memory and research, live MCP/ZCode; no phase freeze by implication |
| 5 qualification | Full regression, source integrity, tested local TCP qualification, sealed evidence, native-accounting validation, 30-question reasoning benchmark, restart and sustained harnesses, hardware runbook | Representative autonomous repository tasks, comparative execution, real desktop and integration evidence, hosted CI execution, independent security and production review |

All five phases pass their existing software regression coverage; none is claimed fully complete against the original five-phase specification. Physical testing is the recommended next milestone. Freeze this source baseline for initial controlled testing; subsequent changes should be based on reproduced hardware or software defects, not arbitrary additional version churn. Do not interpret the freeze as permission to enable unqualified capabilities or expose the service.

## Dependencies and supply chain

No new mandatory runtime dependencies, inference models, databases or permanently resident services introduced in this increment. `v020-sbom.json` is a local CycloneDX inventory of the installed Python dependency closure for selected test/documents/supplychain extras plus both bundled source archives; 42 components. Native binary dependency graph is not resolved; actual vulnerability scan was not executed. Owner signing credentials are absent, so the release is unsigned. A checksum or fixture pass is not authenticity or production qualification. Upstream archives remain unchanged. Physical results are intentionally absent.

## Hardware handoff

Start with `docs/V020_HARDWARE_TESTING.md`. Verify the ZIP hash before extraction. Install only the Minimal worker profile in a fresh private Windows workspace. Run full doctor and telemetry before supplying machine-specific reviewed resource budgets. If a defensible budget cannot be established, stop after installation and preserve diagnostics. Do not guess the deliberately null peaks template, remove incomplete markers, or bypass lab safety checks. Start with 8192 context and loopback only; use smoke, benchmark, reasoning, shorter soak and one restart before extending tests. Do not parse hostile documents or run public services. Share only redacted reports; never keys, auth YAML or private user data.
