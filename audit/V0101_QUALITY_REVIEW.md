# ALIE v0.10.1 — Adversarial quality review

## Release disposition

**Lab installation candidate only. Do not approve production deployment.** This is a targeted review of release, request, streaming, watchdog and ledger boundaries in the actual v0.10 code. No native Windows, CUDA, live llama-swap, real model quality, ZCode, WDDM or long physical soak claim is made. Earlier Linux native fixture evidence is historical, not a rerun of this release.

## Defects with reproduced witnesses

| Failure mode | Original behavior | Correction / observable assertion |
|---|---|---|
| Staged release missing bundled source | Source ZIP omitted from release inventory and staging | Bundle retained and hashed; corrupted copy rejected; missing lock/bundle pair rejected |
| Expensive tool schema | Valid branch or quadratic constructs reach runtime | Bounded structural subset; reject before runtime; ordinary property names still allowed |
| Alternate wire tool or non-assistant role | Unvalidated function_call or role could pass | Reject before forwarding; choice envelope also restricted |
| Inconsistent token total | Accepted contradictory accounting | Require total = prompt + completion when supplied |
| DB commit failure after generation | Durable quarantine could fail and health still reported READY | Independent permanent fault latch; abort once; no successful tool/DONE, health and subsequent requests fail closed |
| DB read corruption | Unhandled exception; no containment trigger | Fail-closed health and one containment attempt |
| Reserve breach after last native response | Valid-looking tool output and DONE delivered | Fresh memory check before durable completion; withhold terminal data and quarantine |
| Slow partial request uploads | Reader bodies not included in application admission capacity | Eight total reader/execution slots; excess rejected, released on cancellation/error |
| External SQLite writer lock | Five-second synchronous event-loop stall | 250 ms lock wait; error triggers fail-closed containment |
| Duplicate content headers | Ambiguous first header accepted | Reject duplicates before dispatch |
| Interrupted setup | Receipt left as running | Mark interrupted and exit nonzero; do not authorize launch |
| Test process stall | Setup could wait indefinitely | Two isolated regression groups; bounded subprocess timeout, diagnostic stack dump; no success on nonzero exit |

The schema subset is intentionally narrower than arbitrary JSON Schema and may reject real client tool definitions; this is a compatibility gate, not production readiness. Native `common/chat.cpp` and `tools/server/server-chat.cpp` in the bundled pinned source were inspected to confirm normal text, reasoning and structured tool fields. Actual client/runtime behavior still needs requalification.

## Evidence, not test-count targets

`tests/test_release_faults.py` tests observable behavior at the public API and storage boundary. The first 14 cases were executed against the unmodified v0.10 ZIP and all failed for the expected defect; all 14 passed on the patched code. A fifteenth case exercises the new test-runner timeout/nonzero-exit behavior. Old regression suite and new suite were executed in isolated groups (217 passed + one Windows skip, and 66 passed before the runner-only addition). All 15 focused cases passed after adding the runner. See logs. Single-process combined runs stalled and were terminated; root cause not established. The installer now runs bounded separate groups; a stall blocks setup rather than being treated as success. Timing assertions are local test evidence, not real-time guarantees.

## Outstanding risks / acceptance criteria

1. Native Windows build, vendor toolchain install, package download and launch are not executable here. Verify installation on clean Windows and interrupted installation with real vendor processes. Verify DLL dependency closure and actual release/runtime rollback, not just source selection.
2. Job Objects, named mutex, process-tree exit, private listener ownership and real upstream unloading need Windows failure injection. Never bypass the quarantine latch. Verify actual native cancel during prefill and decode, disk/driver failure, hung process and restart.
3. WDDM process-budget and shared GPU memory accounting remain incomplete. Global NVML headroom is not a substitute. The watchdog is not a real-time independent hardware supervisor: synchronous parsing/storage and OS calls can still stall it. Test physical pressure, paging, temperature, SSD failure and recovery.
4. Validate actual ZCode tool schemas, context compaction, tool-call correctness, prompt/token parity and user-approved tool execution. The stricter lab subset may require carefully bounded compatibility work.
5. Qualify 9B and 35B on RTX 3060 using real tasks and comparable baseline runs, including cold/warm load, latency, context, task correctness and memory peaks. No performance improvement is claimed by this patch.
6. Eight-hour physical soak, sustained competing build load, secure LAN/SSH setup and real model-switching remain release blockers. Source ZIP hashes establish integrity of supplied bytes, not authenticated Git provenance or dependency publisher trust. No claim of a complete line-by-line audit or perfect security.
