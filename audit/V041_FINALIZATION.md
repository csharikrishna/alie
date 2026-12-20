# ALIE v0.4.1 — Finalization audit

## Scope and provenance

Input: ALIE_040_updated.zip, SHA-256 `6e32408a86477622f05c2e90961f3fadada8a31160a38d6adbd253f1a1f709e7`.
All 557 manifest-listed files and archive CRCs matched. Embedded release manifest identity `e8762bcaa2fddef8cb50cbf0aa780bff845bb7842d5cb3e9f53b5245fbe8d5d3` passed strict Linux verification. Compared with supplied Windows v0.3.5: 49 existing files changed, nine added, zero removed. Input archive unchanged. No model download, Windows/GPU execution, privileged installation or live IDE access occurred here.

## Findings and corrections

| Finding | Correction | Evidence / limitations |
|---|---|---|
| Cross-platform launcher executable basename | Use Windows path basename semantics for Windows executable names | Existing Windows identity fixture passes; no live Windows process test here |
| Invalid client compatibility validation order | Validate option before platform gate | Existing fixture passes |
| Discarded tool schemas processed before four-tool policy | Apply validated name/permission and deterministic policy before schema adaptation | 55-tool synthetic benchmark, identical result digest, 55 -> 4 schema validations |
| Mutable schema references retained under content hash | Cache independent decoded snapshot; 32-entry cache, 64 KiB serialized schema bound | Mutation regression; actual memory of validator objects not fully measured |
| Unreviewed dialects, keywords and regex | Fail closed for unreviewed constructs; simple bounded regex subset; supported format checking | New safety tests; deliberately more restrictive client compatibility, not comprehensive JSON Schema support |
| Protected roles could be demoted by client labels; current tool results truncated | Role precedence, preserve current exchange, default no lossy reconstruction | Context regression tests; oversize requests can now fail; native admission still mandatory |
| Required tool downgraded to automatic | Reject when selected required tool unavailable | New test |
| Stream fragments published before authoritative argument check | Validate held native terminal events before publishing any tool fragments | Actual TCP upstream fixtures with ASGI public gateway; invalid rejected, valid delivered |
| Text-to-tool promotion could disagree with native protocol | Managed gateway refuses that option | New test; standalone filter helper retained, does not grant execution authority |
| Detached start/restart discarded ZCode mode | Forward explicitly selected mode through supervisor and child | CLI regression; actual Windows detached execution pending |
| PowerShell startup lacked compatibility option | Add worker-only ClientCompat parameter, wire setup StartLab when ConfigureZCode requested | Source inspection, script surface tests; PowerShell not executed |
| Calibration script expected wrong JSON shape and nonexistent id field | Parse first profile with Profile.parse, use canonical id | Source inspection; physical calibration pending |
| CPU-only installer advertised unsupported managed path | Reject early, correct docs | Current runtime still GPU-specific, not a CPU implementation |
| Migration docs mismatched CLI flag | Correct setup-plan worker-model and startup compatibility option | Source inspection |

## Testing

Initial uploaded baseline (isolated module processes, four parallel workers): 848 passed, 4 failed, 1 skipped; 45 modules. Two subprocess tests timed out during environment startup warmup. Subsequent test processes disabled unrelated environment startup warmup. Cross-platform identity and validation-order defects were corrected. Initial revised run failed only hard-coded version assertion; changed that assertion to 0.4.1, no coverage removed. Complete final run: 867 passed, 0 failed, 1 skipped, 46 modules, exit 0. All original modules preserved; one prior test file changed only for release version. 15 new tests. The existing Windows Job Object smoke is skipped on Linux. Pinned native sqlite-vec built and exercised. Separate focused run: 19 passed including 15 new tests and the four existing installation guide tests. Tests run on candidate source before final documentation/evidence/manifest publication.

## Performance

Warm synthetic 55-tool selection, 40 repetitions per release, same interpreter/workload. Median 2.1799895 ms -> 0.282029 ms (7.73x); traced allocation peak 271474 -> 20234 bytes (92.55% lower). Equivalent output SHA-256 `09c35047e71987de060422559ac36d3e49c5b67fed609266df74ac7d3c4ee259`. Raw samples and script included. Some concurrent test activity; not a physical model benchmark. Other runtime performance unchanged/unmeasured in this increment. Do not attribute previous historical benchmark results to this release without rerunning them.

## Remaining gates

- Live GTX 1650 revalidation with the updated native ZCode path. Strict context policy may reject the original oversized 55-tool workspace turn; adjust the client/tool inventory or use reviewed context preparation, never remove governing instructions. Native token admission remains enforced. Unsupported schema dialects or regex must fail closed.
- RTX 3060 independent install, artifact verification, calibration and real inference, throughput, resource peaks, tool calls and six-pillar quality. No guarantee that 16K/32K or the architect fits.
- CPU-only managed runtime and broader GPU class qualification remain incomplete. Hardware classification is advisory. Automatic safe-ceiling discovery, process-specific WDDM admission, proactive residency and full cross-workload scheduling are not complete.
- Full Windows filesystem/network isolation, actual vulnerability scans, complete native SBOM, live MCP, publisher signing and transactional installed-runtime upgrades/recovery remain pending. Do not treat Job Objects or source staging as those guarantees.
- Real-model negative retrieval abstention, engineering-task correctness and native token efficiency remain unqualified. Physical 30-minute/8-hour soak and leak tests remain required. No first-party license selected.
- No claim of maximum achievable GPU performance or production approval. Preserve the working installation, use detached fresh source/checkpoints, and qualify each host.

Decision: freeze this as a Linux-regression-verified software candidate for physical Windows revalidation. Do not replace the known-working GTX 1650 setup blindly.
