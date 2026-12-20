# ALIE repository guide — v0.10

## Architecture: reuse upstream, do not duplicate inference

ALIE is a Windows-first local inference lab and qualification layer. ZCode owns logical agents, repository state, tools and permission decisions. The gateway owns validation, exclusive request admission, complete context checks and stream verification. llama-swap is the sole normal model lifecycle owner. llama.cpp and separately qualified runtime candidates own native inference, CUDA, GGUF, KV and expert caching. Windows Job Objects supervise the process tree, not individual scheduling. One generation and one resident model are the initial design; phase-aware worker/architect alternation is intended, not simultaneous model residency.

```
ZCode (remote agent later) -> authenticated loopback gateway :8090
    -> request validator + shared SQLite lease + resource watchdog
    -> llama-swap :8091 (private lifecycle owner)
    -> native runtime :8101 (private token count, slots, inference)
    -> CUDA / CPU / SSD
```

No tool execution in the backend, no public LAN bind, no cloud fallback, no silent model substitution, no replay after partial output, no release after uncertain cleanup. Input tokens are counted by the active native model; a documented context size is not assumed to be usable under ZCode. Native Windows WDDM is an outstanding gate.

## Module map

| Module(s) | Responsibility |
|---|---|
| `install.py`, `scripts/Setup-ALIE.ps1`, `scripts/Start-ALIE.ps1` | Setup orchestration, verified source/model/build reuse, explicit lab start |
| `source_bundle.py`, `acquire.py`, `native_build.py` | Source provenance, exact snapshots, isolated native build recipes |
| `artifacts.py`, `model_fetch.py`, `architect.py` | Artifact integrity and model candidate metadata |
| `hardware.py`, `lab_monitor.py`, `governor.py` | Global telemetry, resource reserves, watchdog |
| `registry.py`, `profiles.py`, `calibration.py`, `m3_evidence.py`, `m3_bundle.py` | Immutable profiles, comparison and evidence qualification |
| `requests.py`, `protocol.py`, `parity.py`, `context_probe.py` | Request and SSE contracts, usage, tool calls, native context parity |
| `ledger.py`, `controller.py` | Queue, exclusive lease, state transitions, quarantine and recovery policies |
| `lab_runtime.py`, `lab_service.py`, `lab_deploy.py`, `winjob.py` | Private native HTTP seam, client API, trial configuration, containment |
| `m4_service.py`, `m4_deploy.py`, `m4_workflow.py`, `m4_probe.py` | Dual-model lab, role/phase plans, handoffs and client compatibility |
| `m5_checks.py`, `m5_release.py`, `m5_acceptance.py` | Security/soak probes, offline release selection and acceptance |
| `lab_bench.py`, `probe.py`, `cli.py` | Operator commands and measurements |
| `config/` | Candidate pins, source inventories, constraints and examples |
| `tests/` | Regression tests including loopback HTTP doubles, not GPU benchmarks |
| `audit/` | Historical native evidence and current release results |

## Request lifecycle

Auth/strict validation → bounded queue → one durable lease → resource preflight → upstream prepare and native token count → safe generation → validated SSE/JSON → direct idle check → reconcile lease. Context overflow is a recoverable client error only after verifying healthy idle residency. Unsafe pressure, cancellation or uncertain cleanup requires quarantine and supervised termination. Model switching requires old process eviction proof before cold admission of the new alias. See `ALIE_Interface_and_Dataflow_Audit_v1.3.md` for detailed contracts.

## Public lab endpoints

`GET /health`, `GET /v1/models`, `POST /v1/chat/completions` with bearer authentication. Nothing else is forwarded from IDE clients. llama-swap and native endpoints are private, bound to loopback and authenticated. The model and runtime registry are candidate manifests, not automatic runtime promotion. Worker and architect may eventually use different qualified engines but share one lifecycle manager. Current direct-I/O support and alternate runtime recipes are experimental.

## Development and tests

For development on Linux (no physical lab): `python -m pip install -e '.[test]'`, `python -m pytest -q`. Python 3.11+ supported by package metadata; setup chooses Windows Python 3.12 x64. On Windows use Setup. Native fixtures in `audit/native-v09/` are tiny random-weight tests; they do not measure coding quality. Preserve existing contracts, run tests, and document new dependencies, API changes and upstream provenance. Do not copy incompatible CUDA kernels or schedulers from other upstreams without evidence.

## Document order

1. `INSTALL.md` is the current operator entry point; it supersedes historical installation instructions.
2. `ALIE_Master_Wiring_Blueprint_v1.2.md` and `ALIE_Interface_and_Dataflow_Audit_v1.3.md` describe design and protocol requirements.
3. `M6_NATIVE_RUNTIME_V09.md` explains source restoration, CPU evidence and alternative runtime experiments.
4. `M1_M2_M3_LIVE_LAB.md`, `M3_ARCHITECT_QUALIFICATION.md` cover physical model evaluation.
5. `M4_MULTI_AGENT.md`, `M5_RELEASE_ACCEPTANCE.md` cover client workflows and final acceptance.
6. Historical documents retain their original milestone status and may describe limitations now corrected in later releases. Latest audit and setup docs take precedence.

## v0.11 modules

- `agent_store.py`: versioned per-agent JSON state, atomic checkpoints, archives, dependencies and event journal.
- `agent_client.py`: local HTTP intent/commit, reviewed compression proposals and one-step advance.
- `agent_cli.py`: operator JSON interface.
- `ledger.py` / `lab_service.py`: bounded model affinity, optional per-agent limits and operation correlation.
- `parallel_probe.py`: isolated native two-slot experiment only.
- `install.py` / `Start-ALIE.ps1`: optional reviewed dual-lab launch.

See [AGENT_MEMORY.md](AGENT_MEMORY.md).
