# ALIE v0.15.0.dev1 — five-phase development checkpoint

## Status
Original supplied v0.14.1 archive: preserved. The 300 original manifest entries
were independently checked for byte size and SHA-256. All first-party text files
were inventoried and read programmatically; focused manual review covered the
changed execution paths. This is not an exhaustive independent code or upstream
security audit.

Original regression: the initial environment run yielded 412 passed, 3 failed,
1 skipped. Failures were an inherited Python startup hook and two native
extension permission failures. Disabling the startup hook and recompiling the
reviewed sqlite-vec source allowed the affected baseline tests/modules to pass.
Updated regression: 415 existing tests passed, 1 Windows-specific skip; all
16 added regression/capability tests passed. The M4 and final integration
modules were rerun after the final workflow/evaluation changes. See raw logs.
An interim run caught three not-yet-implemented capability cases; their final
rerun passed. No passing result inferred from that interim run.

## Issue register

| ID | Severity | Reproduced condition or capability gap | Implementation | Evidence |
|---|---|---|---|---|
| P1-01 | P0 | Missing ledger control silently reset | ledger.py: refuse missing state | test_ledger_missing_control_is_not_reinitialized |
| P1-02 | P0 | Missing operation table recreated | ledger.py: complete storage domain and transactional creation | test_ledger_missing_table_is_not_recreated |
| P1-03 | P1 | Existing empty agent DB recreated | agent_store.py: exclusive creation vs reopen | test_existing_empty_agent_db_is_not_recreated |
| P1-04 | P1 | Existing empty knowledge DB recreated | knowledge_store.py: exclusive creation vs reopen | test_existing_empty_knowledge_db_is_not_recreated |
| P1-05 | P0 | Missing workspace identity rebound | knowledge_store.py: fail closed | test_missing_knowledge_identity_is_not_rebound |
| P1-06 | P1 | Linked config ancestor accepted | knowledge_cli.py: ancestor validation | test_bounded_json_rejects_linked_ancestor |
| P1-07 | P1 | Model acquisition resolved aliases before network | model_fetch.py: pre-network alias checks | test_model_fetch_rejects_alias_before_network |
| P2-01 | P2 | Scattered tokens outrank exact snake_case identifier | memory_recall.py: deterministic exact-identifier priority | test_memory_exact_identifier_beats_scattered_terms |
| P2-02 | Feature | Complex workflow requires architect | m4_workflow.py, cli.py: explicit worker-only route and export | test_worker_only_complex_workflow_has_explicit_model_contract |
| P3-01 | P2 | Repeated physical reads for same source | knowledge_freshness.py: per-call verification cache, final stat checks | test_live_freshness_reads_same_source_once |
| P3-02 | Feature | Negative queries rejected by evaluator | knowledge_eval.py: separate abstention accuracy | test_retrieval_evaluation_separates_abstention_from_positive_ranking |
| P3-03 | Feature | Evaluation capped at 100 cases | knowledge_eval.py: bounded 256-case support | test_retrieval_evaluation_supports_200_cases |
| P4-01 | P2 | Duplicate normalized research discoveries waste acquisition slots | research_plan.py: normalize and deduplicate | test_research_deduplicates_normalized_discovery |
| P4-02 | P1 | Recognized credential patterns in discovery metadata | research_plan.py: filter metadata | test_research_drops_credential_metadata |
| P4-03 | P1 | Direct provider returns credential-bearing snippets | knowledge_web.py: filter complete metadata before truncation | test_direct_provider_rejects_credential_snippet |
| P5-01 | P2 | Doctor crashes on hardware probe errors | operations.py: structured blocked check | test_doctor_reports_hardware_probe_failure |

Severity is a conservative engineering prioritization, not a CVSS score.
There are 13 reproduced defects/inefficiencies and 3 feature acceptance
gaps. All 16 tests failed on the original version and passed on this increment.

## Phase acceptance matrix (increment level, not full master-program closure)

| Area | Status | Evidence or next required work |
|---|---|---|
| 1.1 resource governor | Partial | Existing admission preserved; real WDDM/DXGI and bounded calibration still required. |
| 1.2 performance | Partial | Per-call source read reuse tested (3 to 1); comprehensive pipeline profiling remains. |
| 1.3 security | Partial | Storage/path/research fixes verified; OS isolation, supply-chain audit, full threat-model qualification remain. |
| 1.4 maintainability | Partial | Targeted changes; no new mandatory dependency; full migration framework, architecture checks, CI and SBOM remain. |
| 1.5 recovery | Partial | Fail-closed initialization tested; broader disk-full, power loss, Windows process cleanup and live upgrade recovery remain. |
| 2.1 memory | Partial | Identifier ranking improved; consolidation, semantic conflicts and lifecycle evaluation remain. |
| 2.2 context assembly | Partial | Existing native budgeting preserved; unified dynamic allocation not implemented here. |
| 2.3 memory evaluation | Partial | Regression witnesses; real model and representative long-horizon quality still open. |
| 2.4 reasoning | Partial | Explicit worker-only workflow verified with fixtures; real model quality and autonomous execution unverified. |
| 2.5 ZCode ownership | Partial | Existing contract preserved; live client unavailable. |
| 3.1–3.3 retrieval | Partial | Existing AST/FTS5/vec retained; read reuse and 200-case narrow smoke evaluation; multilingual relationships and semantic quality remain. |
| 3.4 indexing | Partial | Existing Git sync preserved; automatic sync and branch-aware qualification open. |
| 3.5 documents | Partial | Existing parsers retained; structured citation quality, OCR, OS isolation remain. |
| 3.6 evaluation | Partial | 160 AST-derived positive + 40 synthetic negative cases executed; independent representative corpus remains. |
| 4.1–4.2 research | Partial | Duplicate/metadata defenses tested; provider failover, live provider, query refinement, egress sandbox remain. |
| 4.3 MCP | Blocked for live test | Existing adapter retained; reviewed SDK/client required. |
| 4.4 ZCode | Blocked for live test | Worker-only exports tested; actual ZCode integration remains. |
| 4.5 coordination | Partial | Existing queue and workflow limits retained; broader failure cases and real tasks remain. |
| 4.6 autonomous task evaluation | Open | No real full-model coding benchmark performed. |
| 5.1 installation | Partial | Doctor hardened; existing scripts retained; clean native Windows setup must be tested. |
| 5.2 calibration | Open | No actual measured automatic calibration. |
| 5.3 profiles | Partial | Existing profiles retained; independent capability qualification open. |
| 5.4 management CLI | Partial | Existing CLI plus worker-only routing; full lifecycle CLI remains. |
| 5.5 upgrade/rollback | Partial | Existing source staging and snapshots retained; live migration/upgrade/rollback not qualified. |
| 5.6 observability | Partial | Structured hardware probe failure; WDDM and sustained telemetry remain. |
| 5.7 physical benchmark | Blocked | Actual target GPU, weights and Windows host absent. |
| 5.8 competitive benchmark | Open | Equivalent model/hardware comparisons not executed. |
| 5.9 documentation | Partial | Increment guide and evidence supplied; complete operational documentation/CI review remains. |

No phase is fully closed. No score increase or production approval is warranted
solely on the basis of this increment. No model weights or generated binaries
are shipped in this source archive; the native extension was compiled locally
for testing and its result is recorded.

## Retrieval benchmark

The fixture in `v015-retrieval-cases.json` freezes source hashes and 200 queries.
All 66 ALIE Python modules are indexed using actual SQLite and FTS5; labels for
160 queries derive from AST definitions unique to a source file; the 40 negative
queries are synthetic absent identifiers. This is an intentionally narrow,
non-independent exact-symbol test; it does not establish broad relevance,
semantic embedding quality, multi-language quality, or full-model task success.

| Mode | Recall@10 (positive) | MRR@10 (positive) | nDCG@10 (positive) | Abstention accuracy | Median latency |
|---|---:|---:|---:|---:|---:|
| Lexical | 91.25% | 0.5140 | 0.6102 | 100% | 8.04 ms |
| Adaptive | 100% | 1.0000 | 1.0000 | 100% | 50.66 ms |

Adaptive retrieval uses the existing symbol and relationship route; this is
a same-version mode comparison, not evidence of a version-to-version quality
improvement. The benchmark demonstrates the importance of retaining cheaper
lexical paths. Per-call source read reuse is an operation-count result, not
a measured wall-clock speedup.

Reproduce from the release root with the same Python dependencies:
`python audit/v015-retrieval-runner.txt` with the release root on PYTHONPATH.
The runner refuses changed source bytes rather than evaluating a stale fixture.

## Remaining release blockers
Physical Windows/CUDA/WDDM execution, actual worker and optional architect,
measured safe calibration, comprehensive security isolation, supply-chain scan,
representative semantic/multilingual retrieval, real ZCode/MCP and live research,
upgrade qualification, 30 real engineering tasks and sustained soak tests.
Do not enable browser automation or promote the lab without the required
qualification evidence.
