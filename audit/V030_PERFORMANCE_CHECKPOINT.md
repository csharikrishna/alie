# ALIE 0.3.0 — performance checkpoint / evidence register

## Baseline and scope

The original 0.2.0 archive was verified against its supplied SHA-256 `8dfe5908a32c41d4c74c8bd4860474f702a03eeb84b38d553521517057040ad2`, its 448 manifest entries and ID `832061f487691a3ca0b0a6e0d81d78cf6bc06a90aea0152048c69cc8ba170b91`. The untouched baseline passed 666 tests, one platform skip, 33 modules. The updated full suite passed 688 tests, one platform skip, 34 modules, exit 0. All 33 original test files and both upstream archives are unchanged. Native sqlite-vec rebuilt and used; Linux binary SHA-256 `88a7e926682cde30d724ca76e671ac9a92120d57a61df2ad1810b98e6d8aaec3`. The build is not a Windows binary distribution. No physical GPU, Windows PowerShell, CUDA compilation, or real model inference took place. No new mandatory dependencies.

The supplied scope is too large to claim complete acceptance; this release is an incremental 0.3.0 experimental software checkpoint. It preserves security and qualification constraints rather than manufacturing physical evidence. Original baseline is not overwritten.

## Before/after measurement

Same Linux environment, Python and SQLite versions (see raw JSON); synthetic inputs; one warmup and five or seven repeats, median wall/CPU and separately sampled tracemalloc peak. Fresh CLI subprocesses: one warmup, seven observations. Benchmarks ran sequentially with respect to each other while the full regression suite was also running: wall-time comparison is indicative and shared-runner noise is possible. Query counts and output digests are deterministic. Tracemalloc is Python allocations only, not RSS/VRAM. CLI wall times include the interpreter and instrumentation startup. Linux child peak RSS may include inherited high-water history; compare end-of-command RSS instead. These are isolated hot paths, not end-to-end LLM or backend throughput.

| Workload | Before median ms | After median ms | Before/after time | Before Python peak B | After Python peak B |
|---|---:|---:|---:|---:|---:|
| archive_100 | 2.014 | 2.288 | 0.88x | 69968 | 61159 |
| archive_1000 | 26.633 | 21.243 | 1.25x | 198283 | 190583 |
| archive_10000 | 248.514 | 201.231 | 1.23x | 207284 | 196284 |
| citation_10000_lines | 32.446 | 2.954 | 10.98x | 474170 | 110193 |
| citation_1000_lines | 3.031 | 0.364 | 8.32x | 51123 | 22031 |
| citation_40000_lines | 115.996 | 11.499 | 10.09x | 1884123 | 440193 |
| cli_version | 2525.247 | 978.197 | 2.58x | n/a | n/a |
| normalize_1000_bytes | 0.152 | 0.106 | 1.43x | 6318 | 6318 |
| normalize_200000_bytes | 6.962 | 4.118 | 1.69x | 653013 | 802162 |

- 10,000 archive records: 10,001 SQL statements -> 2. Small 100-record case slightly slower; largest case 1.23x. Both paths validate each archive hash. Synthetic DB uses scoped revision indexes; not a whole workflow reconstruction benchmark.
- Citation validation: one-source bounded cache, compact offsets; same 12 chunk outputs across all source sizes. At 40,000 lines, peak Python traced allocations fall from 1,884,123 to 440,193 bytes. This benchmark uses repeated rows for the same source string; real SQLite row retrieval and string equality add cost. Not a retrieval accuracy or whole RAG benchmark.
- Request normalization: one initial canonical serialization instead of two; retains final size check and strict JSON copy. Large input improves wall time but traced peak rises from 653,013 to 802,162 bytes, a bounded temporary-allocation trade-off. No claim of a memory improvement here.
- CLI version: median process RSS 128,802,816 -> 105,267,200 bytes (18.3% less). Full process wall median 2.525 -> 0.978 seconds. Not idle gateway memory.
- Resource collector self-process two samples: peak RSS 104,935,424 bytes, PSS 90,031,104 bytes, USS 85,790,720 bytes, sample duration about 3–5 ms. GPU and Windows commit absent, CPU delta 0 in one short interval only. No sustained CPU/idle-backend claim. Logical disk scan of working source tree (including test scratch metadata at that time): 56,557,095 bytes, of which 52,215,930 bytes are two upstream archives. Not installed footprint.

## Optimization issue register and complexity

| ID | Severity | Module | Root cause / correction | Time/space and limitations | Evidence |
|---|---|---|---|---|---|
| P030-01 | P0 | hardware, install, monitor, native_build, profiles | RTX3060-only path; explicit SM75 candidate and native build/receipt identity | O(G) GPU selection, unchanged admission; physical unverified | capability, plan, install and renderer fixtures |
| P030-02 | P0 | model_fetch, hardware_profiles | fixed large worker; opt-in pinned 1.5B artifact, short contexts, no architect | disk weight size 7,558,901,696 -> 1,117,320,768 bytes; model quality is not comparable | reviewed published pointer and fixture, no actual download |
| P030-03 | P0 | model_memory | no bounded model metadata diagnostic; bounded GGUF header parser and dense attention KV estimate | O(header fields + variable string-array entries) time, O(keys) space; theoretical payload not peak | 56 MiB at 2K for synthetic Qwen metadata; invalid metadata tests |
| P030-04 | P0 | resource_profile | no bounded process-tree CLI reporting; identity-bound psutil and optional GPU counters | O(samples * tree size), max 600 observations/12k process rows; optional CIM costly; no full WDDM attribution | actual local samples and limits |
| P030-05 | P1 | cli | eager optional command imports; lazy branch imports | fewer modules for lightweight commands; no persistent cache | fresh process latency/RSS |
| P030-06 | P1 | agent_store | N+1 archive event lookup; two ordered streaming cursors | statements O(A) -> O(1); indexed scan O(A+E) vs O(A log E), payload validation O(bytes) remains; DB sort possible with absent index; O(1) Python stream auxiliary aside from record | 100/1k/10k actual SQLite fixture, preserved digest |
| P030-07 | P1 | agent_store | duplicate canonical serialization for event hash | one serialization reused, same SHA, O(payload) unchanged | cross-phase regressions |
| P030-08 | P1 | knowledge_store, knowledge_relationships | repeated source hash and line table; scoped one-source cache and compact uint32 offsets | hash/line scan O(B) once for contiguous identical source; per chunk O(log L + chunk bytes), body equality may still O(B), offset memory O(L) with smaller coefficient | 1k/10k/40k lines, unchanged chunk outputs, tamper tests |
| P030-09 | P1 | knowledge_store | repeated active evidence SQL lookup | O(K) statements -> ceil(K/64), exact row comparison same snapshot; O(64 * chunk size) transient map | original knowledge and tamper regressions |
| P030-10 | P1 | memory_recall | encode nonmatching history for size checks | reject nonmatching first; scan O(history) unchanged, avoid eligible repeated encodes; large messages still scored | memory regression suite |
| P030-11 | P1 | requests | redundant request encode | one initial canonical encode, final output bound remains; O(body size) unchanged; large traced memory peak increased | raw timing + memory results |
| P030-12 | P1 | disk inventory | missing bounded logical storage report | O(entries), bounded pending dirs, alias exclusions, no deletion | actual local tree and fixture |

No leak-free claim: repeated synthetic operations and existing lifecycle tests pass, but no exhaustive process/FD/allocator/physical soak assessment was done. No schema or SQLite durability setting was weakened.

## Resource ownership map (static)

Gateway validates requests, runs ledger/admission and calls llama-swap; llama-swap owns the one active inference model in the existing Windows Job process tree. GlobalSampler samples host RAM/commit and NVIDIA VRAM. Agent store holds checkpoints/history in SQLite; memory recall reads archives, not new LLM calls. Knowledge store holds source/chunk/FTS/vector state; optional isolated parsing, embedding and research workers remain on-demand. MCP uses existing client boundary. Backup uses native SQLite snapshot and re-verification, not model copies. New reporting commands are foreground/on-demand; no resident monitoring services. `v030-module-inventory.json` provides static module import edges, not a complete dynamic process/resource trace.

## Model review and memory estimate

Pinned candidate: Qwen2.5-Coder 1.5B Instruct Q4_K_M, official Apache-2.0 repo, published artifact size 1,117,320,768 bytes and SHA-256 `cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046`, revision `2ab9f8f42af02fc212effaef7c4850c885e965f4`. Source: https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF and official model configuration https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct/blob/main/config.json . The exact pinned pointer must be checked by the acquisition API before download. Qwen2.5-Coder-3B-Instruct-GGUF has a different research license; not selected as the default. No coding-quality comparison or actual weights read. Pinned upstream CUDA CMake SM75 Turing flag reviewed. CPU-only path exists in upstream native build tooling, not a fully integrated ALIE deployment profile.

Theoretical dense 28-layer, 2 KV-head, 128-dimension f16 KV payload: 1K=28 MiB, 2K=56 MiB, 4K=112 MiB. This uses documented architecture metadata; actual GGUF, cache padding, placement, compute buffers and runtime allocation not measured. Default 16 GPU layers / batch128 / ubatch64 / <=4 threads / f16 / flash auto. Worker-only, no automatic activation. Original 1 GiB VRAM and 2 GiB RAM/commit reserves retained. Other Turing GPUs with matching capabilities can enter the experimental path; other architectures not generalized. 3060 legacy unchanged. No complete WDDM budgets, automatic ceiling discovery, or GPU allocation attribution.

## Five-phase acceptance / remaining requirements

| Phase | Implemented and verified | Not complete |
|---|---|---|
| 1 | static module graph, process tree diagnostic, CPU/RSS/PSS/USS/IO, disk inventory, bounded sampling, actual software profiling | native per-model GPU breakdown, all workload-stage attribution, complete runtime/disk/memory/complexity audit, hardware measurements |
| 2 | SM75 explicit low-VRAM worker, separate build/checkpoint, pinned model, 1K/2K/4K profiles, bounded tuning, GGUF theoretical KV estimate, original RTX3060 path preserved | physical Windows/GTX/RTX verification; CPU-only full runtime; arbitrary 6/8/16/24 GB profiles; automatic model selection, measured budget discovery, full compute/weight estimation, adaptive residency, WDDM, low-tier full physical acceptance |
| 3 | lazy CLI imports, archive SQL reduction, bounded storage report, request normalization, no extra services | actual idle gateway RAM, broader SQL query-plan tuning, leak/FD tests, full cache inventory, storage cleanup, shared resource coordination for all workloads |
| 4 | citation cache and batched exact checks, selective recall skip, existing six pillars regressions | semantic quality tests, real native token reduction, embeddings/reranker experiments, research and agent call reduction, real inference request comparison |
| 5 | same-output microbenchmark harness, raw evidence, 688 tests, preserved qualification and previous suites | full 25-workload measurement, comparative upstream benchmarks, actual 30-task autonomous engineering, actual GPU performance, 8/24-hour soak, physical qualification |

Prior 0.2.0 operational gaps remain: fully automatic installer/bootstrap, transactional installed-runtime updates, full Windows OS isolation, live MCP/ZCode, complete native SBOM and actual vulnerability scanning. This increment is not production-ready. No claims of superiority over other open-source platforms. Freeze the package for controlled experimental hardware testing, not permanent phase acceptance.
