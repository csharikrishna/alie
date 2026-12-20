# ALIE v0.3.1 — Phase 1 profiling guide

Diagnostic software checkpoint; no physical inference, WDDM budget or production approval. The UltraLight and RTX 3060 runtime recipes and safety checks are unchanged from v0.3.0. Read `docs/V030_PERFORMANCE.md` for installation and budget review; the newer commands here supersede only its profiling instructions.

## Run from the extracted source root

Use the existing reviewed Python environment. Examples use PowerShell; replace paths with real ones. Use new report filenames. Keep report files local, particularly native logs and process inventories. The profiler does not read command lines or process environment variables. It does not initiate generation, start or stop a runtime, or modify its database.

```powershell
$py = "D:\ALIE-030-light\venv\Scripts\python.exe"
$work = "D:\ALIE-030-light"
$reports = "D:\ALIE-031-evidence"
& $py -B -m alie.cli version
& $py -B -m alie.cli resources --gpu --samples 5 --interval 1 --label host-idle --out "$reports\host-idle.json"
& $py -B -m alie.cli disk-usage --path $work
& $py -B -m alie.cli profile-software --records 1000 --repeats 5 --out "$reports\software-1000.json"
```

`resources` without `--pid` profiles the diagnostic command itself, not the ALIE gateway. `--watch` defaults to 60 bounded observations and emits compact progress on stderr. Final JSON is stdout. `--json` is accepted; JSON is already the default. Sample count 1–600, interval 1–60 seconds, maximum 12,000 process rows and 12,000 process GPU rows. Reports use an atomic no-overwrite hard-link publication on a supporting filesystem (e.g. NTFS); unsupported filesystems fail explicitly. A partially collected report exits nonzero. `collection_complete` describes requested sample collection, NOT hardware completeness; missing individual metrics are represented separately.

## Managed runtime stages

After independently reviewed installation and startup (no guessed budgets), use a second console. `profile-runtime` pins the lifecycle run ID, PID and process creation time. It does not infer active model identity from the controller, validate gateway health or prove job membership.

```powershell
& $py -B -m alie.cli status --work $work
& $py -B -m alie.cli profile-runtime --work $work --workload gateway-idle --samples 30 --interval 1 --gpu --out "$reports\gateway-idle.json"
& $py -B -m alie.cli profile-runtime --work $work --workload model-load --samples 60 --interval 1 --gpu --out "$reports\model-load.json"
& $py -B -m alie.cli profile-runtime --work $work --workload short-generation --samples 30 --interval 1 --gpu --out "$reports\short-generation.json"
& $py -B -m alie.cli profile-runtime --work $work --workload process-gpu --samples 5 --interval 6 --gpu --process-gpu --out "$reports\process-gpu.json"
```

The workload label is supplied by the operator, not proof that a model is loading or an operation is executing. During the appropriate sampling window, run the reviewed workload in another console using the existing hardware runbook and gateway. Record matching timestamps and actual completion evidence from the existing benchmark/qualification tools. Do not run incompatible workloads concurrently. Collect individual reports for startup (once the managed controller exists), model load, idle residency, prompt processing, generation, populated context, memory/knowledge, eviction, switching only where qualified, and shutdown. For a post-shutdown host snapshot use `resources --gpu` and compare **global** measurements under similar background conditions. On exit a partial managed report may be saved, but never use a vanished process as proof of memory release or containment. The root must exist at the first sample. Independently verify actual workload identity, runtime exit and eviction using the existing lab evidence. There is no automatic full-stage driver yet.

## GPU and system memory evidence

- `global_gpu_by_uuid`: global NVIDIA total-minus-free (used/reserved by difference), free, and temperature per UUID; not exact ALIE allocation. Existing snapshot probes `nvidia-smi`; subprocess overhead is measured as part of collection.
- `process_gpu_by_adapter`: per PID + creation time + adapter LUID/physical index; dedicated, shared and committed Windows GPU counters. A single bounded CIM query covers up to 16 observed processes. Repeated collection is opt-in (interval >=6s and <=60 samples); no result or failed query is unavailable, not zero. These counters may overlap and do not prove WDDM process budgets. Do not add dedicated, shared and committed values together.
- `process_by_identity`: RSS (overlapping shared pages), USS/PSS where supported, private bytes where available. Tree membership is a sampled descendant inventory, not Windows Job containment evidence. PSS/USS totals may be missing; do not treat RSS sum as exclusive physical RAM.
- Windows `GetPerformanceInfo` reports system commit charge, limit, peak since boot and available commit, distinct from the controller's `GlobalMemoryStatusEx` commit headroom. The existing resource governor is unchanged. Swap used is separate from commit, not an interchangeable measure.
- CPU values are one-core equivalents over consecutive complete matching process inventories, not a fraction of all logical CPUs. I/O bytes/s describes process counter deltas, not physical disk throughput; changing membership invalidates interval deltas. Sampled maxima are not true allocation maxima. Snapshots are non-atomic. Quantiles require at least 20 observations for p95 and 100 for p99. Missing start or end readings remain null rather than shifting the boundaries.
- `disk-usage` reports logical bytes, allocated blocks when `st_blocks` is supported, category totals and skipped aliases; no file contents are read or deleted. Shared/reflink storage and directory overhead are not attributed, and Windows allocated-block measurements may be unavailable. Backups and partial downloads take precedence over file extensions. Hard-linked files counted only once are assigned to the first encountered category, not a deterministic ownership attribution.

## Native allocation log import (optional)

The pinned llama.cpp source contains `common/fit.cpp::common_memory_breakdown_print` and a `fit_memory_breakdown` JSONL event (`common/log.cpp`). If an independently reviewed native lab or measurement run already produced a JSONL log using upstream logging, import its bounded allocation records without starting a model:

```powershell
& $py -B -m alie.cli native-memory-report --log "$reports\reviewed-native.jsonl" --out "$reports\native-buffers.json"
```

Do not enable an unowned direct native listener or bypass the gateway to obtain logs. The current normal lab recipe does not automatically capture these native events. The importer strips unrelated log messages, validates rounded totals, rejects aliases, limits bytes and events, binds the input SHA-256 and marks results as backend-reported buffers. The same upstream event may be generated during a no-allocation fitting run; it cannot distinguish estimated placement from residency without separately reviewed provenance. Context bytes include more than KV. A device row may be a non-GPU device, and unaccounted memory is not just driver overhead. Never substitute these rows for measured resource ceilings or WDDM budget evidence.

## Reproducible software profiling

```powershell
& $py -B -m alie.cli profile-software --records 100 --repeats 5 --out "$reports\software-100.json"
& $py -B -m alie.cli profile-software --records 10000 --repeats 5 --out "$reports\software-10000.json"
& $py -B tests/benchmark_phase1_gateway.py --out "$reports\gateway-fixture.json" --requests 10
```

Run from source root with test dependencies for the fixture benchmark. The existing `alie.performance_eval` harness and previous raw v0.2.0/v0.3.0 evidence remain in the release. `profile-software` uses deterministic in-memory synthetic archive/citation/request cases; ordinary timings, tracemalloc and cProfile runs are separate. The manual gateway fixture benchmark uses actual Python process memory, ASGI application and two local TCP native-protocol fixtures; no model, no internet, no user state. For comparison copy the identical benchmark script into a separately extracted reviewed v0.3.0 source root and execute with the same interpreter and conditions. Do not treat the fixture response latency as actual GPU performance. Short runs do not establish leak-free operation. Do not run shared-runner latency as a strict CI gate.

## Freeze boundary

Freeze verified profiling interfaces and source checkpoint only. Full Phase 1 acceptance remains open: automated workload-stage integration, persistent low-overhead GPU telemetry beyond the current probes, precise job-wide process membership, native live buffer attribution, WDDM budget telemetry, GPU utilization, full per-workload dynamic attribution and actual Windows/GTX/RTX measurements. Record these as explicit gates rather than silently lowering the original specification. No Phase 2 changes in v0.3.1. Do not qualify hardware from diagnostic reports.

References reviewed for the native Windows semantics:
- https://learn.microsoft.com/windows/win32/api/psapi/ns-psapi-performance_information
- https://learn.microsoft.com/en-us/windows/win32/api/psapi/nf-psapi-getperformanceinfo
- https://learn.microsoft.com/windows/win32/api/sysinfoapi/ns-sysinfoapi-memorystatusex
- https://docs.nvidia.com/deploy/nvml-api/latest/api/structnvmlProcessInfo__t.html
