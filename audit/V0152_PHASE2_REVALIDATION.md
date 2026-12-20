# ALIE v0.15.0.dev2 — Phase 2 revalidation

## Scope and baseline

The supplied v0.15.0-dev1 source archive was preserved. This is a separate development increment focused on Phase 2. The earlier five-phase specification and acceptance register remain authoritative for unfinished work. The initial Phase 2-focused baseline was 61 passed and one native-vector skip. Native sqlite-vec was subsequently rebuilt from the pinned source on Linux. The existing Windows-only qualification gate remains open. No real model weights, external ZCode client or Windows GPU were available in this execution environment. No mandatory dependencies or resident services were added.

## Reproduced findings and changes

| ID | Finding | Correction | Witness |
|---|---|---|---|
| P2R-01 | Orphaned agent history could be reused under a recreated checkpoint | Refuse create when that identity has archived/event history | test_orphan_checkpoint_not_recreated |
| P2R-02 | Missing intermediate journal event not detected | Verify contiguous unique revision inventory | test_missing_middle_event_detected |
| P2R-03 | Response usage check counted actual output but not reserved output | Enforce prompt + reserved output within context, and actual output within reserve | test_commit_enforces_requested_output_reserve |
| P2R-04 | Compaction proposal accepted absent usage | Require complete valid usage and reserve | test_compaction_proposal_requires_usage |
| P2R-05 | A proposal could return after another actor mutated the checkpoint | Check the current revision again after inference; apply remains CAS checked | test_compaction_proposal_checks_revision_after_inference |
| P2R-06 | Corrupt previous archive did not stop a new compaction | Verify historical archive digests before plan/apply | test_corrupt_archive_blocks_further_compaction |
| P2R-07 | Command file could be read through linked ancestor | Check complete path and regular file | test_command_file_link_ancestor_rejected |
| P2R-08 | Strict selection reduction left a context rejection latched | Allow an explicit reduced-evidence replan | test_memory_selection_reduction_allows_context_replan |
| P2R-09 | No reviewed retirement without replacement | Explicit retirement retaining original record and provenance | test_reviewed_memory_retirement_keeps_original |
| P2R-10 | Resolve scanned all archive records for each reviewed claim | One traversal for selected claims and provenance | test_resolve_scans_archive_once |
| P2R-11 | Recall could return more than the supported selection budget | Suggest bounded selectable IDs without silently selecting | test_recall_offers_selectable_evidence_budget |
| P2R-12 | Absent standalone identifiers matched unrelated numeric fragments | Exact case-folded identifier route abstains | test_absent_exact_identifier_abstains |
| P2R-13 | No lifecycle review inventory or shared-source review hints | Read-only inventory with active/superseded/retired states; candidates not semantic contradictions | test_memory_inventory_and_review_candidate_is_not_contradiction |
| P2R-14 | No explicit output-budget reduction after context rejection | Reviewed monotonic decrease, immutable original ceiling and native admission retained | test_explicit_output_budget_replan_keeps_original_config |

Ten are defects or inefficiencies, four are missing capability cases (retirement, selectable evidence hint, inventory, explicit output reduction). The initial 11 witnesses failed before their fixes; the identifier and two later lifecycle cases also failed before their respective changes. All 14 now pass. These are regression and capability tests, not a guarantee of absence of additional defects. The archive-scan witness counts four traversals before and one after, not a measured four-fold wall-clock improvement.

## Memory evaluation

The reproducible fixture in `v0152-memory-evaluation-runner.txt` creates real SQLite state, 31 synthetic conversation turns (62 messages), six reviewed compaction cycles, and two other isolated agents. It verifies all 60 archived messages and two active messages equal the originals, verifies governed constraints in the assembled request, and executes 100 labelled identifier queries. The 60 positive and 40 negative cases (including cross-scope markers) are deliberately narrow, synthetic, and not an independent semantic relevance benchmark. Inference replies and usage are controlled fixtures. No actual token savings or model quality is measured.

| Metric | Before strict identifier correction | After |
|---|---:|---:|
| Positive top-1 | 60/60 | 60/60 |
| Negative abstention | 10/40 | 40/40 |
| Median recall latency (single local run) | 11.63 ms | 10.20 ms |

Full original transcript: 105,463 serialized bytes; active transcript after compaction: 3,403 bytes; assembled request after a selected archived memory and new user instruction: 6,265 bytes. These are distinct serialized objects, not comparable tokenizer measurements or physical VRAM savings. All original messages are preserved. The summaries are synthetic; this does not establish lossless semantic compression. Re-run with `PYTHONPATH=. python audit/v0152-memory-evaluation-runner.txt`. Raw cases and timings are in the two JSON evaluation files.

## Phase 2 acceptance matrix

| Requirement | Evidence and disposition |
|---|---|
| Working memory / checkpoints | Verified in SQLite regression and restart scenarios; orphan and revision integrity fixes added |
| Episodic recall / scope | Verified on controlled archival and cross-agent/workflow fixtures; lexical exact-identifier quality verified on synthetic cases |
| Reviewed semantic and procedural records | Explicit review, provenance, selection, supersession and retirement tested; real semantic truth not established |
| Governed constraints | Existing preservation tests and six-cycle fixture pass; no native full-model adherence evidence |
| Memory lifecycle / consolidation | Reviewed promotion, supersession, retirement and inventory work; automatic semantic deduplication/consolidation, expiry policies and secure deletion remain unimplemented |
| Contradiction review | Shared-original-source candidate groups, explicitly unverified; automatic semantic contradiction detection and resolution remain open |
| Context budgeting | Request byte limits, actual usage checks, output reserve, explicit evidence reduction and output-budget reduction verified; existing native admission preserved; adaptive native-token allocation and real compression benefit remain open |
| Compression / reconstruction | Original bytes and archive hashes checked; stale and invalid-usage proposals rejected; full-model semantic preservation unqualified |
| Worker/architect orchestration | Existing explicit worker-only/dual contracts and handoff/recovery regressions revalidated; no automatic model substitution; actual escalation quality and physical switching remain unqualified |
| ZCode context ownership | Contract remains explicit and documented; real ZCode client not available; live integration remains open |
| Long-running autonomous engineering | No real-model end-to-end benchmark or sustained task test in this increment |

## Other phases

The complete cross-phase test suite is run using the existing isolated test runner and compiled native vector extension. This checks regression compatibility in the implemented software, not closure of every phase. Phase 1 still needs measured WDDM/calibration and OS-level isolation, among other items. Phase 3 still needs representative multilingual/semantic retrieval quality. Phase 4 still needs live ZCode/MCP/provider integration and research orchestration. Phase 5 still needs complete native Windows installation, lifecycle management, physical benchmarking and soak testing. See `V015_PHASE_ACCEPTANCE.md` for the wider outstanding register.

## Operational notes

No SQLite table layout change. New optional checkpoint fields are understood by this release; older readers may ignore them. Back up the complete agent database and never downgrade against new state without restoring the corresponding pre-upgrade backup. Retired records remain in the store, and original archived messages remain untrusted searchable evidence. Hashes and journal continuity are not a cryptographically authenticated audit chain. Native context validation still applies; no bypass or additional generation concurrency. The release remains a lab/development build, not production-approved.

## Final verification result

Complete isolated regression suite: 445 passed, one platform-specific skip, zero failures; exit code 0, across 22 modules. This comprises the 431 existing passing tests and 14 new Phase 2 witnesses. Native vector extension supplied from the actual Linux C build; the Windows-specific test remains skipped. Raw output: `v0152-regression-final.txt`. The previous source archive was retained unchanged; all original manifest paths are still present. No upstream source archives were modified.
