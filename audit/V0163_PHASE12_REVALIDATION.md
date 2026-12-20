# v0.16.0-dev3 — Phase 2 implementation and Phase 1 revalidation

## Baseline and scope

Input: `ALIE_v0.16.0-dev2_Worker_Tuning_Operational_Revalidation.zip`, SHA-256 `fcb84633fea2a0a38288b80cdc05b99bc69388fa6171fd9366755014fb230c6b`. All 394 manifest entries matched. Fresh isolated baseline: 577 passed, one platform-specific skip, exit 0, 29 modules. The original package and its 29 test files and both bundled upstream archives are unchanged. Native sqlite-vec was compiled from the bundled source and exercised in SQLite (see `v0163-native-vec.json`). Python 3.13.5/Linux. No CUDA device, native Windows, PowerShell parser/runtime, actual model downloads or publisher signing identity was used. Physical testing is excluded as requested. No new mandatory dependency, database migration, LLM or permanent service was introduced.

## Issue and capability register

All 19 targeted cases fail on the unchanged dev2 source (`v0163-witness-before.txt`) and pass in dev3 (`v0163-witness-after.txt`, then the final isolated suite). Two are explicitly missing-interface witnesses, not a claim of an existing API failure. Tests use actual temporary filesystem paths, locks, hashing and asyncio threads; native builds, network acquisition, physical hardware and runtime launch are controlled fixtures.

| ID | Priority | Root cause / correction | Test witness |
|---|---|---|---|
| I01 | High | Earlier native component completion not retained across later build failure; independently checkpoint each verified component | resume_after_second_native_build_failure |
| I02 | Medium | Repeat setup required build tools and 12 GiB reserve despite verified installed native components; reverify and reuse | repeat_setup_without_build_tools_reuses_staged_bytes |
| I03 | High | Lost receipt silently reset over existing runtime; fail closed | install_missing_receipt_fails_closed |
| I04 | High | Malformed receipt overwritten; preserve original state and reject | invalid_receipt_preserved |
| I05 | High | Damaged staged runtime detected only after starting build work; early byte and inventory verification | resume_rejects_tampered_runtime_without_rebuild |
| I06 | High | Native reuse lacked current hardware/catalog binding; reject drift | resume_rejects_changed_host |
| I07 | High | Direct Python setup ignored incomplete bootstrap marker; require wrapper recovery | bootstrap_marker_blocks_direct_setup |
| I08 | High | Missing explicit cooperating bootstrap handoff contract; require marker | bootstrap_handoff_requires_marker |
| I09 | High | A downloader success flag could publish a model manifest with missing bytes; independently verify final artifacts | download_success_flag_cannot_publish_missing_weights |
| I10 | High | Hard-linked model/native file accepted by verifier; reject aliases | hardlinked_artifact_rejected |
| I11 | Medium | Fully verified local download still contacted remote metadata; reuse pinned bytes locally | cached_download_no_network |
| I12 | High | Invalid downloaded bytes left at final artifact path; stage privately and verify before rename | download_stages_and_verifies_before_publish |
| I13 | High | Startup did not check explicit unqualified flags; check before hardware access | launch_refuses_receipt_claiming_approval |
| I14 | High | Missing managed startup path for exact reviewed tuning profile and settings; bind installed host, manifest, recipe, context and output | tuned_profile_bound_to_managed_start |
| I15 | High | Duplicate sample timestamps accepted; reject non-increasing observation time | calibration_rejects_duplicate_or_large_sample_gap[100] |
| I16 | High | Unbounded sample gaps accepted; enforce 5-second maximum | calibration_rejects_duplicate_or_large_sample_gap[106] |
| I17 | High | Calibration baseline could start below reserve; reject | calibration_baseline_reserve_rejected |
| I18 | High | Report validator accepted sparse evidence; enforce interval contract | calibration_report_rejects_sparse_evidence |
| I19 | High | Concurrent watchdog calls could overlap sampler and reorder trace; serialize reads | watchdog_serializes_sampler_calls |

Additional changes not claimed as independently executed Windows behavior: root prepared-offline wrapper, shared bootstrap/setup lock handoff, reparse point checks, optional profile selection/independent core completion, reviewed-profile launcher. Cold/warm/decode ceilings must be positive for the worker startup path. Calibration observes listener startup as well as the existing runtime monitor. Source and runtime remain pinned; no arbitrary native command from a profile is allowed. A model download stages to a per-candidate private directory, uses the existing download adapter and cooperating file lock, validates bytes and publishes via same-volume rename. Partial transport caching depends on the upstream downloader. Existing invalid completed staged bytes require explicit operator repair. No silent deletion.

The first integrated run caught an original manifest-drift test that expects manifest validation before hardware access. Corrected the validation order: explicit invalid qualification flags reject immediately, the manifest is checked, then missing flags reject before hardware access. All 12 original master-audit tests and all 19 new tests passed in the focused recheck. The final isolated suite is a fresh run after that correction; see `v0163-regression-final.txt`. No existing test assertions were changed.

## Phase acceptance

| Workstream | Evidence and status | Remaining software/qualification requirement |
|---|---|---|
| P1: hardware inventory/admission | Existing regression preserved; no false physical claims | General hardware profiles and process-specific WDDM adapter; actual telemetry integration |
| P1: calibration execution and safety | Controlled fixture execution; baseline/gap checks, serialized observations, startup monitoring | Automatic safe incremental ceiling discovery; comprehensive process-specific budgets; full workload/quality qualification |
| P1: worker tuning and configuration | Existing six axes retained; reviewed immutable profile/settings bind to managed startup | Multi-axis adaptive search, measured ceilings and broader populated-context/coding fixtures; no automatic activation |
| P1: software freeze | Not approved for the entire phase | Physical test exclusion does not make missing software complete. Do not freeze whole Phase 1 until remaining contracts are implemented and reviewed |
| P2: resumable native staging | Controlled failure/retry and reuse; verified source/runtime identity, individual file hashes and exact inventory; no rebuild when both verified | Complete installed-runtime compatibility and migration across changed host/driver/catalog, verified prebuilt distribution |
| P2: model acquisition | Actual fixture staged bytes, failed publication and cached reuse | Real HF interrupted transfer and multi-shard target verification, local cache metadata and storage limits |
| P2: bootstrap/offline | Python marker/lock and offline policy tests; wrapper implemented but not run or parsed on Windows | Cross-entry-point Windows file-sharing validation, fully resumable dependency/bootstrap workflow and verified wheelhouse |
| P2: optional profiles | Root launcher makes semantics opt-in, DualPreparation independent, core success marker removed before optional setup; Windows unexecuted | Actual separate optional setup qualification; complete client configuration and recovery |
| P2: calibration and startup | Profile-based managed startup with fixture; no automatic qualification | Automatic installation-to-calibration orchestration based on actual safe ceilings |
| P3: lifecycle and recovery | Regression retained; reviewed worker profile path uses existing managed foreground lifecycle | Complete detached supervisor, migration framework, installed-runtime upgrade and rollback, whole-installation backup |
| P4: security and intelligence | Hard-link and receipt defenses; existing native environment and research policy retained | OS ACL/sandbox, live dependency scanning, multilingual syntax, semantic memory, advanced research and live integrations |
| P5: qualification | Native sqlite-vec, original and new regression modules, CLI smoke, release integrity | Hosted CI, physical and representative task benchmarks, comparative benchmark infrastructure, full acceptance |

## Tradeoffs and decisions

- No guessed resource ceilings or WDDM substitutions; the reference hardware remains RTX 3060/Windows. Global sample decline cannot prove safe fit, and the stronger evidence validation is deliberately conservative. Advisory results never grant production authority.
- Existing source restoration and native precheck are still repeated for correctness. The installer binds checkpoints to host identity, driver, catalog, native pin and backend; this can reject otherwise compatible driver updates until reviewed. The read-only setup planner remains conservative and may report missing toolchains even if the subsequent installer can reuse all staged native components. No claim of universally idempotent dependency installation.
- Wrapper uses the existing installer rather than a competing implementation. Semantic dependencies are now opt-in, and DualPreparation no longer implies knowledge or Internet acquisition. Prepared offline operation excludes optional knowledge installation; requires an already prepared Python environment. PowerShell code and Windows lock behavior have not been executed here. Static path guards are not ACL protection against hostile local writers.
- The model-download lock coordinates callers using this code, not arbitrary third-party writes to the same directory. The source root and work root must be private and operator-owned. No real external downloader was executed; the staged download test simulates a corrupt transfer followed by an explicitly corrected complete staged file.
- Scope is a partial implementation checkpoint. The physical test exclusion is preserved, but substantive software gaps remain in Phase 1 and Phase 2 and the other three phases. No production approval or completed-phase claim.

## Final executed verification

Final isolated regression run: 596 passed, 1 platform-specific skip, zero failures, exit 0 across 30 modules. The 29 original test files and two bundled source archives match the dev2 manifest byte-for-byte. All 106 first-party/test Python files parsed successfully. A local read-only `setup-plan` CLI probe returned missing Windows prerequisites without creating its requested work directory. `version`, `start --help` and legacy setup help were invoked successfully. PowerShell parsing and native Windows behavior were not executed.
