# M1/M2 engineering review

## Evidence

- Original baseline: 40/40 tests passed before changes.
- Re-ran both pinned Git acquisitions; both blocked. Direct `git ls-remote` returned `Could not resolve host: github.com`. See `acquisition-v0.3.json`. No actual checkout/build was completed; existing candidate pins preserved.
- Regression suite now includes the original suite and M1/M2 tests. See `test-result-v0.3.txt`.
- No real CUDA hardware, Windows execution, ZCode integration, or model weights in this environment. No production API/key or runtime installed. No external repo modifications.

## M1 fixed in this tranche

| Finding | Remediation |
|---|---|
| Windows device/alias paths accepted on Linux | Reject device names, trailing dot/space, unsafe components |
| Conflicting shard totals grouped independently | Reject mixed totals for the same prefix |
| Telemetry timestamp assigned after slow probe | Timestamp at beginning to avoid undercounting age |
| Untrusted malformed tool shapes | Strict object/list/index checks |
| Unbounded denial endpoint body read | Stream status check without body buffering |
| Nonstream response lacked elapsed deadline checks | Bound incremental JSON reading and check deadline; actual hard wall-clock cancellation remains live work |
| Git hook path was Unix-specific | Empty temporary hook directory and restricted Git protocol settings |
| Renderer could accept unrelated GGUF identity | Require recorded worker source/revision/quantization and published size/hash before artifact verification |

## M2 status

Implemented and tested as offline/simulated: model/runtime/profile registry, immutable content IDs, evidence assessment, comparable ranking, staged calibration planning, request normalization, resource policy, queue/lease arbitration in a shared SQLite domain, state transitions, epoch invalidation, cancellation, quarantine and interrupted-request recovery.

Not completed: M1 physical baseline, live WDDM monitoring and Windows singleton/Job Object proof, actual prepare/count/generate/cancel seam, actual streaming gateway, rollback and live deployment, real benchmark execution, authenticated evidence, cross-quantization calibration, task orchestration and ZCode. Policy tests prove logical behavior only. Do not infer that any reported model can fit, that every API works, or that the service is production-ready.
