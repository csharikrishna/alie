# ALIE v0.3.2 — Phase 2 hardware adaptability / VRAM engineering checkpoint

## Acceptance decision

Freeze the implemented software contracts at this reproducible checkpoint, not the entire Phase 2 specification. The primary SM75 UltraLight and original RTX 3060 SM86 routes retain reviewed admission and independent physical qualification. CPU-only ALIE deployment, independent additional hardware tiers, native WDDM admission, automatic safe-ceiling discovery, live context resizing, full adaptive idle residency and real model-quality comparison remain open. No Phase 3 algorithm/database optimization work was undertaken. No actual CUDA, model load, inference or hardware memory savings were measured. No model weights were downloaded. Linux environment, Python 3.13.5, SQLite 3.46.1, no nvidia-smi or PowerShell. Native sqlite-vec rebuilt and loaded from the pinned bundle; actual extension hash recorded in `v032-native-vec.json`.

## Baseline / regression

Original archive SHA-256 `f4ede15f0cda0325c7a021048babf20a9a85b8e50fa088bea4a92409f87d57b6`; canonical manifest ID `4629738ffcdd630ad29e5b39a36ecb61d9a22d83617f5e71193081c3108209e3`; all 483 files verified. Unchanged original run 706 passed / 1 platform skip / 35 modules, exit 0. Final run 733 passed / 1 platform skip / 36 modules, exit 0; all 35 original regression test files byte-identical. Initial integrated run and final full run both green; the latter used finalized behavioral changes and rebuilt sqlite-vec. Version metadata/documentation updated during final regression run; version and extracted new module independently checked after packaging. The 27 new cases cover new functionality and failure paths; 10 selected cases also run against the untouched baseline (temporary test copy removed; imports for absent APIs excluded from selected witness collection). All 10 failed there and pass here. Short-context witness originally fails at missing newly used probe adapter; treat as missing capability, not direct reproduction of a different parser defect. Raw logs included. Both bundled upstream archives unchanged (core `e069c18f2d59604609c2746818c128d1159b499304dac42d5d8cef7f412fcd93`; vec source `5d6db2672163226b96018c39b5cb3a02370ff57f2f6625fb7eff87464ade5316`). Phase 1 resource_profile, phase1_audit, native_memory_report, windows_performance and wddm modules unchanged; shared runtime hardware/monitoring validation strengthened.

## Issue register

| ID | Priority | Root cause / impact | Change and evidence |
|---|---|---|---|
| P032-01 | High | GPU UUID case aliases could be ambiguous, including mixed capable/incompatible adapters | Case-insensitive uniqueness in inventory and selection; baseline witness |
| P032-02 | High | Low-memory calibration implicitly used legacy 8K/16K and output 1024 | Model-aware default context/output; explicit incompatible choices rejected; baseline witness |
| P032-03 | High | Lightweight calibration/tuning plan could bind to GPU other than installation receipt | Match receipt GPU in planner/executor/CLI; baseline witness |
| P032-04 | High | Light tuning silently clamped explicit output request | Reject out-of-range explicit output; valid reviewed ceilings witness |
| P032-05 | High | NVML could report physically impossible free/total or capacity drift | Native sample validates total, free, RAM, temperature; baseline witness |
| P032-06 | High | CUDA log substring treated as actual visible device | Parse pinned --list-devices record with one CUDA0 row, memory bounds and mode; tests; no actual Windows execution |
| P032-07 | High | Legacy launch defaults rejected lightweight installed model | Omitted managed/foreground/restart context selects installed model default, wrapper passes explicit only; baseline witness |
| P032-08 | High | Light thermal evidence missing not rejected at preflight; legacy explicit incompatible compute capability accepted | Fail closed; two baseline witnesses; preserve unknown legacy capability fallback |
| P032-09 | Medium | No way to reuse selected settings as next tuning anchor | Bounded next-axis recipes, invalid batch/microbatch pruned; baseline missing API witness |
| P032-10 | Medium | No reviewed smallest-fitting context advisor | Exact identity + positive ceilings + fresh cold headroom + complete supplied native input/output/overhead count, no activation; fixture tests |
| P032-11 | Medium | GGUF estimate only knew file size and theoretical KV | Opt-in descriptor inventory with known quantization layouts and hypothetical last-N layer split, rejects unsupported or malformed descriptors, no weight bytes read; tests and benchmark |
| P032-12 | High | Warm resource pressure always caused service trip even if safe eviction/reload possible | One bounded pressure-only eviction attempt within existing durable request lease/shared lock; require base reserve, idle and process ownership, only manager remains and new cold preflight; controlled tests; no physical release claim |
| P032-13 | Medium | Populated-context qualification required >=8K | Lightweight 1K/2K/4K worker-only probe, authenticated profile context/output identity; missing capability witness |

## Upstream contract evidence and design

Inspected bundled `llama.cpp-pinned/common/arg.cpp` for `--list-devices` format and `ggml/include/ggml.h`, `ggml/src/ggml-common.h` for type IDs and block sizes (Q4_K 256 values / 144 bytes; Q6_K 256 / 210; F32 scalar 4). Existing llama-swap unload and Windows Job only-manager proofs reused. No additional runtime packages. Actual GPU memory layout and shared allocations remain backend-dependent. Preserve prior model pin and artifact checksum; 1.5B vs 9B quality not comparable. No model substitution or quantization-quality claim made. CPU build recipe exists, but CPU-only runtime is not the same as CUDA `gpu_layers=0`; the current GPU headroom/reserve contract must not be faked with synthetic VRAM. Additional hardware tiers require independently reviewed compilation/admission contracts.

## Actual software measurements

`tests/benchmark_phase2.py` generates sparse synthetic GGUF descriptor files (not usable models), runs one warm-up and seven repetitions, checks stable result digests, and separately measures Python allocations using tracemalloc. Raw data `v032-benchmark.json`. Shared-runner timing noise possible; no assertion of universal speedup. The fast original metadata-only path is still default. The opt-in inventory deliberately costs more because it validates all tensor spans, provides useful new information, and never reads payloads.

| Synthetic tensor descriptors | Metadata-only median ms | Full inventory median ms | Full inventory traced peak bytes |
|---:|---:|---:|---:|
| 112 | 0.101 | 0.915 | 36,270 |
| 1,792 | 0.075 | 12.168 | 380,418 |
| 7,168 | 0.079 | 49.191 | 1,781,186 |

| Reviewed candidates (synthetic host) | Context advisor median ms | Traced peak bytes |
|---:|---:|---:|
| 1 | 0.809 | 13,380 |
| 3 | 2.347 | 27,373 |
| 16 | 13.904 | 114,771 |

Tensor inventory O(T log T) sort + bounded header traversal, O(T) auxiliary spans/name set, max 32,768 descriptors and 64 MiB header; zero tensor payload I/O. Context advisor O(P*profile-validation + P log P), O(P) output storage, P<=16. Tuning candidates one bounded axis, at most six default light layer candidates, no exhaustive Cartesian search or added LLM call. Pressure eviction has bounded unload call and process-proof wait; may add cold-load latency, physical trade-off unmeasured. Existing one-generation/ledger/authorization protections unchanged. No actual RAM or VRAM reduction attributable to these changes is claimed. Existing Phase 1 and v0.3.0 measured software reports preserved.

## Phase 2 acceptance matrix

| Requirement | Status | Boundary / remaining requirement |
|---|---|---|
| Explicit GTX 1650-class path | Software verified | Native Windows SM75 build and actual GPU execution pending |
| RTX 3060 original path | Regression verified | Physical qualification pending |
| CPU-only | Not implemented | Separate host identity, build receipt, watchdog and resource contract needed; do not use fake VRAM |
| General 6/8/16/24 GB classes | Partial | Some SM75 devices eligible for light path; no general independent compile/profile support |
| Model selection / pinned artifact | Preserved and verified catalog | Real quality, inference and license review of alternatives pending; no new downloads |
| Model-aware weight/KV estimation | Software verified for reviewed layouts | Actual buffers, driver, shared memory, backend placement, peak and WDDM unknown |
| GPU/CPU offload tuning | Software verified | Measured candidate ranking and hardware support pending |
| Adaptive coordinate search | Partial | Operator-reviewed iterative rounds; no automatic multi-axis controller or Pareto/quality qualification |
| Context selection | Software verified advisory | Real native token count supplied externally; no live resize or automatic reload |
| Residency / eviction | Partial | Pressure-only request-bound recovery; no proactive adaptive idle policy or real release measurement |
| UltraLight / original capability detection | Software verified | Balanced/performance/general CPU profiles not implemented as independent runtime policies |
| Shared resource admission | Regression verified for existing cooperating locks | Complete native WDDM and all workload coordination pending |
| Automatic resource-ceiling discovery | Not implemented | Independent actual measurements mandatory, estimates cannot authorize |
| 1K/2K/4K qualification probes | Software verified | Actual populated-context/model/tool correctness pending; final physical approval policy remains RTX3060-focused |
| No unsafe qualification | Verified | All new advisory operations explicitly false for authorization/production |

Freeze the reviewed Phase 2 code and interface checkpoint for further dedicated Phase 3 work if owner accepts these limitations. Full Phase 2 specification is not closed, and physical qualification is separate. No fabricated performance or safety measurements.
