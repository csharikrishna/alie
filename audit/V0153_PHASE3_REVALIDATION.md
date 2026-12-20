# ALIE v0.15.0.dev3 — Phase 3 revalidation

## Scope, evidence and constraints

Original dev2 release was preserved. All 330 listed manifest files matched sizes and SHA-256. Initial focused baseline: 66 passing tests with rebuilt native sqlite-vec. This is a knowledge and retrieval engineering increment, not closure of the five-phase program. All original first-party files and tests remain present. No additional mandatory runtime dependencies, resident services, schema migration or model downloads. Linux/Python 3.13 was used; the native vector recipe rebuilt the pinned C snapshot and verified cosine distance. No Windows CUDA qualification, live ZCode/MCP client, FastEmbed weights, or multilingual Tree-sitter packages were available. Existing hardware and security gates remain intact.

## Confirmed issues, reproductions and fixes

All 18 witnesses in `v0153-witness-before.txt` fail against dev2 and pass in dev3. Other new cases exercise expanded features and guardrails (30 new cases total). IDs below map to tests in `tests/test_phase3_revalidation.py`.

| ID | Finding | Correction | Witness |
|---|---|---|---|
| P3R-01 | Existing ingestion could accept a missing chunk set | Verify complete expected chunks | test_reingest_rejects_missing_chunk |
| P3R-02 | Existing source metadata not verified on reuse | Compare identity fields and raw/extracted content | test_reingest_rejects_corrupted_source_metadata |
| P3R-03 | Active embedding input could omit missing chunks | Check complete immutable inventory before returning chunks | test_active_chunks_rejects_incomplete_set |
| P3R-04 | Adaptive evidence omitted JSON array overhead | Account for delimiters, add serialized_evidence_bytes | test_adaptive_array_budget_counts_delimiters |
| P3R-05 | Adaptive cross-route exact duplicate content | Suppress exact content repeats; dedicated symbol route remains available | test_adaptive_deduplicates_exact_text_across_sources |
| P3R-06 | Nonexistent compound identifier matched fragments | Exact compound identifier filtering for nonsemantic adaptive retrieval | test_adaptive_absent_identifier_does_not_return_partial_words |
| P3R-07 | Line-only symbol lookup could cite whitespace on long lines | Use AST UTF-8 byte-column to character-span conversion | test_symbol_lookup_points_to_definition_on_long_line |
| P3R-08 | Line-only relationships could cite incorrect slices | Select chunk containing actual syntax reference | test_relationship_points_to_call_on_long_line |
| P3R-09 | Duplicate active FTS rows undetected on re-ingestion | Compare expected lexical inventory | test_duplicate_fts_rows_do_not_distort_rank_or_reingest |
| P3R-10 | Unchanged Git sync accepted damaged chunks | Verify existing source index on reuse | test_sync_unchanged_checks_chunk_integrity |
| P3R-11 | Empty DOCX cells produced separator-only evidence | Require meaningful extracted content | test_empty_docx_table_is_not_evidence |
| P3R-12 | Real text resembling a generated page label rejected | Track generated labels separately from document text | test_marker_like_document_text_is_real_evidence |
| P3R-13 | Recognized raw credentials dispatched to parser | Reject before worker invocation | test_credentials_rejected_before_document_worker |
| P3R-14 | Adaptive retrieval could return versions not jointly active | Verify assembled evidence in one DB snapshot | test_adaptive_rejects_version_changed_between_routes |
| P3R-15 | Inconsistent FTS row could retrieve unrelated content | Verify candidates against canonical chunks/title | test_search_rejects_fts_content_mismatch |
| P3R-16 | Embedding reuse ignored older eligible source versions | Search bounded same-lineage same-model exact text across history | test_vector_reuse_across_multiple_historical_versions |
| P3R-17 | Uppercase Python extension gave incorrect parser identity | Shared case-insensitive classification | test_uppercase_python_uses_same_parser_identity |
| P3R-18 | Partial word noise could crowd out exact identifier before filtering | Apply exact phrase and identifier filtering ahead of top-K | test_exact_identifier_filter_happens_before_top_k |

## Additional capabilities

- Shared text allowlist adds shell/PowerShell, JSON/YAML/TOML/INI/CFG, XML/HTML/CSS and other common code extensions to explicit local/Git ingestion. Non-Python remains text-only, not a multilingual AST engine. Three config assignment witnesses check the new conservative sensitive-key filter. The filter is incomplete by design, may block placeholders, and is not a general secret scanner. No automatic external disclosure is introduced.
- New `verify-index` operator-only CLI action uses SQLite read-only URI and query-only mode, never initializes a missing database and never silently repairs data. Audits SQLite structure, foreign keys, source hashes/identity, expected chunk inventories, active lexical coverage, symbol records and embedding size/normalization. It cannot establish FTS internal posting integrity exhaustively, provenance authenticity, live working-tree freshness, or semantic quality. Existing schema remains unchanged.
- Syntax robustness includes explicit line continuation handling. Citation spans use immutable stored extracted source, not inferred semantic dependency resolution. Exact duplicate adaptive content is suppressed; distinct indexed definitions can be retrieved using `symbol_lookup`.
- Evidence array budget is actual JSON serialized result-array bytes. Envelope fields are additional, and native token admission remains necessary. Final active DB snapshot prevents mixed versions during assembly; updates after that snapshot are still possible. Optional live filesystem verification is not a filesystem lock or sandbox.
- No unqualified browser, semantic model, OCR or resource gate was activated.

## Regression execution

The complete isolated module run (`v0153-regression.txt`) reports 475 passing tests, one Windows-specific skip and exit 0 (23 modules). The final read-only audit refinement was made while the isolated run was in progress; every module with a direct knowledge/agent integration impact was re-run after that change (`v0153-final-focused.txt`: 166 passing tests). The new Phase 3 module was also run on final code (`v0153-witness-after.txt`: 30 passed). No existing test files were edited. Reproduce on Linux using the existing reviewed native recipe, `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 ALIE_TEST_VEC_EXTENSION=/absolute/vec0.so python -m pytest -q tests/test_phase3_revalidation.py`, and then the same environment for each `tests/test_*.py` separately. The Linux native binary is not shipped or a qualified Windows binary.

## Retrieval evaluation

The historical 200-query fixture hashes bind to dev1, not dev2, because five Phase 2 files changed. The runner loads exact original bytes from the dev1 archive, checks all 66 hashes, and uses the same frozen data with both versions of retrieval. The second corpus is a small hand-labelled synthetic mixed text set (16 sources, 16 positive and 14 negative queries), not an independently annotated multilingual semantic benchmark. See `v0153-retrieval-runner.txt`, `v0153-mixed-cases.json`, and raw JSON reports. Both modes use real SQLite. No embeddings/LLM are used by these benchmarks.

| Metric | Dev2 adaptive | Dev3 adaptive |
|---|---:|---:|
| Frozen Recall@10 | 100% | 100% |
| Frozen MRR@10 | 1.00 | 1.00 |
| Frozen nDCG@10 | 1.00 | 1.00 |
| Frozen negative abstention | 40/40 | 40/40 |
| Frozen median latency | 15.79 ms | 14.97 ms |
| Mixed Recall@3 | 100% | 100% |
| Mixed MRR@3 | 0.9583 | 1.00 |
| Mixed nDCG@3 | 0.96875 | 1.00 |
| Mixed negative abstention | 7/14 | 14/14 |
| Mixed median latency | 1.91 ms | 1.52 ms |

Timing is a single local run and may be affected by the contemporaneous regression process. An earlier comparison before the final exact candidate optimization measured a modest slowdown (19.14 to 22.60 ms). No general throughput claim is made. The mixed set deliberately exercises partial-identifier false positives; lexical baseline remains 50% negative abstention, adaptive achieves 100% on this limited corpus. The frozen positive Recall@10 for plain lexical search remains 91.25% in both versions. No representative semantic recall/precision, real-model inference or physical GPU memory numbers are claimed. Historical vector reuse witness uses actual stored numeric fixture vectors: two reusable chunks across two previous versions versus one previously; this is not a semantic model benchmark.

## Phase 3 acceptance matrix

| Requirement | Evidence and disposition |
|---|---|
| Source identity and citation integrity | Real SQLite regression, exact spans, hashes and complete chunk checks; explicit index audit |
| Lexical FTS/BM25 | Native SQLite, candidate integrity and exact compound identifier route exercised |
| Hybrid retrieval | Native sqlite-vec rebuilt and tested with controlled vectors; real semantic retrieval remains unqualified |
| Code symbols and relationships | Python AST span witnesses, bounded syntax references; no verified cross-file semantic call graph |
| Multilingual repository understanding | Expanded text ingestion only; Tree-sitter grammars, cross-file semantic resolution and test/dependency graph still open |
| Versioned repository synchronization | Actual Git explicit tracked sync, changes/removals and damaged unchanged indexes tested; branch identity, automatic synchronization and watcher remain open |
| Incremental embeddings | Same-lineage exact reuse across source history; real FastEmbed weights unavailable, real throughput and quality pending |
| Documents | Actual PDF/DOCX/XLSX/PPTX extraction tests, empty content/credential checks; extracted-text line citations only, richer structural/page metadata and OCR pending |
| Evidence assembly | Serialized result-array budget, exact deduplication, final active snapshot and opt-in live freshness |
| Retrieval evaluation | Frozen 200 exact-identifier cases + 30 mixed synthetic text cases; representative independently labelled semantic/multilingual corpus still pending |
| Resource optimization | Deterministic exact filtering and multi-version reuse; no added dependencies, real hardware profiling still needed |
| Security | Existing app-level boundaries retained; no claim of OS sandbox or complete secret scanning |
| Knowledge database recovery | Existing backup/restore regressions and explicit logical audit; no automatic destructive repair |

## Cross-phase revalidation

All original 445 passing software tests are preserved; 30 new cases passed. Phase 1 core control/security tests, Phase 2 memory/agent tests, Phase 3 knowledge/document tests, Phase 4 research/managed-tool tests and Phase 5 release/install tests were exercised by the isolated suite. Regression success is not full phase closure. Phase 1 still needs WDDM, automatic calibration, comprehensive isolation and migrations. Phase 2 still needs semantic memory consolidation and real-model compression. Phase 3 remains partial for the items listed above. Phase 4 requires live providers, MCP/ZCode, bounded research orchestration and actual autonomous tasks. Phase 5 requires Windows installation and physical benchmarks/soak testing. Preserve the previous acceptance matrices and hardware safety gates.

## Release and upgrade

Use this as dev3, not as a production-qualified release. Back up agent, ledger and knowledge state before upgrading. The existing knowledge schema has no new columns. Use the new verify-index command against an existing private workspace DB; if inconsistent, investigate/restore a verified backup or rebuild separately. Source archive checksum/manifest verify internal consistency, not independently authenticated publisher identity. No real user models, secrets or generated environments are included.
