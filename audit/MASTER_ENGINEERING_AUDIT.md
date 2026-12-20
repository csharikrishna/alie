# ALIE v0.13.1 — Master engineering audit and release acceptance

**Disposition: controlled desktop qualification candidate; NOT production-qualified.**

## A. Scope, methodology and limitations

Baseline: user-supplied ALIE v0.13 deployment ZIP, imported without changing the original into a separate Git worktree (baseline commit `1e09660`). Reviewed the repository structure, current operating docs, architecture/dataflow and historical evidence; inspected the active inference, ledger, agent, knowledge, network, asset, deployment, source verification, release, parser and qualification paths. Inspected selected actual upstream source interfaces from the bundled core and supplied knowledge snapshot. This is a targeted, risk-based source and execution audit of the important paths, not an exhaustive formal verification of every upstream or ALIE line. Full Windows installation, live native swap and actual hardware are outside the environment. Unknowns remain blockers, not implicit passes.

Method: understand contracts, reproduce failures in baseline, patch root causes, rerun the same witnesses, re-read affected boundaries, execute isolated regression modules, exercise existing native CPU server and native vector extension, document limitations, package and independently verify. No new mandatory runtime dependencies, no new model downloads, no user files or services touched. Previous reports are historical evidence only. No tests deleted. The existing rerank fixture was updated to supply the correct expected identity so its invalid-score check still reaches the intended code path.

## B. Architecture inventory and upstream ownership

The full source-level module index (`MODULE_INVENTORY_V0131.md`) lists every Python module, its imports and top-level definitions. The following map describes the active component ownership rather than promising that all prototype paths are production adapters.

| Component | Modules / implementation | Responsibility |
|---|---|---|
| Native inference and lifecycle | bundled llama.cpp, llama-swap; `lab_runtime`, `lab_service`, `m4_service`, `configure`, `lab_deploy`, `m4_deploy` | Native engine computes; swap loads/evicts; ALIE gateway validates, admits, verifies completion and supervises. No second lifecycle manager. |
| Artifacts and install | `model_fetch`, `artifacts`, `acquire`, `source_bundle`, `native_build`, `install`, PowerShell scripts | Pinned source/weights, hashes, build, startup receipt. No automatic approval. |
| Hardware and runtime profiles | `hardware`, `lab_monitor`, `winjob`, `resource_gate`, `governor`, `profiles`, `registry`, `architect`, `calibration`, `m3_bundle`, `m3_evidence` | Measured budgets and experiment policy; Windows containment; resource gate; candidates, not implicit promotion. |
| Admission / protocol | `ledger`, `controller`, `requests`, `protocol`, `db_scope`, `common` | Exclusive lease, bounded affinity queue, typed state, strict wire format. `controller` is a policy/testing path; live lab uses `lab_service`. |
| Memory and coordination | `agent_store`, `agent_client`, `agent_cli`, `compression_review`, `m4_workflow` | Checkpoints, reviewed compaction, dependency gates, operation journal; not ZCode's private context. |
| Knowledge and research | `knowledge_store`, `knowledge_repository`, `knowledge_web`, `knowledge_worker`, `knowledge_documents`, `knowledge_embed`, `knowledge_assets`, `knowledge_native`, `knowledge_cli`, `knowledge_mcp`, `knowledge_eval` | Workspace-scoped sources, bounded acquisition, Git sync, FTS5/vector/rank fusion, CPU model adapters, external research approval, MCP stdio. |
| Qualification | `probe`, `parity`, `context_probe`, `parallel_probe`, `lab_bench`, `m4_probe`, `knowledge_mcp_probe`, `desktop_acceptance`, `m5_checks`, `m5_acceptance`, `test_runner` | Evidence collection, experimental CPU/native checks, no automatic physical certification. |
| Release / CLI | `m5_release`, `cli`, `__init__` | Verified offline staging/selection, operator interfaces, package metadata. |

### Actual upstream source checks

- Bundled llama.cpp: `tools/server/server.cpp` defines native token-counting endpoint; runtime token parity additionally exercised on the actual compiled native server. Native computation, model templates, KV/expert cache remain upstream.
- Bundled llama-swap: `internal/process/process_command.go` contains process lifecycle/readiness; `internal/server/api.go` contains unload and proxy routes; `go.mod` requires Go 1.27.3. Actual native swap build is blocked here (Go 1.23.2). Do not rewrite or down-version upstream to hide the blocker.
- SQLite owns transactions, FTS5 and indexing. sqlite-vec native extension supplies distance computation; ALIE owns source scoping and rank fusion. The supplied native extension was exercised this turn with deterministic embeddings. No new vector database.
- Hugging Face Hub owns download transport; ALIE verifies revision and content identities and publishes reviewed artifacts. Source archive commit labels are not independently authenticated Git trees. Local hashes are integrity checks, not signatures or protection from a malicious local operator.
- Supplied MCP v2 snapshot: `python-sdk/src/mcp/server/mcpserver/server.py` contains `MCPServer`, tool registration and `run('stdio')`; client session has initialization and `call_tool` APIs. Actual SDK not installed here. Do not use v1 FastMCP as a substitute. Supplied FastEmbed text/cross-encoder source confirms `specific_model_path`, embedding size, query/passage methods and rerank shape; actual installed wheel and model behavior remain unverified. Trafilatura and document libraries own extraction, not network permissions. Binary document libraries exercised in existing regression modules. No additional upstream code merged in this pass.
- Alternative inference forks, QMD, browser automation and multilingual AST tooling remain references/experiments or missing features. No proof that alternative runtimes would improve this hardware. Preserve reviewed upstream license files; no new redistribution of external source in this patch.

### API / transition inventory

| Boundary | Input and output | Trust / persistence / failure |
|---|---|---|
| ZCode → gateway | Authenticated GET `/health`, GET `/v1/models`, POST `/v1/chat/completions`; model alias and strict JSON, optional context/operation headers; JSON/SSE | Loopback bearer, size/queue/deadline limits. No implicit fallback. Unauthorized or invalid input rejected. No private admin proxy. |
| Gateway → ledger | Plan/epoch, request ID, bytes/deadline, operation and execution profile | SQLite transaction; owner and active row must agree, exclusive grant; cancellation/expiry; unknown or corruption blocks work. |
| Gateway → resource gate and adapter | Reviewed cold/warm budgets, model profile, normalized body | Same-user native Windows OS lock; verify current memory, actual process identity, previous eviction; runtime errors quarantine, not auto-replay. |
| Adapter → runtime | Private authenticated readiness/slots/models/token-count/generation and management paths | Native prompt count, complete SSE/JSON, verified idle, final reserves before terminal success. Native runtime actual Windows integration pending. |
| Managed agent → gateway | Current revision, durable operation ID, context budget, explicit model | Individual checkpoint, intent committed before HTTP; only known pre-dispatch busy/context failures return to READY; unknown state persists. |
| Agent → tools | One pending validated call and explicit operator approval | ZCode authority or managed knowledge-only adapter; journal before action, store exact result against operation, denied before start records nonexecution; no automatic replay. |
| Tool → knowledge | Workspace, query/symbol/chunk ID; structured evidence | Separate SQLite domain; exact source version/hash, raw and extracted content, trust label; wrong scope or corruption rejected. |
| Research → provider | Explicit enabled web tools; approved nonsecret query or URL | Persistent quota, pinned public HTTPS, TLS, bounded worker; separate trusted loopback SearXNG; no personal browser state. Provider may log queries; no complete DLP. |
| Knowledge acquisition → index | Approved source path, raw content, extracted text, parser identity | Transactional active source replacement and historical evidence; Git observations before and after transaction, not FS snapshot isolation; parsing/embeddings in bounded workers. |
| Memory → next agent | Reviewed completion, dependency IDs, evidence hashes, recent messages and reviewed summary | Immutable DAG; no automatic DONE on truncated output. Evidence hashes are operator-supplied, not independent proof of tests. Compression is lossy and review-gated. |
| Setup → launch | Receipt, artifact hashes, positive measured budgets | Private NTFS directory, setup lock, bootstrap marker, exact manifest receipt binding; no unqualified activation. |

See `docs/OPERATIONS_V0131.md` for exact current operator API, configuration, security model, setup, recovery, remote connectivity boundaries and hardware qualification; historical architecture v1.2/v1.3 are retained. All six pillars cooperate through these interfaces. The complete controlled research-to-knowledge-to-architect workflow test uses actual local gateway, database and HTTP exchange with scripted model/web content, not real model task quality. Local action permission remains ZCode/operator-controlled.

## C. Confirmed issue register

Each dynamic issue below was reproduced on a pristine v0.13 checkout with the same `tests/test_master_audit.py` witnesses; all 12 failed there and passed on v0.13.1. Logs: `v0131-baseline-witnesses.txt`, `v0131-regression.txt`, `v0131-focused.txt`. Severity describes potential impact under the local trusted-operator deployment, not a claim of remotely exploitable vulnerabilities. Source-confirmed PowerShell bug separately labelled.

| ID / severity / pillar | File/function; root cause and trigger | Impact and minimal correction | Witness and status / regression risk |
|---|---|---|---|
| 001 Critical Coordination | `ledger.py:Ledger._control/read`; owner cleared but active row remains, grant sees free owner | Could grant second lease; active-row/owner/epoch/profile invariant in READY plus consistent read snapshot and active-only partial index | `test_corrupt_lease_cannot_grant_second_request`; fixed, full ledger/gateway tests pass. Recovery/quarantine intentionally retain uncertain state. |
| 002 High Reasoning | `lab_runtime.py:verify_usage`; absent non-stream usage accepted | Completion lacks token evidence; require usage for nonstream and requested streaming usage | `test_missing_nonstream_usage_is_not_success`; fixed. Non-requested streaming usage remains optional; third-party runtime compatibility needs qualification. |
| 003 High Knowledge | `knowledge_store.py:ingest_file`; manual path did not apply repo credential guard | Secret patterns persisted; reuse approved path and shared scanner | `test_manual_ingest_rejects_credential_content`; fixed; intentional false positives possible, no full DLP. |
| 004 High Knowledge | `knowledge_documents.py:ingest_document`; extracted text not scanned | Sensitive extracted content indexed; reject raw and extracted known patterns before ingest | `test_extracted_document_credential_is_rejected`; fixed; parser may still handle approved sensitive files, cannot guarantee arbitrary secret detection. |
| 005 High Knowledge | `knowledge_repository.py:sync_repository`; no final recheck after indexing started | Stale snapshot committed during edit; compare Git inventory and observed metadata including missing/empty paths before/after DB writes, rollback on change | `test_git_edit_during_database_transaction_rolls_back`; fixed demonstrated race; no atomic filesystem freeze, external edits after observation require resync. |
| 006 High Knowledge | `knowledge_cli.py:Tools.call`, `knowledge_embed.py:rerank`; response accepted arbitrary hash | Results mislabeled as reviewed reranker; one canonical digest from reviewed artifacts/version/adapter, enforce match | `test_reranker_response_must_bind_to_reviewed_artifacts`; fixed. Actual ONNX reranker still external. |
| 007 High Deployment | `knowledge_assets.py:prepare`; direct copy to final path fails after partial write | Broken cache blocks resume; stage externally, fsync/hash, atomic no-overwrite hardlink, cleanup staged file | `test_retrieval_asset_interrupted_copy_not_published`; fixed on Linux. NTFS hardlink and Windows interruption unverified; non-hardlink FS fails safely; abrupt kill may leave an unreferenced staging file. |
| 008 High Research | `knowledge_cli.py:Tools.call`; outbound input had no known-pattern guard | Recognizable credentials could leave workstation; reject before quota/network for search and decoded initial URL | `test_outbound_secret_patterns_rejected_before_provider`; fixed. Not complete secret or private-code prevention; explicit review required. |
| 009 High Knowledge | `knowledge_documents.py:office_check`; case-sensitive `.rels` detection | External relationship case variant not examined; lowercase extension matching | `test_office_relationship_case_variant_not_accepted`; fixed; parser test suite retained. |
| 010 Medium Action | `agent_store.py`, `agent_cli.py`; denied pending tool has no explicit transition | Agent stuck or operator tempted to fabricate a result; `tool-deny` revision-CAS returns actual denied result without intent/dispatch | `test_denied_tool_does_not_claim_execution`; fixed; no effect on started/unknown operations. |
| 011 High Deployment | `scripts/Setup-Knowledge.ps1`; `$Python` parameter overwritten by case-insensitive `$python` variable | Fresh environment may invoke nonexistent venv interpreter; retain bootstrap interpreter before assignment | Source-confirmed; patched, Windows execution blocked, remains a qualification gate. |
| 012 High Memory | `agent_store.py:AgentStore._load/_archives`; missing archive silently skipped | Incomplete history and earlier tool IDs lost; compare compaction event/row inventories and latest summary pointer at checkpoint read | `test_missing_archive_blocks_further_agent_execution`; fixed for missing rows; payload digests on archive traversal; not tamperproof against malicious edits to all tables. |
| 013 High Deployment | `install.py:launch_worker/launch_dual`; reads editable manifest without matching receipt | Stale binary metadata reaches startup; reconstruct exact candidate manifest from successful receipt and compare before hardware probe | `test_start_rejects_manifest_drift_before_hardware_probe`; fixed; old incomplete receipt rejected, rerun setup. No signature against deliberate same-user rewrite. |

### Implementation details and compatibility

Code change set: `agent_cli.py`, `agent_store.py`, `install.py`, `knowledge_assets.py`, `knowledge_cli.py`, `knowledge_documents.py`, `knowledge_embed.py`, `knowledge_eval.py`, `knowledge_repository.py`, `knowledge_store.py`, `lab_runtime.py`, `ledger.py`, `m5_release.py`, `Setup-Knowledge.ps1`, targeted tests. Added `AGENTS.md`, current operating guide and consolidated audit. Version 0.13.1. All prior historical files retained. Added precision@K to existing labelled evaluation, no new retrieval framework. Shared secret checks and canonical reranker identity replace duplicated/incorrect validation. No new DB table or destructive migration; active partial index is additive. Archive inventory validation may add bounded event-history lookup; no whole archive payload load for ordinary checkpoint reads. Rechecks on sync deliberately cost additional Git/stat observations; do not claim speedup. No CUDA flags or runtime kernels changed. No safety gates relaxed. No large refactor without demonstrated benefit.

## D. Mandatory failure scenario verification

All named tests below were run in the final isolated suite. **Software** means real local code/DB/OS or HTTP test with fault injection; **fixture** means adapter/runtime/model responses controlled, not a physical CUDA driver. Evidence does not certify failure behavior at unavailable physical boundary.

| # / scenario | Expected behavior | Actual evidence and remaining limit |
|---|---|---|
| 1 Runtime crash during generation | Stop stream, latch fault, retain uncertainty, no replay | `test_failed_stream_never_success`, `test_watchdog_containment_begins_before_cancellation_resistant_io_stops`; controlled runtime interruption, real CUDA crash untested. |
| 2 GPU OOM during model load | Refuse unsafe load, contain/verify failure | `test_cold_headroom_rechecked_after_eviction`, `test_no_generation_on_bad_telemetry`; policy/fixture only, physical OOM open. |
| 3 RAM rises during inference | Watchdog aborts, no terminal success | `test_reserve_breach_after_last_upstream_event_withholds_tool_and_done`, `test_independent_watchdog`; injected telemetry. |
| 4 Knowledge worker starts during inference | Competing heavy operation rejected | `test_resource_gate_survives_cross_process_and_abrupt_exit`, `test_gateway_busy_resource_is_safe_pre_dispatch`; real POSIX lock plus gateway fixture; native Windows shared gate open. |
| 5 DB locked | Bounded failure, fail closed | `test_sqlite_lock_contention_fails_closed_without_five_second_stall`; real SQLite contention. |
| 6 DB corrupt | No health success or new lease | `test_ledger_damage_blocks_reasoning_and_trips_containment`, `test_corrupt_lease_cannot_grant_second_request`; actual DB mutation; arbitrary disk corruption not exhausted. |
| 7 Storage unavailable | Preserve uncertainty; containment independent of journal | `test_storage_read_failure_trips_once_and_blocks_health`, `test_commit_failure_after_inference_retains_safety_even_if_quarantine_write_fails`; injected storage faults. |
| 8 Disk full | No partial publication; rollback transaction or fail closed | `test_retrieval_asset_interrupted_copy_not_published`, `test_agent_storage_atomic_on_quota`, `test_git_sync_quota_rolls_back_entire_batch`; injected write/quotas, not actual full disk. |
| 9 Stream truncated | No terminal success | `test_failed_stream_never_success`, `test_truncation_cannot_unlock_dependency`; scripted response. |
| 10 Client disconnect | Cancel/contain; no successor until cleanup proven | `test_disconnect_during_architect_switch_prevents_followup`; actual TCP, runtime double. |
| 11 Slow client | Bound response delivery and admission | `test_completed_responses_still_consume_admission_slots`, `test_downstream_write_deadline_releases_only_http_capacity`. |
| 12 Agent process crash after intent | Durable IN_FLIGHT, no duplicate claim | `test_abrupt_process_exit_keeps_intent`; actual subprocess exit. |
| 13 Tool completes but persist fails | Retain unknown intent, no automatic retry | `test_result_commit_failure_never_reexecutes`; injected commit error. |
| 14 Unverified eviction | Quarantine; no next load | `test_failed_eviction_quarantines_no_next_load`; fixture, physical process cleanup open. |
| 15 Simultaneous backend start | Lock excludes competing launch | `test_setup_lock_rejects_parallel_launch`, resource gate process test; Windows Job Object smoke skipped. |
| 16 Corrupt/incomplete weights | Hash/shard/identity rejection | `test_worker_and_architect_manifest_exact_pins`, `test_stage_runtime_reuse_and_tamper`, model and artifact tests; not downloaded full models. |
| 17 Setup interrupted | Receipt and marker block old startup | `test_interrupted_install_receipt_not_success`, `test_interrupted_bootstrap_blocks_previous_install_receipt`; native PowerShell interruption unverified. |
| 18 Stale configuration | Reject drift, no activation | `test_start_rejects_manifest_drift_before_hardware_probe`, `test_stale_epoch`. |
| 19 Provider unavailable | Explicit bounded failure, no fabricated result | Reviewed `knowledge_web.search` non-200/media checks, worker deadline; loopback success and malformed-response tests exercised; no new external outage simulation or live provider failover. |
| 20 Prompt injection on page | Untrusted evidence, no authority escalation | Reviewed tool allowlist and provenance labels; `test_managed_agent_tool_checkpoint`; actual model resistance not established. No prompt injection immunity claim. |
| 21 Redirect to private network | Revalidate before connecting | `test_redirect_validates_before_second_connect`, `test_dns_rejects_mixed_public_private`, unsafe URL cases. Controlled DNS/redirect; OS sandbox absent. |
| 22 Parser exhaustion | Bound extraction, reject archive expansion | `test_office_external_and_expansion_rejected`, generated four-format `test_real_document_extraction_and_citation`; Linux parser process ceiling, arbitrary malicious PDF and Windows memory enforcement not fully exercised. |
| 23 Repo edits during sync | Rollback incomplete update | `test_git_edit_during_database_transaction_rolls_back`; actual Git/SQLite. Cannot freeze external FS. |
| 24 Deleted source | Deactivate active retrieval, keep history | `test_atomic_git_sync_edit_delete_and_failure`, source version tests; after explicit sync, not watcher. |
| 25 Embedding changes dimension | Reject inconsistent vectors/profile | `test_embedding_atomic_and_wrong_profile`, native hybrid fixture. Real ONNX unknown. |
| 26 Old citation refers to changed content | Return preserved exact version or reject corruption | `test_source_versions_exact_citations_and_removal`, `test_search_refuses_corrupted_raw_evidence`. |
| 27 Compression drops constraint | Flag missing labelled constraint, require review | `test_compression_review_detects_lost_constraint`, archive provenance checks; literal checks only, semantic quality open. |
| 28 Agents compete | Exclusive lease and bounded queue | `test_concurrent_dual_no_overlap`, `test_concurrent_intent_and_crash_recovery`, `test_concurrent_fifo`; software/HTTP fixture. |
| 29 Architect starvation | At most two bypasses; no bypass after age threshold | Agent-memory affinity test, `test_queue_expiry_while_owner_busy`; fairness not real switch latency. |
| 30 Restart during workflow | Persist unknown, invalidate soak continuity, do not replay | `test_restart_never_replays`, `test_soak_service_restart_stops`, abrupt subprocess exit and tool journal tests. Full live restart on target remains open. |

## E. Verification and measured evidence

Commands actually executed from extracted repository root (Python test modules isolated unless specified):

```text
# Separate Git baseline checkout with only the new witnesses copied in
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python -m pytest -q tests/test_master_audit.py
# 12 failures on pristine v0.13, exit 1 (expected defect evidence)

# Final focused suite including native SQLite vector extension
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 ALIE_TEST_VEC_EXTENSION=/tmp/alie-vec-rebuilt/vec0.so python -m pytest -q tests/test_master_audit.py tests/test_agent_memory.py tests/test_knowledge.py tests/test_install.py tests/test_final_integration.py tests/test_six_pillars.py
# 105 passed, exit 0

PYTHONDONTWRITEBYTECODE=1 ALIE_TEST_VEC_EXTENSION=/tmp/alie-vec-rebuilt/vec0.so python -m alie.test_runner
# All 18 test modules completed; 389 passed; exit 0; one Windows-specific skip

git diff --check
# No whitespace errors
```

Native CPU probe (`v0131-native-cpu.json`): reused previously compiled pinned llama-server and two upstream-generated tiny random-weight fixtures. Actual HTTP calls to health, native input_tokens, completions and slots; counted prompt tokens equal reported usage; runtime idle after each request. Llama fixture: 85 input tokens, cache 0/75/84 for cold/changed/repeated; Qwen4exp fixture: 85, cache 0/0/81. Timing only for these tiny fixtures (recorded raw seconds), not representative. Native sqlite-vec `test_real_native_hybrid_search` passed with actual compiled extension and deterministic vectors. Actual PDF/DOCX/XLSX/PPTX generated document extraction and Git sync exercised by final integration tests. The previous lexical smoke report remains historical, narrow exact-term data, not a new semantic benchmark. No full-model reasoning, precision/recall on real semantic corpus, RAM/VRAM, WDDM, GPU performance or comparative runtime speed results invented. The regression count is evidence of scope only, not quality score.

## F. Threat model / performance / unresolved issues

Trust domain: one private local Windows account, reviewed source/dependencies and operator tools. Not protection against arbitrary malicious same-user/native code, malicious installer dependency, driver/kernel fault or multi-tenant users. Local hash manifests cannot authenticate an attacker-controlled manifest and archive. Private keys and raw logs remain private. Dependency lock constraints not fully transitively hash locked; OS-level sandbox, DLP and external data disclosure controls incomplete. Known credential patterns reduce specific leaks, not arbitrary sensitive code or secrets. Local source checks cannot fully eliminate races from malicious filesystem mutation. Public HTTPS validates pinned destination and TLS, but not webpage truth or model obedience. WDDM/shared GPU process-specific headroom is not measured; global NVML not equivalent. Heavy resource lock coordinates cooperating native Windows processes only; WSL, other accounts, external apps and all lightweight SQLite reads not covered. Idle model residency consumes memory even when lock released. Knowledge child output and input, quotas and deadlines bounded; parent process, Windows containment and external dependencies need qualification. No unattended startup with guessed memory budgets. Browser and OS-level egress sandbox remain unavailable; disabled, not replaced by broad access. Database/archive/log retention and growth are bounded in several stores, but full long-run disk-growth/compaction profiling and disk-full/power-loss behavior remain unverified. No measured native throughput improvement claimed from this patch. `v0131-query-plan-metrics.json` records an actual SQLite EXPLAIN QUERY PLAN against 10,000 terminal rows: the new invariant lookup uses `active_lease`, not a full history scan. The same evidence file records a two-document lexical metric sanity check (precision@2 0.5, recall@2 1.0). This is not a representative retrieval benchmark or before/after throughput comparison.

Important outstanding issues are explicitly release-blocking: physical resource/containment and WDDM (critical), full-model fit and reasoning (critical), actual MCP/ZCode and external retrieval (critical for six pillars), Windows setup/recovery (critical), real semantic quality, full-model compaction and sustained task evidence. No verified production security or complete audit certification. No line-level exhaustive third-party source audit or dependency vulnerability database scan was performed. No real live rollback/uninstall test. No complete OS browser sandbox implemented.

## G. Final acceptance matrix

Each capability has exactly one status from the requested vocabulary. “Implemented and verified” is limited to the stated evidence scope; a physical prerequisite is never implied by a local test.

| Capability (scope) | Status | Evidence / limitation |
|---|---|---|
| Reasoning: pinned native CPU fixture path | Implemented and verified | Actual CPU execution, parity, idle, cache experiment |
| Worker full-model Windows CUDA inference | Implemented but physically unverified | Windows CUDA build, actual weights and driver required |
| Architect full-model runtime candidate | Experimental | 35B resource fit and engineering superiority unmeasured |
| Live pinned llama-swap | Blocked by external prerequisites | Go 1.27.3 and native target integration |
| Wire validation, ledger ownership, failure quarantine | Implemented and verified | Software and local HTTP fault tests; physical runtime separately |
| Managed agent memory, JSON checkpoints, denial, recovery | Implemented and verified | SQLite/CAS and actual interrupted-process tests |
| Full-model context compression quality | Blocked by external prerequisites | Actual model and labelled representative tasks required |
| ZCode-native action and multi-agent integration | Blocked by external prerequisites | Installed ZCode, permission/session exercise |
| MCP v2 stdio adapter | Blocked by external prerequisites | Reviewed SDK wheel, protocol run and client connection |
| Multi-model admission/affinity, dependencies | Implemented and verified | Software/HTTP runtime fixtures; no claim of physical switching |
| Physical eviction, cancellation and Windows Job Objects | Implemented but physically unverified | Windows-only test skipped; actual GPU process proof required |
| Parallel GPU inference | Experimental | Disabled in normal gateway; no physical multi-slot qualification |
| Research public HTTPS/SearXNG adapter | Implemented but physically unverified | Network controls tested with fixtures; real configured providers and HTML extractor unverified |
| OS-level Internet sandbox and browser | Not implemented | No unrestricted browser enabled |
| Lexical RAG, source versions, citations, Git sync | Implemented and verified | Real SQLite/Git and controlled source tests |
| Native sqlite-vec distance/rank fusion (Linux fixture) | Implemented and verified | Actual native extension, deterministic embeddings |
| Windows native vector extension and CPU semantic models | Blocked by external prerequisites | Reviewed Windows extension, pinned FastEmbed and model artifacts |
| Semantic/reranker quality and representative benchmarks | Blocked by external prerequisites | Real ONNX artifacts and labelled tasks; no invented scores |
| PDF/Office text extraction (Linux) | Implemented and verified | Four generated formats, parser checks |
| Native Windows parser containment and shared resource admission | Implemented but physically unverified | POSIX lock tested separately; Windows enforcement pending |
| Process-specific WDDM/shared GPU budget monitoring | Not implemented | Mandatory before production qualification |
| Multilingual AST/dependency graph, OCR/full document layout | Not implemented | Python AST/text only |
| Installer fresh Windows, resume, driver/toolchain, live startup | Implemented but physically unverified | Static review and software tests; no actual PS/CUDA execution |
| Verified offline source staging and rollback selection | Implemented and verified | Hash/inventory checks; not live rollback |
| Sustained autonomous repository engineering / 8h soak | Blocked by external prerequisites | Runner implemented; actual target and task evidence required |
| Production release approval | Blocked by external prerequisites | All above physical and security gates must be closed |

## H. Release decision

Controlled lab qualification is the appropriate next step, not further speculative features and not production operation. Keep the existing architecture and local safeguards. Follow the new operating guide, use worker-only first if time or disk limited, collect evidence with the consolidated desktop acceptance runner, and do not enable the architect until individual fit and quality are established. No need to upload new source bundles for baseline. No guarantee of first-run Windows success. Remaining blockers are explicit; do not equate a staged ZIP, passing regressions, or native CPU fixture with fully operational six-pillar platform.
