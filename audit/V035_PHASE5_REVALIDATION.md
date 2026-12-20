# ALIE v0.3.5 — Final Phase 5 engineering acceptance and performance evidence

## Decision

Freeze the verified software checkpoint for controlled physical qualification. No new development phase is in the five-phase performance specification. Full original specification acceptance remains partial. This is not production approval or proof of physical inference performance. Earlier archived releases remain unchanged. One measured short-message ranking hot path was revisited after the first paired comparison; ranking semantics, historical provenance, all existing safety constraints and model selection remain unchanged.

## Independent verification

- v0.3.4: 529 manifest files; fresh baseline 769 passed, 1 skip, 38 modules. Original v0.2.0: 448 manifest files independently verified; its 666-test count is historical from the previous program, not a fresh execution here.
- v0.3.5 final complete regression: **793 passed, zero failures, 1 existing platform-specific skip, 39 modules, exit 0**. All 38 original test files and both upstream archives unchanged. The first integration run before the rank refinement also passed (786 cases).
- Native sqlite-vec rebuilt from pinned bundled source (commit 04d28bd21773981e2d266bbf6aa4efbd011eb4f6); SHA-256 `88a7e926682cde30d724ca76e671ac9a92120d57a61df2ad1810b98e6d8aaec3`; self-distance 0.0. Actual native extension executed, no CUDA.
- Optional CycloneDX SBOM: 42 components, no unresolved declared requirements for the installed Linux test/documents/supplychain extras; native binary coverage and live vulnerability scan not established. No authorized publisher signature.

## Issue register

| ID | Severity | Finding | Correction and verification |
|---|---|---|---|
| P5-01 | P1 | Prior workload results spread across phases, no enforced common release identity or fixed comparable inventory | `phase5_compare.py`: verify clean source trees and native extension digest before and after, same exact external workload harness in separate isolated Python interpreters, fixed inventory, raw timing and canonical output checks; exercised end to end. |
| P5-02 | P1 | Existing desktop protocol collection and process profiling are independent | `phase5_qualify.py`: bounded passive sampling during existing qualification, explicit stage labels and missing-stage report, managed PID/creation time/run ID, own loopback listener check, independent sealed evidence. Actual local TCP fixture and native OS resource measurements. |
| P5-03 | P1 | Partial resource evidence could otherwise be confused with complete qualification | New wrapper fails closed on sample cap, controller changes, incomplete desktop, tampering, and invalid scope. Existing review/production flags stay false; smoke never qualifies sustained operation. |
| P5-04 | P2 | Streaming word matching on many short messages has unnecessary Python loop cost | `memory_recall.py`: bounded 1,024-character fast branch uses existing canonical token-set logic; retain streaming large transcripts. Equivalent Unicode and threshold cases tested, large path cannot materialize all words. |
| P5-05 | P2 | Timing variation and workload-dependent trade-offs | Retain complete raw before/after samples; no noisy CI speed thresholds; document regressions in cheap hybrid search, short-file sync, large normalization allocation and first tool initialization. |

## Reproducible consolidated comparison

Environment: Linux-6.18.64-x86_64-with-glibc2.41; Python 3.13.5; SQLite 3.46.1. Same interpreter, same native extension, same synthetic workload driver and gateway fixture; sequential runs after regression suite (shared host, timings indicative). Warmup plus five repetitions for most cases; three for backup, 30 controlled text requests and one tool request for gateway, five measured fresh launches after one warmup for CLI. Process wall and CPU measurements and isolated tracemalloc peaks saved in `v035-paired-software.json`; gateway and CLI RSS are process working sets, not model allocations. Candidate provisional manifest ID `6768ce7804718e50084ad7282d46dce5c4fa520a7ba4851d296c3d8096bf3ba4` is intentionally different from the final packaged manifest as audit/docs are added. Executable/source inventory ID `93592de5bec57d889523f4a8c6cfe1e22d9734f40e5eb5e407fb2be600bad215` binds the code and excludes only audit/docs. All 20 fixed case outputs are canonical-equivalent. No direct backend or competitor model comparison was executed.

| Workload | v0.2.0 median ms | v0.3.5 median ms | Speedup (before/after) | Python peak KiB before → after |
|---|---:|---:|---:|---:|
| archive_100 | 2.124 | 1.994 | 1.07× | 68.5 → 55.2 |
| archive_1000 | 23.139 | 17.712 | 1.31× | 196.5 → 181.4 |
| archive_10000 | 237.833 | 191.995 | 1.24× | 204.8 → 184.4 |
| backup_restore | 7.012 | 8.895 | 0.79× | 265.2 → 265.6 |
| citation_1000 | 3.283 | 0.334 | 9.83× | 50.0 → 21.5 |
| citation_10000 | 30.615 | 2.769 | 11.06× | 463.0 → 107.6 |
| citation_40000 | 145.099 | 10.394 | 13.96× | 1840.0 → 429.9 |
| fresh_cli_version | 2557.447 | 1025.432 | 2.49× | RSS reported separately |
| gateway_text | 72.464 | 71.795 | 1.01× | RSS reported separately |
| hybrid_100 | 1.990 | 2.234 | 0.89× | 263.9 → 263.9 |
| hybrid_1000 | 3.660 | 4.265 | 0.86× | 263.9 → 263.9 |
| lexical_100 | 1.663 | 1.379 | 1.21× | 263.9 → 263.9 |
| lexical_1000 | 1.354 | 1.438 | 0.94× | 263.9 → 263.9 |
| normalize_1000 | 0.117 | 0.099 | 1.17× | 6.2 → 6.1 |
| normalize_200000 | 12.086 | 5.219 | 2.32× | 637.7 → 783.2 |
| overview_16 | 34.718 | 2.312 | 15.02× | 98.7 → 75.7 |
| overview_64 | 141.917 | 8.119 | 17.48× | 270.5 → 135.1 |
| recall_100 | 3.838 | 2.144 | 1.79× | 173.5 → 173.7 |
| recall_1000 | 39.880 | 21.085 | 1.89× | 264.9 → 263.0 |
| recall_10000 | 380.730 | 210.071 | 1.81× | 324.9 → 316.3 |

A ratio below 1.0 means slower, not an improvement. Do not combine ratios into an overall speed or intelligence score. No comparable inference model/quantization/hardware workload was executed; the smaller UltraLight weight-file size is a model-selection effect and not an ALIE software speedup.

### Deterministic complexity and operation counts

| Workload | Baseline | Revised | Meaning |
|---|---:|---:|---|
| Archive 10,000 rows | 10,001 statements | 2 statements | O(n) → O(1) SQL statement count; all records still checked |
| Recall 10,000 messages | 10,000 IDs hashed | 8 IDs hashed | O(n) → O(k) individual hashes; full archive validation unchanged |
| Overview 64 agents | 832 full validations | 64 full validations | O(V+E) → O(V) expensive validations; dependency processing remains O(E) |
| Citation 12 chunks/same source | repeated source scan | request-scoped source verification reuse | O(k×source bytes) → O(source bytes + chunk checks) on this pattern |
| Vector rewrite (prior Phase 3 evidence) | 122 rows changed | 0 rows changed | exact byte comparison; changed vectors still transactional |
| Repeated passage embedding (prior Phase 4 fixture) | 113 worker inputs | 2 inputs | O(n) grouping; every vector still stored; real-model compute unmeasured |
| Research report packing (prior Phase 4 fixture) | 10 full serializations | 1 full serialization | repeated cumulative prefix work → exact incremental size accounting |

### Short-message rank regression witness

The first comparison (`v035-paired-pre-refinement.json`) showed 10,000-message recall at 426.58 ms vs baseline 340.24 ms. Direct alternating A/B ranking on 10,000 synthetic ~375-character messages measured 176.18 → 137.54 ms, matching all scores; peak traced allocation 85.68 → 87.11 KiB. Larger 88,903-character messages use the same streaming branch and same traced peak; observed timing variation is not a claimed speedup. Microbenchmark ran while regression processes were active; alternating order reduces but does not eliminate shared-host noise. Final pair above rechecks end-to-end recall. No semantic changes or history validation removal.

## Resource report — actual controlled software only

| Gateway fixture stage / metric | v0.2.0 | v0.3.5 |
|---|---:|---:|
| before_fixture RSS | 139.54 MiB | 119.80 MiB |
| initialized RSS | 143.14 MiB | 123.42 MiB |
| idle_2s RSS | 143.43 MiB | 123.71 MiB |
| after_text RSS | 144.99 MiB | 125.30 MiB |
| after_tool RSS | 145.02 MiB | 144.83 MiB |
| after_cleanup RSS | 144.98 MiB | 144.79 MiB |
| Initialized uss_bytes | 123.98 MiB | 104.30 MiB |
| Initialized pss_bytes | 129.66 MiB | 109.97 MiB |
| 2.2-second idle CPU | 10.32 ms | 10.20 ms |
| First tool request wall | 266.80 ms | 1475.90 ms |
| 30 text requests success | 30/30 | 30/30 |
| Handle count before → after gateway | 5 → 5 | 5 → 5 |
| Thread count before → after gateway | 10 → 10 | 10 → 10 |
| 250 repeated DB read handles | 5 → 5 | 5 → 5 |

Idle and gateway measures include fixture/harness allocations. The lazy tool-schema import saves memory before tool use; its initialization cost is deferred to the first tool and memory mostly returns after that request. No observed growing handles in these bounded workloads; allocator retention is not proof of a leak or absence of one. Actual full ALIE process-tree model RAM, GPU dedicated/shared/process VRAM, WDDM budgets, system commit on Windows, model loading, eviction, context processing, native throughput and sustained physical leak trends are **not measured**. `phase5_qualify` now connects sampled resource evidence to protocol stages while preserving separate measurement classes. The Phase 1 profiler remains unchanged.

### Repository scaling (supplementary real Git + SQLite)

| Files | Before/after initial sync ms | Before/after unchanged median ms | Before/after one edit ms | Before/after traced unchanged peak MiB |
|---|---:|---:|---:|---:|
| 100 | 80.70 / 112.53 | 65.71 / 68.35 | 73.58 / 75.24 | 4.30 / 4.24 |
| 1000 | 1023.33 / 928.26 | 1149.88 / 1315.01 | 1597.40 / 1961.76 | 6.91 / 6.26 |

All snapshot/citation digests match. The 1,000-file limit is the existing deliberate per-repository snapshot quota, so 10,000 files are not indexed as one repository. Both versions have equal logical database size in these workloads. The small-file case may be slower despite lower retained old-source payload memory; the Phase 3 larger-file workload had stronger gains. Supplementary runs overlap test processes; wall timings indicative. Driver `v035-repository-driver.txt`, raw JSON `v035-repository-before.json`, `v035-repository-after.json`.

## Cross-phase acceptance and remaining gates

| Phase | Verified scope | Not accepted / outstanding |
|---|---|---|
| 1 — Profiling | Bounded RAM/CPU/IO/global GPU diagnostics, native buffer report import, static maps and stage-linked qualification | Complete live native allocation attribution, WDDM per-process budgets, physical measurements |
| 2 — Hardware/VRAM | Existing experimental SM75 GTX 1650 and original SM86 path, GGUF tensor accounting, reviewed context selection, tuning and pressure eviction | Physical Windows/CUDA test, CPU-only deployment, other hardware profiles, automatic safe ceiling discovery, proactive residency |
| 3 — RAM/SQLite/storage | Streaming, read snapshots, lazy imports, dependency and identical-vector improvements, scoped locks; 250 reads and gateway cleanup observed | Exhaustive cache and query accounting, complete host-wide admission and long-run physical leak qualification |
| 4 — Intelligence | Recall refinement, extractive proposals, exact context preview, optional lexical-first, dedup embeddings, research and agent efficiency | Native token and prefix-cache benefits, representative neural embeddings and hard-negative retrieval (prior 0/4 abstention), autonomous task quality, live ZCode/MCP |
| 5 — Qualification | 20-case fixed comparative suite, supplementary 100/1000 repository scalability, bounded profiled collector, strict resource/desktop verification, existing restart and soak harnesses, full regression and clean package | Physical full workload matrix and 8/24-hour runs; actual direct backend/competitor comparisons, actual model performance and engineering quality; no physical Windows execution |

### Original 25-workload performance matrix

Cold/warm install: earlier controlled installer recovery and reuse fixtures; physical Windows execution pending. Backend startup/idle: actual controlled software gateway and fresh CLI. Cold model loading, idle residency, short/medium/long prompts, populated context, streaming and repeated inference: software protocol fixtures and existing native qualification commands; no actual model. Repository ingestion/incremental updates: actual Git+SQLite above. Lexical/hybrid retrieval: actual SQLite+native sqlite-vec synthetic vectors. Embedding generation: prior mock-adapter input count; no neural execution. Memory recall/compaction: actual SQLite/controlled reviewed proposal fixtures; no native token improvement claim. Research: prior controlled local responses and actual local TCP integration, no external provider throughput. Agent workflow: actual SQLite management, not model task success. Backup/restore: actual SQLite verified snapshot. Eviction, restart, shutdown: existing fixture and subprocess tests, no physical CUDA residency. No overlapping inference enabled. Cold/warm installation disk and native allocation measurements not fabricated.

## Freeze scope and continuation

All prior performance source files except the targeted short-payload ranking hot path remain byte-for-byte unchanged (version/README/manifest and new Phase 5 files excluded). All existing tests preserved. No new mandatory dependencies, models, databases, inference engines, permanent services, or security exceptions. Physical hardware testing is the next useful milestone; keep the original v0.2.0 and final v0.3.5 as the comparison baseline. On failure preserve receipts and reproduce before making a targeted patch. Broader inherited software limitations remain: automatic safe ceilings, WDDM admission, CPU-only runtime, Windows OS isolation, transactional installed-runtime upgrade/rollback, complete autonomous benchmark and live interoperability. No declaration of 100% feature completeness, no production approval, no guarantee that every workload is faster. No comparison with Ollama/LocalAI/direct llama.cpp was executed. The new report cannot confer release authenticity or hardware qualification by itself.
