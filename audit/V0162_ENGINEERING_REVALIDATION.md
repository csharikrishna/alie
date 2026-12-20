# v0.16.0-dev2: engineering checkpoint and Phase 1 revalidation

## Scope and evidence

Input was the exact supplied v0.16.0-dev1 archive. All 378 manifest entries matched before modification. Independent full baseline: 542 passing cases, one platform-specific skip, exit 0, 28 test modules. Both bundled upstream archives are unchanged. The native SQLite vector extension was compiled and loaded from the reviewed bundled source. The original archive is preserved. No new mandatory dependency, resident service or LLM is introduced. This increment does **not** fulfill the complete 2,728-line v0.16 brief.

## Defect register

The before/after logs reproduce the same 14 targeted cases. The invalid-offline-mode case is a contract-ordering witness (the old implementation rejected on unsupported OS instead of validating the invalid type); the physical calibration evidence case is a missing required evidence contract, not a fabricated physical test.

| ID | Priority | Root cause / correction | Witness |
|---|---|---|---|
| R1 | High | GPU identity ambiguity; unique selected device required | preflight duplicate |
| R2 | High | impossible VRAM available value accepted; validate against total | preflight impossible |
| R3 | High | thermal check absent before lab launch; reject hot reading | preflight hot |
| R4 | Medium | boolean measurement accepted as time; numeric validation | preflight invalid_time |
| R5 | High | available RAM can exceed installed RAM; validate bounds when total supplied | preflight ram |
| R6 | High | hard-linked resource lock allowed; reject file aliases | resource_gate_rejects_hardlink |
| R7 | High | hard-linked SQLite state allowed; reject database and sidecar aliases | db_rejects_hardlink |
| R8 | High | negative reservation reduces minimum safe headroom; require nonnegative integer | watchdog_rejects_negative_reservation |
| R9 | Medium | calibration plan allowed mixed runtimes; bind same runtime/output | calibration_plan_rejects_mixed_runtime |
| R10 | Medium | trials with different prompt tokens could be ranked; reject noncomparable workloads | calibration_rejects_noncomparable_prompt_counts |
| R11 | High | Windows-labeled trial could recommend without resource evidence; require evidence | calibration_physical_evidence_required |
| R12 | Medium | invalid offline input type not validated; reject before work | invalid_offline_type_rejected_before_writes |
| R13 | Medium | bounded JSON reader opened non-file paths; reject non-regular files | bounded_json_rejects_directory |
| R14 | Medium | lifecycle accepted invalid/terminal transitions; enforce transitions | lifecycle_rejects_invalid_transitions |

Additional implementation tests cover inventory parser, global-resource evidence and rejection, worker tuning recipes/native argv binding, read-only setup planning, recovery-set snapshots/verification/restore/failure publication, scanner policy and report parsing, and native environment allowlist. A real Windows runtime is not available. Upstream pinned `common/arg.cpp` was directly inspected for `--n-gpu-layers`, `--threads`, `--batch-size`, `--ubatch-size`, `--cache-type-k/v`, `--flash-attn`, `--fit`; no upstream source modification was necessary.

## Phase acceptance matrix

| Requirement | Status and evidence | Remaining work |
|---|---|---|
| P1: telemetry validation and preflight | Executed fixture tests; native Linux host inventory | Complete native WDDM budget/adapter coverage and physical verification |
| P1: bounded executable worker parameter search | Implemented, recipe/argv/profile contract tests; existing supervised lab integrated | Actual Windows trial execution; adaptive search beyond fixed one-axis sweeps; native quality/prefill evaluation |
| P1: measurement-backed calibration | Actual adapter records baseline/minimum global headroom, sample count and maximum gap; fixture-tested rejection | Automatic safe-ceiling discovery, process-specific WDDM, populated-context validation, actual GPU measurements; global deltas cannot justify lowered ceilings |
| P1: resource admission | Existing ledger/governor/watchdog and host locks retained; lock/validation regression tests | Cross-workload reserve estimation, full WDDM enforcement and policy-based safe degradation |
| P2: local setup plan and preflight | Actual read-only CLI; local artifacts verified before expensive build | Unified resumable installer, dependency locks/prebuilt provenance, automatic calibration activation, Windows bootstrap/client config |
| P3: lifecycle | Transition checks and startup callback; real cooperative subprocess from original suite | Detached supervisor, restart/repair/uninstall, explicit recovery workflow; Windows startup untested |
| P3: offline recovery sets | Actual SQLite snapshot, digest verification, separate restore, invalid input and failed publication cases | Whole-installation consistent backup, schema migration framework, installed-runtime upgrades and rollback |
| P4: environment and state boundaries | Allowlisted native process environment, hard-link rejection and bounded JSON guards | OS-level sandbox, ACL enforcement, native dependency inventory, live vulnerability scan, owner release signature |
| P4: scanner adapter | Missing scanner/authorization and report parser fixture tests | pip-audit not installed; no live scan executed; no vulnerability-free claim |
| P4: intelligence pillars | Existing tests retained; no new intelligence features claimed in this increment | Multilingual syntax, semantic memory, advanced research, ZCode/MCP live integration |
| P5: regression and qualification | Native sqlite-vec built, baseline/targeted/final logs; existing CI retained | Hosted CI execution, representative autonomous tasks, comparative benchmark suite, expanded software qualification orchestration |

## Design decisions and limitations

- Keep existing reviewed budgets and single-generation runtime. No automatic activation of tuned configurations or WDDM substitution. Candidate selection uses fixed workload, median end-to-end rate and existing tie-breakers. It does not establish quality parity across cache types or general optimality.
- Global available memory sampling can miss transient peaks and includes unrelated processes. A large observed decline can safely flag a suspect ceiling but a small observed decline is not proof of fit. Physical measurement is excluded, not marked passed.
- Explicitly review quiescence before multi-database recovery. No cross-database atomicity or whole-installation completeness is claimed. Restored bundles are independent, not automatically activated. State and backups remain operator-owned sensitive files.
- The reduced native environment limits inherited credentials, not access to files or network under the same user account. Windows ACL and sandbox validation remain pending.
- Scanner is an explicit opt-in subprocess adapter. No scanner installation or live scan was done; optional network request requires authorization. No release-owner key was created. The package remains unsigned.
- This is a bounded development increment, not full five-phase acceptance. Phase 1 revalidation has fixture/native-software evidence only, not hardware qualification. The larger missing capabilities above remain open, including substantive software work.

See `docs/V0162_OPERATIONS.md` for exact command interfaces. Original test files are byte-for-byte unchanged.

## Final executed verification

Complete final isolated regression run: 577 passed, 1 platform-specific skip, zero failures, exit 0 across 29 modules. 35 new cases, 14 targeted baseline failures all pass. All 28 original test modules unchanged. Actual scanner CLI failed closed because pip-audit is unavailable.
