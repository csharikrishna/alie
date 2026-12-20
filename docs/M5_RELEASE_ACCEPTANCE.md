# M5 — Release hardening and acceptance, v0.7.0

## Status and scope

RTX 3060 12GB / 16GB Windows remains the only initial hardware target. M5 adds actual operator tools and regression tests; the release is still LAB_ONLY. Pinned upstream binaries and weights are not bundled. No physical NVIDIA, Windows or ZCode run was performed here. Do not authorize production from a test count, an operator flag, or a hash of a self-reported benchmark. M0 acquisition is blocked by DNS in this environment. M1–M4 physical gates remain mandatory. The `m5-assess` command reports eligibility for independent review, never starts a process or approves deployment.

## M4 revalidation and corrections

- FIFO expiration runs even while the GPU lease is occupied, so queued work no longer waits beyond its own TTL merely because another request is generating.
- Single-model Windows lab now requires an exclusive clean manager topology at startup and manager-plus-runtime topology before dispatch and after generation. This matches dual-lab containment checks; physical verification remains mandatory.
- Reject duplicate Authorization headers and unsupported content encodings at the gateway. Media type is normalized case-insensitively. Private routes remain unregistered. This is a loopback lab, not a general network-facing security boundary.
- Reject Windows case-folded duplicate file/scope paths and edits to `.git` metadata in advisory handoffs. No claim of actual filesystem sandboxing.
- Authenticated health includes plan ID, host fingerprint, configuration epoch and process-instance nonce so a soak can detect restart/reconfiguration. `READY` is ledger readiness, not a complete hardware health certificate.
- Actual loopback TCP disconnect during architect generation must quarantine the lease, call the lab abort handler and reject subsequent inference. No replay or silent fallback.

## 1. Preparation and release staging (offline)

Review all pinned source, binary and model artifacts using the M1–M4 runbooks. The existing PowerShell preparation and reviewed build scripts are retained. The release store stages **source files only**; it does not install Python packages, launch inference, switch a live runtime, or replace the Windows supervisor. Dependency hashes, signatures, actual upstream build provenance, ACLs, and native runtime qualification must be reviewed independently. Keep your staging store, release manifests, telemetry and secrets in private directories outside the source tree. Review included files before release. Only use the supplied reviewed source tree, not a workspace containing real credentials or user logs. File digests verify content against a separately trusted digest, not authorship.

```powershell
$py = '.venv\Scripts\python.exe'
& $py -m alie.cli m5-inventory --source . --out C:/ALIE/release-v07.json
# Compare the returned ID with the independently reviewed canonical manifest digest.
& $py -m alie.cli m5-stage --store C:/ALIE/releases-store --source . --manifest C:/ALIE/release-v07.json --expected <reviewed-release-id>
& $py -m alie.cli m5-select --store C:/ALIE/releases-store --release-id <reviewed-release-id> --expected-current NONE --offline
& $py -m alie.cli m5-release-status --store C:/ALIE/releases-store
```

The staged source directory is `<store>/releases/<id>`. Staging copies only explicitly inventoried files, verifies every SHA-256 and byte size, rejects symlinks and case aliases, and verifies the staged content again before selection. SQLite serializes compare-and-swap selection. When testing a new release, stop the previous lab and independently verify all processes/ports have exited first. `--offline` is an operator attestation, not process-exit evidence. Install in a fresh private venv and run all prior baseline tests again. Only use normal `serve-lab` / `serve-dual-lab` commands with exact verified artifacts, never start from an edited configuration. The pointer does not imply runtime readiness. Do not stage and select while running from the same mutable source or allow untrusted writes into the store.

Rollback after stopping/reconciling the lab: stage both independently verified versions, select the candidate with its expected current digest, then:

```powershell
& $py -m alie.cli m5-rollback --store C:/ALIE/releases-store --expected-current <candidate-id> --offline
```

The old release is reverified before selecting it. Tampering/stale selection rejects. Install/test the previous version separately, keep previous evidence, and reconcile runtime state before any startup. No automatic production rollback or installation is claimed.

## 2. Security probes

After successful M1–M4 physical lab startup (loopback only, no other clients):

```powershell
& $py -m alie.cli m5-security --dual --isolated-lab --report C:/ALIE/m5-security.json
```

Omit `--dual` only for the single worker. Key is prompted or read from private `ALIE_LAB_KEY`; never put it in a report or Git. The probe checks exact catalog, authenticated idle lab state, missing/duplicate authentication, unknown models, malformed JSON, compressed bodies, wrong media type, and unavailable management/Swagger routes. Negative probes use only synthetic inputs and do not execute tools. Stop and investigate on any failure. Do not use this on another person's service.

## 3. Soak workflow

Complete individual worker and architect qualification first; use the actual dual plan/profile host fingerprint from the rendered trial. Run an initial short dry run, then a fresh eight-hour trial with a **new** report path. No parallel clients; the purpose is verifying a single supervised service, not load testing. Run on the actual Windows desktop with the GPU and normal development workload (separate authorized build/test work) as specified in M1–M4. Collect Windows WDDM process budget, shared GPU memory, commit/RAM, disk paging, process tree and actual runtime logs, redacted and independently tied to this plan/session. Those physical collectors and proof remain outstanding; global NVML memory is not an equivalent substitute.

```powershell
& $py -m alie.cli m5-soak --dual --isolated-lab --plan-id <dual-plan-id> --host-hash <host-fingerprint> --duration 28800 --interval 10 --report C:/ALIE/soak-001.json
```

One sequential cycle: worker text → worker forced synthetic tool → architect text → architect forced synthetic tool → worker text. Requests require usage evidence, check protocol and expected model, and re-read idle health identity before/after each generation. No synthetic tool is executed. The report is atomically checkpointed before and after every attempt; a failed or interrupted trial is retained, **not resumed and counted as uninterrupted**. Restart or epoch change stops the run. No automatic retry. A monotonic eight-hour record is necessary but not sufficient: independent telemetry must establish actual hardware conditions and continuous availability. The CLI does not certify physical provenance. A short test cannot satisfy acceptance. Use `m4-probe`, `lab-bench`, M3 paired repository tasks and actual ZCode tasks separately; synthetic tool success is not coding success.

## 4. Failure-injection matrix

The software suite exercises the following scenarios against independent loopback doubles (not real GPU): truncated SSE, busy native slot after terminal response, malformed tool arguments, wrong model, invalid usage/count, failed cold preparation, memory reserve pressure during a stalled generation, idle pressure, cancellation, mixed alias FIFO, failed eviction, insufficient headroom after eviction, duplicate auth, unexpected routes, expired queue while leased, disconnect mid-architect generation, stale release pointer, altered artifact, changed service instance and missing evidence. Windows Job Object test remains platform-specific. For physical execution use a disposable lab and run **one scenario per fresh supervised trial**: record initial process tree, inject controlled interruption or test load, confirm no `[DONE]`/tool success if incomplete, verify UNKNOWN/quarantine and owner retention, verify contained shutdown, then manually reconcile before a new trial. Do not force memory exhaustion on the host; approach configured reserve thresholds with measured load instead. The tests cannot certify real runtime cancellation or memory release.

## 5. Acceptance record

Copy `config/m5-acceptance.example.json` into a private evidence directory. Replace all null placeholders with actual release/plan/host hashes, and set environment to `physical_windows_rtx3060` only for a real trial. Each passed gate needs its own relative evidence file and SHA-256. Keep logs small, redacted and independently reviewed. Supply the actual soak report similarly. `m5-assess` verifies file hashes, identities, time/sequence and basic completion checks; it cannot establish that a claim in a file is true. Gate evidence must be independently checked against logs, traces, process topology, test artifacts and actual repository outcomes. A passed review-eligibility result is never authorization.

```powershell
& $py -m alie.cli m5-assess --root C:/ALIE/evidence --record C:/ALIE/evidence/acceptance.json
```

Final prerequisites: exact pinned acquisition/build; native Windows containment; true WDDM and shared GPU memory monitoring; single model physical qualification; 35B advantage on matched repository tasks; actual model switching/cancellation/recovery; full physical failure-injection; installed ZCode remote execution, real tool permissions and context-compaction compatibility; independent comparative coding evaluation; tested physical update/rollback; security and eight-hour dual soak. None may be waived by a simulated test. Optional tandem.cpp/RustingStrata adapters and direct SSD/lazy/speculative optimizations remain research candidates, not supported features. Production start remains disabled.
