# v0.16.0-dev4 — Phase 2/3 development checkpoint

## Baseline and evidence

Original archive `ALIE_v0.16.0-dev3_Phase1_Phase2_Operational_Refinement.zip`, SHA-256 `c0c2061a079dc2d922f49c2f62770b5c1534de5cf8d4513c424ddb64c90dfcf3`; 404 manifest entries independently verified, manifest digest `e9382b96a5c47710cb3365fc91e0dd71af259b064a06694a3d9da0a803550200`. Fresh baseline: 596 passed, one Windows-only skip, 30 modules, exit code 0. Final integrated run: 620 passed, one skip, 31 modules, exit code 0. All 30 original test files and both upstream archives remain byte-for-byte unchanged. The previously compiled bundled sqlite-vec library was hash-verified, loaded and exercised (native version in `v0164-native-vec.json`). It was reused, not rebuilt in this session. Python/Linux, no Windows PowerShell, CUDA, physical models or live Windows deployment. No new mandatory runtime dependencies, inference engine, LLM, database engine or permanent service.

All 24 new targeted cases were executed against the original dev3 implementation and failed, then passed in dev4. The original failure log includes missing-interface tests, not 24 distinct existing vulnerabilities. The focused run covered 63 tests including 39 related prior cases. One new assertion was strengthened to explicitly inspect migrated retrieval content; the final 24-case recheck passes, and the real CLI probe verified the original text is retrieved. Historical logs remain untouched.

## Issue register

| ID | Scope | Correction / evidence |
|---|---|---|
| I01 | High, Phase 2 | Native binary directory publication could precede its checkpoint. Write ahead and verify identity/inventory when resuming. Two interruption witnesses, before and after publication. |
| I02 | High, Phase 2 | Untracked installed runtime could be adopted from matching build bytes without a prior publication record. Reject untracked directory. |
| I03 | Medium, Phase 2 | Read-only setup planner demanded compilers and 12 GiB reserve even when verified installed native groups were reusable. Bind checkpoints to host/catalog and reverify bytes; 2 GiB provisional reserve when both groups and source directory reusable. |
| I04 | Capability, Phase 2 | Reviewed host-bound native bundle export/import and planner support. No actual Windows executables bundled in release; simulated host and build bytes, real filesystem and hashes. Wrong trusted digest, host, or bytes reject. Wrapper accepts reviewed bundle args; Windows parsing/execution pending. |
| I05 | High, Phase 3 | Unknown future SQLite schema versions accepted. Reject for agent, knowledge, ledger and release selection. Three domain witnesses. |
| I06 | High, Phase 3 | SQLite opened missing databases using create-capable modes after store initialization; opening could create empty replacement before domain rejection. Use mode=rw or mode=ro for existing storage. Three deletion witnesses. |
| I07 | Capability, Phase 3 | Explicit offline copy-forward migration for agent and knowledge: native SQLite verified snapshot, transactional compiled-in SQL, schema 1 index contracts, verify and no-overwrite publish. No activation; legacy schema 0 still supported, new stores default 0. Four tests including failed SQL and missing index. |
| I08 | High, Phase 3 | Recovery set inventory used case-folded set without count and accepted case-aliased unexpected entries on case-sensitive hosts. Verify count and exact case-folded uniqueness; reject linked manifest. |
| I09 | Capability, Phase 3 | Dead or failed managed controller could not be reconciled through an explicit supported command. Require exact run ID, operator containment review, lock, dead controller and no observed lab listeners; preserve old evidence; no signaling/ledger activation. Two tests. |
| I10 | High, Phase 3 | Hard-linked lifecycle records accepted. Reject lifecycle and stop marker aliases. |
| I11 | Capability, Phase 3 | Detached installation metadata + database recovery bundle, with quiescence review, tamper detection, restore to new directory and no runtime activation. Two tests. |
| I12 | High, Phase 3/4 | Hard-linked release artifacts accepted. Reject linked release files and staged manifest aliases. |

Other defense-in-depth: ledger status and operation lookup use existing-only read path rather than constructor; intent/checkpoint disagreement and lost completed artifacts reject; reviewed native bundle import retains the actual native precheck. All inputs are assumed operator-owned; static path/alias checks are not a defense against concurrent hostile filesystem writers. No new production approval paths. Native bundle identity relies on independently obtained manifest digest, not a publisher signature. Windows host identity and binary execution are unqualified. Metadata recovery preserves original path-dependent receipts as evidence only, and databases are independently snapshotted after explicit quiescence (not cross-DB atomicity).

## Acceptance / remaining work

| Phase | Implemented or regression-verified | Remaining software / qualification |
|---|---|---|
| 1 Adaptive hardware | Existing reviewed tuning, admission, telemetry and startup contracts regression-tested | Automatic safe resource ceiling discovery, process-specific WDDM budgets, broader adaptive multi-axis search and physical calibration. Not frozen. |
| 2 Deployment | Durable native publication intent, checkpoint recovery and reuse, host-bound binary transfer, reuse-aware read-only planner, Windows wrapper delegation | Fully automated dependency bootstrap and hash-locked clean-machine wheelhouse, dependency-level checkpoints, actual signed/general native distribution, automatic safe calibration orchestration, complete ZCode/MCP setup integration, Windows cross-entry-point lock and clean-machine testing. Not frozen. |
| 3 Lifecycle | Detached recovery bundle, versioned offline agent/knowledge migrations, controlled reconciliation, read-only ledger lookup, alias and missing-state safeguards, existing offline selection/rollback regression | Detached supervisor/restart policy, complete schema migration of all domains, whole installation config/calibration/release-state recovery, installed-runtime transactional upgrade and rollback, repair/uninstall, retention scheduling. Partial. |
| 4 Security/intelligence | Existing regression preserved, alias and storage boundary improvements | OS-level isolation/ACLs, actual scanning/signing, multilingual syntax, advanced semantic memory, research and live integration. |
| 5 Qualification | Full isolated regression, native SQLite and sqlite-vec, actual CLI migration and retrieval, manifest verification | Hosted CI, Windows/physical qualification deferred, representative engineering and comparative benchmarks. |

Do not promote scores to 8.5+ by test count or declare Phase 2 permanently completed while its implementation gaps remain. Phase 3 backup intentionally excludes secrets, model weights, runtime binaries, active leases, full config and calibration/release metadata. Physical testing excluded by user; it is not the only remaining work. Next priority is finishing the outstanding foundational deployment and operational capabilities, then executing the independent software acceptance gates. See `docs/V0164_PHASE23_OPERATIONS.md` for exact commands and recovery semantics.
