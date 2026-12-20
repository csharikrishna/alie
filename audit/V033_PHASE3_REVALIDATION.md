# ALIE v0.3.3 — Phase 3 engineering revalidation

## Scope and immutable baseline

Original v0.3.2 SHA-256 `ccff44a468659e134d8656e217e957022115ed8003b8c0aa9275f9b24f31f54b`; canonical manifest ID `55d7f9511ff6089bf944b425d58427d595aa429370d401bbad11c318e164cf39`, 496 manifest-listed files verified. Fresh unchanged baseline: 733 passed, 1 platform skip, 36 isolated modules, exit 0. All original test files and both upstream archives remain byte-identical. Phase 1 dedicated profiling modules and Phase 2 hardware, model, calibration, runtime, startup, launcher and qualification modules remain byte-identical. Shared resource_gate is intentionally extended in Phase 3, not a new admission policy. The native sqlite-vec library was rebuilt from pinned source (0.1.10-alpha.4, SHA-256 `88a7e926682cde30d724ca76e671ac9a92120d57a61df2ad1810b98e6d8aaec3`) and exercised. No mandatory dependencies added, no schema-version change, no model downloads or native GPU execution.

## Issue register and hostile review

| ID | Severity | Root cause and impact | Correction and evidence |
|---|---|---|---|
| P033-01 | P1 | Agent read actions and CLI construction used writer reservation; read could fail while another writer held RESERVED lock | Existing-only CLI open and read-only consistent transaction. Writer-held read regression and missing path rejection. |
| P033-02 | P1 | Workflow overview reloaded and revalidated each shared dependency checkpoint | One verification per node, bounded projection/status map, same snapshot. Count test and corruption/unknown dependency tests. |
| P033-03 | P1 | Quota verification traversed each storage table for scoped and global sums separately | Conditional aggregate per table; same quotas and transaction rollback, fewer statements. Small workloads can be slightly slower. |
| P033-04 | P1 | Agent reads retained separate lists of archive/event revision inventories | Paired ordered cursors, exact comparison and latest archive check; original history corruption regressions preserved. |
| P033-05 | P1 | Mandatory module import eagerly loaded JSON schema machinery even on text-only execution | Lazy import inside tool validation; missing/invalid schema still rejected. First tool incurs import delay. |
| P033-06 | P1 | Unchanged repository sync retained complete previous raw/body payloads simultaneously | Metadata-only inventory, fetch one source's exact bytes within existing snapshot, compare all existing hashes/indices. Extra SQL query per unchanged source. |
| P033-07 | P2 | Index verification materialized all actual rows as well as expected rows | Stream ordered actual rows against expected inventory; reject missing/extra/duplicate rows. Expected FTS sort remains. |
| P033-08 | P1 | Vector writes materialized all normalized BLOBs and rewrote identical rows | Generator + exact conflict predicate; late failure rolls back, full BLOB hash equivalence, zero changed rows on no-op. |
| P033-09 | P1 | Standalone knowledge indexing, vector publication and logical audit bypassed the Windows shared workload lock | Reuse cooperating gate with RAM/commit precheck; nested repository internal operations remain under outer gate. Real local lock fixtures, pressure rejection, release and no nested acquisition tests. |
| P033-10 | P2 | Need verified cleanup during repeated successful/failed DB reads | 80 success/failure loops plus 250 benchmark reads; no file descriptor growth in Linux tests. Not whole application leak proof. |

Ten selected witnesses fail on v0.3.2; they include performance invariants, missing existing-only/read interface and resource coordination rather than ten distinct correctness defects. All 18 new cases passed on final source. Original regression tests are not weakened. Quota aggregation uses exactly the same SQL length semantics and null handling. Overview does not retain full transcripts or share state between workspaces. SQLite read transactions never replace write/CAS transactions. Conditional vector UPDATE does not skip normalization or validation. The use of raw BLOB equality is exact, not semantic; changed bytes are still committed. No deletion, retention relaxation, unsafe cache, synchronous weakening or automatic retry was introduced.

## Before/after measurement protocol

Python 3.13.5 / SQLite 3.46.1 / Linux. Identical synthetic workloads with separate disposable databases, same local interpreter, 3 timed samples after warmup (vector-only: 7), separate traced-allocation measurements, digest equality. Initial paired benchmarks were performed on the incremental Phase 3 source prior to exact vector no-op predicate; final vector-only results supersede the preliminary vector case. Some benchmark execution overlapped regression or witness processes: timings are indicative shared-runner results, not statistically robust latency guarantees. Deterministic checkpoint counts, SQL change counts and exact output hashes are the strongest evidence. The raw measurements and actual query plans are packaged; no physical GPU or model measurements.

| Workload | v0.3.2 median ms | Phase 3 median ms | v0.3.2 traced peak KiB | Phase 3 traced peak KiB | Deterministic invariant |
|---|---:|---:|---:|---:|---|
| overview_16 | 25.832 | 2.126 | 93.17 | 75.60 | loads 64 → 16 |
| overview_32 | 69.523 | 4.628 | 160.20 | 82.72 | loads 224 → 32 |
| overview_64 | 268.292 | 8.191 | 319.15 | 133.81 | loads 832 → 64 |
| quota_100_per_table | 0.040 | 0.044 | 1.71 | 1.05 | SQL 6 → 3 |
| quota_1000_per_table | 0.241 | 0.339 | 1.74 | 1.09 | SQL 6 → 3 |
| quota_10000_per_table | 8.028 | 3.721 | 1.77 | 1.09 | SQL 6 → 3 |
| unchanged_repo_16 | 78.260 | 55.480 | 5133.77 | 4647.21 | matching snapshot hash, no source mutations |
| unchanged_repo_64 | 316.787 | 215.003 | 8149.66 | 6201.51 | matching snapshot hash, no source mutations |
| Final vector repeat (122 × 384) | 29.519 | 17.218 | 223.31 | 68.17 | 122 → 0 changed rows; full BLOB digest equal |

The preliminary vector benchmark, which verified shape/first four bytes, measured 228665 → 54429 bytes of traced allocations (76.2% lower). The stronger final benchmark verifies hashes of full BLOBs and measures 228665 → 69801 bytes (69.5% lower). It also observed `PRAGMA data_version` delta 1 → 0 and process-accounted write bytes 581632 → 0 in one identical publication, not physical disk write bytes. All payload hashes match. The synthetic quota at 1K rows/table was slower after conditional aggregation; no blanket latency claim. Repository benchmark stores 998400 new input bytes for 64 sources and avoids retaining all old payloads; old-body query count increases. No storage size reduction is claimed for preserving source history.

## Gateway fixture and allocation retention

Fresh import benchmark (test-independent imports, three fresh processes): median import RSS 125.31 → 105.35 MiB; median import wall 1.881 → 0.300 s. First tool-schema call 0.592 → 1139.041 ms. Deferred cost is real. Both gateway fixture runs pass 30 text requests and 1 streaming tool request; actual ASGI client with two local TCP upstreams; harness dependencies included. No native backend or physical GPU.

| State | Baseline RSS MiB | Optimized RSS MiB | Baseline USS MiB | Optimized USS MiB |
|---|---:|---:|---:|---:|
| before_fixture | 137.80 | 115.81 | 119.39 | 97.11 |
| initialized | 142.07 | 120.16 | 122.95 | 100.67 |
| idle_2s | 142.37 | 120.46 | 123.21 | 101.32 |
| after_text | 143.99 | 122.07 | 124.78 | 102.50 |
| after_tool | 144.00 | 143.40 | 124.79 | 123.71 |
| after_cleanup | 143.96 | 143.37 | 124.73 | 123.69 |

Median controlled text request latency 116.94 → 76.42 ms; tool request 0.270 → 1.649 s. Both measurements include fixture/network/DB processing and scheduling noise. Two-second idle CPU time 11.41 → 8.91 ms. Initial/final threads 10/10 and descriptors 4/4 in both releases. Repeated-read benchmark 250 reads, 4 → 4 descriptors in both; RSS flat over sampled groups. Retained process RSS after tool validation is expected library/allocator residency, not proof of a leak. These short Linux fixtures do not establish real native inference memory stability.

## Actual SQLite query plans and migration

Real schema-0 agent database: `SEARCH agent_events USING INDEX agent_event_scope (workflow=? AND agent=?)`; `USE TEMP B-TREE FOR ORDER BY`. Actual offline `migrate-copy` to schema 1: `SEARCH agent_events USING INDEX agent_revision_unique (workflow=? AND agent=?)` without temporary sort. Existing migration provides this improvement; v0.3.3 does not change database schema or automatically activate the migrated copy. Durability remains FULL. Query plans were collected from the actual schema before and after migration in both releases. Ledger, knowledge FTS, embeddings and release store still require workload-specific query plan audit before further index changes.

## Complexity register

| Path | Before | After | Trade-off |
|---|---|---|---|
| Workflow overview | V+E full checkpoint validations, with repeated archive/digest/sequence scans | V full validations + O(V+E) lightweight dependency projection | O(V+E) small metadata, no full transcript cache; V<=64, out-degree<=16 |
| Archive inventory | O(A) row traversal, O(A) Python revision lists | O(A) row traversal, O(1) Python comparison state | SQLite may still sort on legacy schema |
| Storage quotas | 6 statements, global scans plus scoped scans | 3 statements, one combined scan/table | Both O(total rows); extra conditional work per row; not a cached quota |
| Repository old source inventory | O(old payload bytes) retained alongside new snapshot | O(number of old sources + largest matching old payload) | New snapshot still O(new payload bytes), additional exact old-body query per unchanged source |
| Index verification | O(chunks) actual row list in addition to expected rows | O(1) actual-row auxiliary memory with streaming compare | Expected inventory and sorted expected FTS rows remain O(chunks) |
| Vector publication | O(N×D) CPU and normalized BLOB batch, N row rewrites | O(N×D) CPU, one normalized BLOB at a time, only changed rows written | Exact equality checks, original input vectors still retained; no reduced embedding-model compute claim |
| Tool validation | Eager dependency load | Lazy first use, same schema validation | First-tool latency and retained library memory |

## Cache, storage and resource inventory

No new persistent cache, daemon, model, schema or runtime dependency. Request-local citation cache retains one validated body and compact offsets; exact symbol projection and relationship candidate maps bounded by result limits (12/8); memory recall top-k<=8 and checked archives; stored research reuse requires explicit max age and verified source identity; source history is governed durable evidence (64 MiB source quota, 10K chunks), not a discardable cache; embeddings are model-identity-scoped and capped at 64 MiB BLOB payload; agent logical storage <=256 MiB, workflow <=64 MiB and 10K events. HTTP/native/SQLite internal caches are not individually measured. No global cache hit-rate or native model residency measurement is claimed. Existing Phase 1 cache inventory preserved, no arbitrary history deletion.

Source inventory before adding this release's evidence: logical source tree 56850745 → 56881036 bytes; upstream archives unchanged 52215930 bytes. Installed model, venv, build-cache, WAL, log and backup footprints not measured. Verified native and model artifact reuse, historical source reuse and prior exact embedding reuse preserved. Identical vector writes now avoided as measured; no automatic cleanup of governed storage.

Resource gate now covers Windows standalone ingestion, vector publication, explicit logical index audit in addition to existing native inference, repository sync, knowledge subprocesses and snapshots. It is still a cooperating lock, not host-wide scheduling. Read-only light paths and parent stages of multi-step operations are not all reserved; physical Windows memory and lock integration remain pending. No new RAM/VRAM budget or admission exemption.

## Acceptance matrix — Phase 3

| Requirement | Status / evidence | Remaining limitation |
|---|---|---|
| 3.1 Startup | Executed fresh imports and initialized gateway | Actual installed Windows backend startup and all optional component costs unmeasured |
| 3.2 Python memory | Measured lower overview, sync and vector allocation peaks | Full allocation census and physical model-process RAM remain pending |
| 3.3 Algorithm efficiency | Verified node-load and streaming complexity, output equality | More intelligence-specific retrieval and context work belongs to Phase 4 |
| 3.4 SQLite | Verified selected agent/knowledge hot paths, real index plans, no durability change | Not an exhaustive all-query audit, legacy schema optional migration, WAL/page-cache tuning not performed |
| 3.5 Caches | Existing bounded caches inventoried, no persistent caches added | Complete cache hit rates, backend/OS attribution and model residency remain pending |
| 3.6 Cleanup | Executed repeated reads, actual gateway 30 requests + tool, no descriptor/thread growth | Sustained native/Windows/physical leak qualification still required |
| 3.7 Storage | Exact vector no-op writes eliminated, existing history/artifact reuse preserved | Installed size and retention management not comprehensively optimized |
| 3.8 Coordination | Real OS lock fixtures, RAM/commit failure handling, standalone writes/audit coordinated | Full multi-workload resource scheduling and native Windows qualification remain open |

**Freeze decision:** preserve the verified Phase 3 implementation checkpoint and avoid further changes without measured defects. Do not claim all original Phase 3 requirements are complete. Prior Phase 1 and Phase 2 open gates remain explicitly open. No new Phase 4 intelligence or token-routing work in this increment. Full regression evidence and release integrity in the final verification section.

## Final verification

Intermediate integrated run: 750 passed, one platform skip, 37 modules, exit 0. Final integrated run including exact identical-vector write skipping: 751 passed, zero failed, one platform skip, 37 modules, exit 0. All 36 original test modules byte-identical; 18 new cases. Five dedicated Phase 1 and 22 listed Phase 2 core modules, both root launchers and both upstream ZIPs byte-identical. New benchmark scripts are opt-in and not runtime dependencies. `v033-final.txt` is intermediate; `v033-final-regression.txt` is the definitive full run. Native component, Linux runtime fixture and controlled lock evidence only; no real Windows/GPU/production acceptance.

Final release manifest lists 516 files plus the manifest itself.
