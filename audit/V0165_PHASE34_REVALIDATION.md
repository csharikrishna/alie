# ALIE v0.16.0-dev5 — Phase 3/4 engineering checkpoint

## Baseline and evidence

Original archive SHA-256: `70c1b1720e8da7d841abc51bf2fab6b4561cc6af23fcf224c33b506470026047`. All 417 baseline manifest entries verified. The unchanged baseline regression execution passed 620 tests with one Windows-specific skip across 31 isolated modules. The native sqlite-vec extension was rebuilt from the bundled pinned source and used for regression tests. All 31 original test files and both upstream source archives remain byte-for-byte unchanged. See `v0165-baseline.txt`, `v0165-native-vec.txt`, `v0165-environment.txt`.

The selected before-change witness suite reproduced 11 failed cases (14 deselected), covering malformed input, hard links, unexpected release artifacts, worker isolation and scanner result validation. These include missing capabilities, not 11 separately exploitable vulnerabilities. The updated 25-case targeted suite passes. The first integrated run uncovered an original UTF-16 exception contract regression; the low-level decoder contract was restored while bounded file input normalizes invalid encoding. The final integrated run passed **645 tests, zero failed, one platform skip, 32 modules**, exit 0. See `v0165-witness-before.txt`, `v0165-focused.txt`, `v0165-intermediate-regression.txt`, `v0165-regression-final.txt`. Run the existing `alie.test_runner` with a locally compiled extension designated by `ALIE_TEST_VEC_EXTENSION`; the recorded test environment was Linux, not Windows/GPU. No hosted CI execution is claimed.

## Issue register

| Issue | Implemented correction | Evidence and limitation |
|---|---|---|
| Foreground-only lab lifecycle | Detached reviewed worker startup with exact controller/run identity, private credential transfer and cooperative explicit restart | Actual subprocess fixture; Windows/CUDA lab not executed |
| Unsafe automatic replay on uncertain shutdown | Refuse restart until prior controller has stopped and exited | Controlled subprocess failure tests; no auto-retry |
| Missing reviewed worker settings in recovery bundle | Validate immutable profile/settings against saved host and runtime manifests | Actual detached backup/restore fixture; no automatic activation |
| No narrow native removal workflow | Write-ahead reversible retirement of verified runtime/swap directories | Injected interruption, restoration and user-data preservation tests; no full uninstall or sudden power-loss qualification |
| Manifest whitelist may miss unlisted importable files | Clean-tree verification for public and signed release checks | Unexpected executable rejected; no owner-signed release |
| Aliased input can evade expected path ownership | Hard-link rejection for JSON, repository/local sources and retrieval assets; native artifact checks | Actual filesystem witnesses; static operator-owned paths, not hostile concurrent mutation resistance |
| Untrusted worker inherits caller environment/import context | Isolated Python, minimal environment, private temporary cwd, exact parent identity, abandonment checks | Real HTTP and document worker subprocesses; no full OS sandbox |
| Linux binary parser can create sockets/processes | Native libseccomp syscall restrictions, hard address space limit, bounded output | Kernel EPERM checks and PDF/DOCX/XLSX/PPTX integration; Linux requires libseccomp.so.2; filesystem access not fully isolated |
| Office archive special members | Reject unsupported members | Controlled archive test |
| Ambiguous scanner reports | Reject duplicate normalized names and invalid skipped rows | Fixture tests; actual pip-audit scan not performed |

## Cross-phase acceptance

| Phase | Verified increment | Outstanding software scope |
|---|---|---|
| 1: Adaptive runtime | Existing resource, calibration and tuning regressions pass | Safe automatic ceiling discovery, process-specific WDDM admission, multi-axis optimization |
| 2: Installation | Prior recovery, native reuse and installer regressions pass; retirement gate prevents conflicting setup | Dependency bootstrap recovery, offline wheelhouse, calibration-to-installation orchestration, client configuration |
| 3: Operations | Detached controller, explicit restart, reviewed profile backup, reversible runtime retirement; prior migration and recovery regressions pass | Automatic restart policy, installed-runtime transactional upgrades and rollback, broader migrations and installation recovery, complete repair/uninstall/retention |
| 4: Security | Clean release/signature verification, isolated workers, actual Linux parser syscall denial, archive and input validation | Windows filesystem/network restrictions, native SBOM and actual vulnerability scanning, authorized publisher signing, multilingual syntax, semantic memory/research, live MCP/ZCode |
| 5: Qualification | Final isolated full regression pass and reproducible source archive | Hosted CI execution, representative comparative/task benchmarks, remaining integration harnesses |

Physical Windows and GPU qualification is intentionally deferred; no production approval or phase freeze is claimed. There are no new mandatory Python runtime dependencies or additional inference engines/databases. Linux binary document parsing requires the system libseccomp library and refuses unsupported enforcement. See `docs/V0165_PHASE34_OPERATIONS.md` for exact commands, scope, limitations and adopted upstream interfaces. Automatic repair or replay of uncertain operations is intentionally excluded.
