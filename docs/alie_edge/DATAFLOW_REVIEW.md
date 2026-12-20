# GTX 1650 Edge request dataflow review

Base commit: ef34323ad5225e104cc37b201e9fe54b0a8a0614.

## Architecture decision

Keep OpenCode Web v1 + Ollama + existing Salieri 16K-Q8 profile. Edge is a CPU-only optional gateway, not an additional inference engine. Direct Ollama remains the fallback.

```text
OpenCode Web — user-approved read/edit/grep/glob/bash
  | OpenAI-compatible requests
Edge: validate/auth + bounded JSON body
  | conservative estimated context and scope checks
  | bounded queue -> one lease -> one fresh resource probe
  | deterministic router (DIRECT default)
  | opt-in WEB or project MEMORY, only when pressure permits
  | temporary bounded evidence; drop optional evidence on estimated overflow
  | pooled HTTP/SSE -> validate status -> stream / cancellation cleanup
Ollama (single resident model; verified startup script)
  | CUDA inference on GTX 1650
```

## Corrected defects

- Admission no longer races on the active counter: reserve semaphore capacity before awaiting and count waiters only when full. Retrieval runs *inside* the admitted lease, not before admission.
- One resource snapshot per admitted generation, off the async event loop; use NVML directly when available, otherwise existing hardware diagnostics. Optional retrieval uses the lease's snapshot. This does not replace Windows WDDM accounting.
- The default queue is two, plus one active generation; the default request body cap is 2 MiB for the intended text-only model.
- Unscoped requests no longer share a fake project/session. Both scope identifiers are needed for cache reuse; memory management requires project scope. These are single-operator scope labels, not multi-user ACLs.
- Edge sends cleaned short queries to fixed public providers rather than raw IDE wrappers. Reject recognizable secrets, private paths and code-like inputs; disable the inherited unscoped web cache and unsolicited loopback search. Limit pending web worker jobs and response sizes. This is not complete DLP or DNS pinning.
- Fast estimated context accounting includes messages and tool schemas and reserves output/safety margin; optional evidence is discarded if it would exceed the estimate. No silent client history truncation.
- Separate upstream SSE HTTP headers from first bytes so status errors remain HTTP errors, and first-token keepalive works after upstream headers are available. Transport failures and incomplete streams are not successful terminal outcomes; cleanup releases the lease. Client disconnection is monitored during pre-response work.
- Profiles explicitly request shell/edit approvals, disable external-directory tooling, avoid sharing/autoupdate, preserve compaction, and disable the known search MCP in Edge/offline profiles. These templates need live OpenCode validation and do not sandbox arbitrary shell commands.
- Restored fail-closed legacy authoritative schema handling for unreviewed dialects and repeated alternation patterns; add the small URI validator dependency for the existing validation test. Edge does not execute tools or run managed inference.

## Remaining release gates

- Windows 11 + real GTX 1650 + Ollama + OpenCode Web qualification remains mandatory. Measure direct versus Edge prefill/decode, VRAM, working set, actual context, edit/tool approval reliability, cold/warm startup and sustained cancellation.
- No claims of latency, VRAM or task-success improvement without physical measurement. Resource probes are best-effort global telemetry, not model-specific WDDM admission.
- No automatic repository index/embedding and no extra inference pass. Project memory is opt-in and unscoped requests abstain. Web provider coverage is limited; do not treat snippets as authoritative software documentation.
- No native upstream ZIP in this Git checkout; managed-runtime release inventory fails closed. Historical release manifest is deliberately not re-sealed with fabricated source bytes. Restore the independently reviewed archive before attempting a managed release.
- Native vector test requires reviewed extension and SQLite development headers; optional vector support is not required for Edge.

## Software validation (Linux audit environment, Python 3.12)

- Original Edge baseline: 43 passed.
- Full isolated runner (`python -m alie.test_runner -j 2`): 926 passed, 9 skipped, 0 failed across 53 modules. The optional native vector build could not run because this environment lacks sqlite3ext.h.
- Final focused rerun after resource-probe and bounded fetch changes: 78 passed (Edge, legacy schema compatibility/finalization).
- Dependency check: no broken requirements. Diff whitespace check and compile checks passed.
- Native Windows / physical GPU / browser-based OpenCode end-to-end tests were not run in this Linux review environment.
