# M2 control-plane implementation contract (v0.3, amended by v0.4)

**v0.4 amendment:** after grant, atomically claim `PREPARING` before any adapter preparation; `dispatch` requires `PREPARING`. Cancellation and restart include this state. Noncritical busy pressure drains the current generation rather than requesting immediate cancellation. Critical or invalid telemetry requests cancellation and reconciliation. The M3 offline evaluator adds the separate architect gate; base M2 assessment still cannot approve an architect.

## Scope and safety status

This tranche intentionally implements pure policies, durable metadata, and a simulated adapter before the pinned native lifecycle seam is available. It does not replace llama-swap or provide a live gateway. Original architecture v1.2 and interface audit v1.3 remain authoritative. The release is not runnable as a production inference service. The existing M1 isolated-lab preparation instructions are preserved.

## Module wiring

```
local manifest/artifact -> Registry -> content-addressed records
hardware/model/runtime/config identity -> Profile -> phase budgets
profile + measured report -> assess -> rank (advisory)
profile list -> calibration plan (offline)
validated synthetic request -> Ledger queue -> exclusive lease
    -> cold/warm policy -> simulated prepare -> warm policy
    -> native token-count contract (simulated) -> context check
    -> warm policy -> dispatch -> simulated pressure poll
    -> reconcile -> durable outcome OR quarantine with lease retained
```

No duplicated runtime loader, no fake /load endpoint, no inference bypass. Simulated lifecycle methods are NOT a protocol description of llama-swap endpoints. Live implementation requires actual pinned source and contract qualification. A boolean reconciliation result in tests is an abstract observation, not evidence that a CUDA process is idle. On live restart a Windows host-wide mutex plus process-tree/creation-identity verification must precede reopening. Do not point two ledgers at one GPU.

## Records and API

All records use JSON schema version 1 and canonical SHA-256 content IDs; file sizes and resource budgets are in bytes. `model_hash`, `runtime_hash`, `host_hash` and `config_hash` are distinct SHA-256 values. Manifest artifact `files` entries are exactly `path`, `sha256`, `bytes`. Paths are relative to an operator-approved artifact directory. The registry does not verify a publisher signature or ensure that a file cannot change after hashing; the installer must enforce immutable directories and reverify before execution. File records are intended for single trusted local administration.

- Model manifest keys: `schema,source,revision,lineage,quantization,template_hash,tokenizer_hash,license,files,capabilities`. Source restricted to HF HTTPS; revision 40 lowercase hex. Capabilities map string names to booleans. Lineage and license are operator metadata; actual license and provenance audit is separate.
- Runtime manifest keys: `schema,name,commit,platform,build_flags,adapter_version,license,files,capabilities`. Runtime names initially llama.cpp, tandem.cpp, RustingStrata; platform windows-x64. Registering does not qualify a runtime, permit execution, or set launch arguments.
- Profile keys: `schema,alias,model_hash,runtime_hash,host_hash,config_hash,context,output,peaks`. Context 8192 or 16384; output <=4096 and less than context. `peaks` contains `cold,warm,decode`, each with `ram,vram,commit,wddm` nonnegative integer incremental budgets. The host adapter still needs to derive a stable fingerprint with driver and hardware identity and measure WDDM process budget.
- Evidence keys: `schema,profile_id,fixture_hash,environment,gates,prompts,tool_trials,tool_valid,task_trials,task_passed,ooms,ttft_p95_s,decode_tps,task_wall_s,peak_ram,peak_vram,evidence_hash`. Gate keys are `source_build,artifact_integrity,containment,route_isolation,token_parity,cancellation,resource_monitoring,coding_correctness`. Environment `simulated` never passes. `physical_windows_rtx3060` is a claimed evidence environment, not proof. Gates require 30 prompts, 100 tool cases with >=98% valid, 12/12 tasks, zero OOM, >=15 decode TPS and positive timing measurements. All are provisional, deliberately strict criteria; separate M3 architect and M5 soak gates are not implemented. No assessment confers production approval.
- Ranking input: JSON list of `{"profile":"path/to/profile.json","evidence":"path/to/evidence.json"}`. Comparison requires same exact model hash (thus same quantization), host, alias, context/output, fixture and coverage. Rank gated correctness first, then task time, memory, TTFT, throughput. Cross-quantization comparison and confidence intervals remain future work. No automatic runtime promotion.
- Calibration-plan input: JSON list of full candidate profiles with an existing 8K worker baseline hash. A trial plan only, not execution. Each challenger depends on baseline acceptance, must pass each stage, and stops on failure.

## Ledger behavior

SQLite WAL, BEGIN IMMEDIATE for state mutations. Admission is one owner within the same database, 8 waiters, 16 MiB queue metadata accounting, 4 MiB/request and 180 s deadline. Only the selected profile can enqueue. Activation changes configuration epoch and invalidates queued requests. A failed activation preserves the previous pointer and quarantines; actual runtime rollback is not implemented. Metadata only; payload bytes are not persisted. The test controller validates after grant; actual ingress must validate before queueing and reserve the measured byte budget. No real API uses this ledger yet. Persistent retention, schema version/migration, bounded event store, OS-wide singleton and durable deployment journaling need implementation before real use.

## M2 unfinished gates

1. Obtain/build pinned upstream source; enumerate and qualify exact runtime routes and auth grants.
2. Verify the physical 8K worker baseline (CUDA, memory and cancellation) and compare 16K.
3. Prove atomic prepare/count/dispatch under a single lifecycle owner; extend upstream only if required.
4. Implement actual Windows telemetry including WDDM and process containment; add real periodic monitoring independent of generation output. Verify cancellation and process-tree exit; measure reserves with WSL builds.
5. Bind policy and durable lease to exact approved API routes, enforce ingress and streaming limits, validate SSE/tool fragments and reconcile actual upstream quiescence. No automatic replay. Real request-body accounting and opaque request IDs need binding. No endpoint 8090 until these gates pass.
6. Build hardware calibration runner, evidence provenance and real task fixture execution; then reversible deployment, retention, versioned DB migrations, verified rollback, tests on Windows.

See `audit/M1_M2_REVIEW.md` for reproducible evidence and residual risks.
