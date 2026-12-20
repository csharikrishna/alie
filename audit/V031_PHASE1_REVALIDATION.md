# ALIE v0.3.1 — Phase 1 engineering revalidation

## Scope and release decision

v0.3.0 archive SHA-256 `628c45171deca1a05b9b439f5de4290550cf30071a844bfd319888859cfeedd5`; canonical manifest identity `ed3816ca28763d4059a4308fa9240ba6f019006cc083d19bd57ed5f972e38cf2`; 463 listed files verified. Original archive preserved. Baseline 688 passed, 1 platform skip, 34 modules. This increment changes diagnostic/reporting interfaces only. No model, GPU admission, calibration, inference settings, database schemas/durability, memory, RAG, research or coordination execution policy changed. No new mandatory dependencies, model downloads, AI calls or background services. Native sqlite-vec rebuilt from bundled source, v0.1.10-alpha.4, SHA-256 `88a7e926682cde30d724ca76e671ac9a92120d57a61df2ad1810b98e6d8aaec3`, exercised by regression. Linux Python 3.13.5/SQLite 3.46.1, no Windows, physical GPU, real model or nvidia-smi here. Development package unsigned; hashes not publisher authenticity. Proposed source-level Phase 1 diagnostic freeze only, not full original phase completion; see gates below.

## Implemented changes and hostile review

| Finding | Severity | Correction and evidence |
|---|---|---|
| P031-01 Missing per-adapter VRAM statistics | P1 | GPU UUID series with min/mean/peak/quantiles, missing observations, starting/ending boundaries. Global used = total-free, not exact process allocation. |
| P031-02 Missing process summaries and changing process inventories | P1 | PID + create-time grouping, RSS/USS/PSS/private fields. CPU and I/O deltas only for matching observed identities, no silent aggregation across process exits. |
| P031-03 Invalid sample chronology | P1 | Reject duplicate, reverse and nonfinite intervals. Quantile minimum counts; missing boundaries not shifted. |
| P031-04 Lost partial report on exit/row-limit | P1 | Explicit incomplete evidence, exit nonzero, no automatic retry or runtime mutation. Root identity checked around sample. A failing first sample still refuses. |
| P031-05 Windows GPU counter query fanout | P1 | One bounded CIM query for up to 16 observed processes, validates every row and identity; repeated opt-in up to 60 samples at >=6s. Controlled runner tests only; Windows real execution pending. |
| P031-06 Stale or arbitrary managed controller PID | P1 | `profile-runtime` binds lifecycle run ID, PID, create time and reports if same run still live; does not claim job membership, active model or gateway health. |
| P031-07 Disk misclassification | P2 | Partial download and backup paths take precedence; allocated blocks separate where supported. Alias policy explicit. |
| P031-08 Diagnostic output overwrite race | P1 | Atomic no-replace hard-link publication with temporary file cleanup; tested competing writer and existing target. |
| P031-09 Missing system-wide commit charge/limit | P1 | `GetPerformanceInfo` diagnostic adapter, page conversion test. Controller `GlobalMemoryStatusEx` value retained separately; admission unchanged. Native Windows call pending. |
| P031-10 Missing native buffer report interface | P1 | Offline strict importer for pinned `fit_memory_breakdown` JSONL events. Rounded sums checked, log hash recorded, no unrelated log text output. May be estimate, not admission or actual GPU residence. Automatic native collection remains open. |
| P031-11 Missing detailed CPU call profile | P2 | Bounded `profile-software`, separate repeated CPU/wall, tracemalloc and cProfile, exact expected output consistency, actual SQLite query plans for synthetic archive. |
| P031-12 Missing fixture gateway resource baseline | P2 | Matched v0.3.0/v0.3.1 manual gateway benchmark, actual process memory/CPU and descriptor/thread cleanup; actual inference not executed. |

Eight selected cases fail against unmodified v0.3.0 behavior (including missing diagnostic interfaces and chronology/storage defects); targeted tests pass after changes. An initial new test fixture accidentally attempted int(NaN) before exercising the collector; corrected fixture construction and reran. The prior original tests were not edited. Separate raw logs record results. An earlier integrated run occurred during diagnostic refinement; final suite run uses finalized source and fresh native extension. Windows adapters and actual native buffer logs not executed, only fixtures. No simulated GPU values reported as measured.

## Computational inventory and runtime map (static, not full dynamic trace)

AST scan: 92 first-party modules, 9,964 physical source lines at scan time. Raw module-level imports and function counts in `v031-module-inventory.json`. This is a static import map; conditional/dynamic loading and indirect native paths require separate tracing. Key first-party paths reviewed for this increment: resource_profile, hardware, wddm, lab_monitor, lab_deploy, lab_runtime, lab_service, lifecycle, resource_gate, phase1_audit, model_memory, native_memory_report, agent_store, knowledge_store, knowledge_embed, research_plan, ledger and release state. Pinned upstream memory reporting reviewed in common/fit.cpp, common/fit.h, common/log.cpp, src/llama-context.cpp and tools/server/server.cpp. No assertion that every source line or dependency has been independently profiled in this increment.

| Component / owner | Execution / storage path | Resource allocation and profiling boundary |
|---|---|---|
| Management CLI | cli -> command branch -> module | Python process imports; version and diagnostics measured in previous release. No extra resident process. |
| Managed controller | lifecycle_supervisor -> install/start -> run_windows | Windows Job, native child startup, SQLite request ledger, private credentials. Diagnostic profile follows observed descendants; not proof of owned Job members. |
| Gateway | lab_service -> normalize_body -> ledger/admission -> SwapRuntime -> validation -> response | FastAPI/httpx, bounded client scopes/queues, JSON and SSE. Actual ASGI + local TCP fixture measured, not model inference. |
| Model lifecycle | llama-swap -> llama.cpp native server | One reviewed generation, optional architect only separately qualified; host watchdog, model mappings, KV and compute buffers. Actual allocations pending; native log importer provides a diagnostic evidence format. |
| Hardware monitoring | GlobalSampler + Watchdog | Persistent NVML for existing admission path, global headroom, optional thermal guard; new diagnostic sampling is separate. WDDM unavailable, no change to gate. |
| Memory/agent | AgentStore, memory_recall, compression_review, m4_workflow | SQLite checkpoints, archives, events, bounded graphs, selective recall. Archive SQL/serialization profiled; real token reductions not claimed. |
| Knowledge | KnowledgeStore, knowledge_repository, knowledge_adaptive, knowledge_integrity | SQLite sources/chunks, FTS5, optional sqlite-vec, bounded citation verification; request-local caches. Citation microbenchmark profiled. |
| Optional workers | knowledge_cli -> knowledge_worker -> documents/embed/web | Subprocess on demand, isolated parser constraints. CPU FastEmbed local reviewed assets (512MiB file cap, 512-item embedding batch, 12 rerank candidates). No real model load measured. |
| Research | research_plan + knowledge_web -> provider/fetch -> knowledge store | Bounded search/fetch, raw/extracted sources, quota persisted. No new outbound requests by profiler. |
| Action/MCP | existing agent/client and MCP boundary | Permission-controlled tool handling and durable operation state; no direct unqualified replay. |
| Backups, releases | state_backup, backup_set, installation_backup, m5_release | SQLite snapshots, hashes, detached restore; no model weight duplication added. |
| Diagnostics | resource_profile, phase1_audit, native_memory_report | Foreground, bounded collection, optional native counters; no service. |

## Cache and background inventory (static)

| Cache or retained data | Key / lifetime / cap | Invalidation and limits |
|---|---|---|
| Citation verification | Request/transaction-local source and body; one source cache; batched evidence IDs | No cross-request freshness assumptions. Each returned chunk independently verified. |
| Retrieval evidence | Request-local parsed bodies, verified IDs, result assembly | Existing MAX_RESULT=24,000 bytes; existing source/version checks. |
| Embeddings | Workspace database chunk+model identity | Exact eligible source reuse; workspace 10,000 historical chunk and 64MiB logical raw/extracted source quotas; no incompatible model vectors. Actual vectors and index size separate. |
| Web acquisition reuse | Workspace URL and validated source identity, operator max-age | No TTL inferred automatically; cached evidence age checked; per-request discovery/acquisition dedupe. |
| Agent state/history | Workflow+agent+revision, durable checkpoint/archive | 64 agents, 32 workflows, 2MiB state, 64MiB per workflow and 256MiB total caps; history retained, no silent deletion. Not a disposable cache. |
| Model/KV residency | Native context and reviewed profile; swap lifecycle | `cache-ram=0`, one active generation, existing verified eviction; physical retained memory unmeasured. |
| Artifact/build reuse | Verified pinned digest, component and host receipts | Existing artifact verification and checkpoint recovery; no deletion. |
| Python/runtime internal caches | Interpreter/SQLite/HTTPX/OS | No new application-wide persistent cache. Native/OS allocations not fully attributed. |
| Diagnostic samples | Local report only, up to 600 samples/12k process rows/12k process GPU rows | No persistent process monitor. Explicit no-overwrite publication. |

Background work: existing runtime idle watchdog, request watchdog/tasks, native manager and inference child, and optional bounded knowledge subprocesses. Research, parser, embedding, backup, calibration and qualification operations invoked on demand. Existing resource lock coordinates cooperating Windows generation/knowledge operations, not every process on the host. Comprehensive dynamic scheduling and native memory attribution remain later work; do not interpret this inventory as complete physical tracing.

## Complexity register

| Path | Complexity / current behavior | Evidence / follow-up |
|---|---|---|
| Process sample | O(P) observed rows after OS descendant enumeration; full memory APIs can traverse process maps; OS enumeration not bounded before return | Per-sample latency and 256-process diagnostic limit. Windows GPU batch reduces up to 16 child queries to one. |
| Resource summary | O(R + sum(n_i log n_i)) for sparse per-identity series and quantile sorting, where R=retained observed rows, n_i per identity; O(R) auxiliary | No dense identity-by-sample matrix; fixed 12k row bounds. |
| Disk inventory | O(E) stat calls, O(D+H) pending dirs/hardlink identities; E<=100k | No file hashing or deletion; allocated blocks optional. |
| Native log import | O(B + R) JSON parse/validation and SHA, O(R) event storage; B<=32MiB, <=128 events x256 rows | No unrelated raw log in report; malformed or changing source rejected. |
| Archive validation | Two SQL cursor streams O(A+E) row traversal plus payload decode/hash. Legacy agent_event_scope orders by seq, not revision, can require O(E log E) temporary sort | Synthetic indexed fixture uses revision index, actual legacy schema EXPLAIN exposes temp B-tree; migration index already exists. Phase 3 candidate: evaluate schema1 adoption and sort cost without weakening integrity. |
| Agent overview | Up to O(A+D) checkpoint loads for agents and dependencies; duplicate dependency reads possible | Static finding; quantify Phase 3 rather than changing Phase 1. |
| Citation verification | Request-local source cache: O(B) source verification, per chunk O(log L + chunk bytes), equality may cost O(B); O(L) compact line offsets | v0.3.0 previous benchmark preserved; new 1k-line profile. |
| FTS / exact lookup | SQLite indexes, FTS5 virtual table and bounded candidate queries; query cost depends on selectivity/postings | Actual schema query plans captured; no universal complexity asserted. |
| Request normalization | O(body bytes) validation/serialization, bounded input size; traced temporary peak trade-off from v0.3.0 | New 200KB profile; no new normalization changes. |
| Research evidence | Bounded local search, one external search, <=4 discovery/<=2 fetches; append canonical report checks repeatedly | Fixed bounded output, possible serialization overhead to measure in Phase 4. |
| Model memory estimate | Bounded GGUF metadata scan, O(header entries/strings), dense theoretical KV formula | Preserved; no actual tensor/compute placement measured. |

Actual initialized empty scratch schemas were inspected using `EXPLAIN QUERY PLAN` and `dbstat` where available. See `v031-query-plans.json`. Scoped sources, chunks, symbols, embeddings, ledger active lease/queue and release selection use indexed lookups; FTS uses its virtual table query plan. Legacy archive event sort needs scrutiny; no schema change now. Empty schema page usage is not installed DB size. All existing synchronous/transaction and integrity policies retained.

## Measured evidence

Matched sequential fresh-process gateway fixture comparison, 10 requests each, same interpreter, no regression suite running concurrently during these two measurements. Real gateway ASGI processing and two native-protocol TCP fixtures, no model. Before/after RSS (MiB): import-complete 137.93/138.10, initialized idle 142.04/142.06, after first 143.31/143.33, after tenth 143.77/143.80, cleanup 143.74/143.77. Both 10/10 correctness; threads 10->14->10; FDs 4->9->4. End RSS higher than initial; cannot infer leak or leak-free behavior from 10 requests. Median request latency 115.21/97.49ms, single short run and scheduling variability, no general speedup claim. Diagnostic sample medians 1.66/1.83ms, overhead slightly higher with richer evidence. Data: `v031-gateway-before.json`, `v031-gateway-after.json`.

Final 1,000-record synthetic software profile (5 timed repeats, separate cProfile/tracemalloc): archive 19.922ms wall /19.913ms CPU /189,150 bytes traced peak /98,007 calls; citation 0.431ms /0.430ms /22,007 bytes /2,252 calls; 200KB request normalization 4.052ms /4.049ms /802,086 bytes /523 calls. SQL statements 2 with synthetic revision index. Profile overhead measured separately; exact raw repetitions and hot functions in `v031-software-profile.json`. Real Linux diagnostic self-process, two GPU-requested observations, peak RSS 105,099,264 bytes, USS 85,995,520 bytes, PSS 94,030,848 bytes; nvidia-smi unavailable/invalid, no GPU measurements. Final report's sample durations include failed NVIDIA probe (6.8–69.5ms), not pure tree-sampling cost. Disk snapshot before final evidence publication: logical 56,655,153 bytes / allocated 57,868,288 bytes, 52,215,930 logical bytes for upstream archives. Not installed footprint; final package includes more audit files. See raw resource and disk data. Earlier baseline software measurements remain in `audit/V030_PERFORMANCE_CHECKPOINT.md` and v030-bench files.

## Phase 1 acceptance and freeze gates

| Requirement | Status / evidence | Residual |
|---|---|---|
| 1.1 Repository/resource ownership | Static module map, request/process/database/cache maps, key upstream memory interfaces reviewed | Not complete dynamic call/ownership trace of every component. |
| 1.2 VRAM accounting | Global per UUID, Windows process GPU dedicated/shared/committed counter contracts, offline native allocation importer, missing observations | Actual GTX/RTX measurements, native live allocation provenance and breakdown, persistent low-overhead GPU telemetry/utilization, DXGI/WDDM budgets, automatic model/phase binding remain open. Native device rows are not necessarily GPUs; unaccounted is not driver overhead. |
| 1.3 RAM accounting | Actual tree RSS/USS/PSS, Windows commit diagnostic adapter, non-overlapping interpretation, CPU/I/O | Physical native tree, job-member enumeration, full workload/private/commit attribution and mapped/cache separation pending. |
| 1.4 CPU/latency | Real software microbenchmarks, call profiles, controlled gateway fixture, diagnostic overhead | Real native loading/prefill/decode/eviction and all actual feature workloads pending. |
| 1.5 Complexity | Register and actual selected query plans, previous size-scale benchmarks | Complete empirical scalability audit of every critical workload not done; candidate findings deferred to later phases. |
| 1.6 Disk | Bounded logical/allocated categories, aliases, actual source and scratch DB sizes | Actual install/weights/cache/WAL/backup footprints on target not measured. |
| 1.7 CLI | `resources --watch/--json`, `profile-runtime`, `profile-software`, `native-memory-report`, disk report and new-path publication | Manual stage labels only, not automatic full-workload driver; active model identity not inferred. |

Freeze recommendation: hold verified diagnostic source/benchmark interfaces fixed for the next development phase unless a demonstrated defect or new physical evidence requires a change. This is **not** a claim that all Phase 1 requirements are completed. Actual hardware testing and several source-level instrumentation gaps above remain. No Phase 2 work started. Physical readiness, performance superiority, leak-free operation and production approval not established.

## Final regression verification

Final complete run: 706 passed, 0 failed, 1 existing platform skip, 35 modules, exit 0. All 34 original test files and both upstream archives byte-for-byte preserved. 128 Python source/test files parsed. See `v031-final-regression.txt`.
