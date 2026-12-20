# ALIE Python module inventory — v0.13.1

Generated from actual source AST, not a proof of execution or exhaustive line-level review. Entry names include internal helpers; only documented CLI/HTTP/MCP entry points are supported.

## `alie/__init__.py`
ALIE upstream-first qualification and simulated control-plane tooling.

- Local imports: none.
- Top-level definitions: none.

## `alie/acquire.py`
Fetch candidate pins without running upstream build scripts or model code.

- Local imports: common.
- Top-level definitions: git, inspect.

## `alie/agent_cli.py`
Explicit local JSON command interface. All context mutations use a revision CAS.

- Local imports: agent_client, agent_store, common, compression_review, profiles.
- Top-level definitions: read_record, dispatch, main.

## `alie/agent_client.py`
Operator-owned managed client: JSON checkpoints before/after an HTTP call.

- Local imports: agent_store, common, lab_runtime, profiles, protocol.
- Top-level definitions: ContextRejected, ResourceRejected, post, run, propose, advance.

## `alie/agent_store.py`
Opt-in, local, durable agent memory. No tool execution or implicit replay.

- Local imports: common, db_scope, profiles, protocol, requests.
- Top-level definitions: ident, nonempty, summary_check, AgentStore.

## `alie/architect.py`
M3 candidate identities and offline, one-variable-at-a-time tuning plans.

- Local imports: artifacts, common, profiles.
- Top-level definitions: candidate, verify_candidate, identity_matches, validate_settings, tuning_plan.

## `alie/artifacts.py`
No module docstring; see component map in master audit.

- Local imports: common.
- Top-level definitions: verify_artifacts.

## `alie/calibration.py`
Deterministic staged calibration planning; never launches models or allocates VRAM.

- Local imports: common, profiles.
- Top-level definitions: plan.

## `alie/cli.py`
No module docstring; see component map in master audit.

- Local imports: acquire, architect, calibration, common, configure, context_probe, hardware, lab_bench, lab_deploy, lab_monitor, ledger, m3_bundle, m3_evidence, m4_deploy, m4_probe, m4_workflow, m5_acceptance, m5_checks, m5_release, model_fetch, native_build, parallel_probe, parity, probe, profiles, registry, source_bundle.
- Top-level definitions: main.

## `alie/common.py`
No module docstring; see component map in master audit.

- Local imports: none.
- Top-level definitions: ContractError, strict_json, canonical, digest, sha256_file, atomic_write, read_json, reject_link, portable_parts, safe_relative, require_sha.

## `alie/compression_review.py`
Operator-labelled literal preservation checks; never authorize lossy compaction.

- Local imports: agent_store, common, profiles.
- Top-level definitions: review.

## `alie/configure.py`
Render a restricted, LAB-only single-worker stock llama-swap configuration.

- Local imports: artifacts, common.
- Top-level definitions: verify_worker_identity, safe_arg, render.

## `alie/context_probe.py`
Measure a caller-provided populated-context fixture against the actual gateway.

- Local imports: common, m5_checks, probe, profiles.
- Top-level definitions: run_context, run.

## `alie/controller.py`
Integration contract exerciser. Not a public API or a real inference adapter.

- Local imports: common, governor, ledger, profiles, requests.
- Top-level definitions: SimulatedAdapter, Simulation.

## `alie/db_scope.py`
Separate SQLite ownership domains. Local operator-owned state, not a sandbox.

- Local imports: common.
- Top-level definitions: StorageDomainError, check_path, check_domain.

## `alie/desktop_acceptance.py`
One-command, sequential LAB evidence collector. Never starts models or grants production authority.

- Local imports: common, context_probe, knowledge_cli, lab_bench, m4_probe, m5_checks, probe.
- Top-level definitions: collect, main.

## `alie/governor.py`
Pure resource policy, including warm and busy checks. No tensor management.

- Local imports: common, profiles.
- Top-level definitions: ContextOverflow, evaluate, context_check.

## `alie/hardware.py`
No module docstring; see component map in master audit.

- Local imports: common.
- Top-level definitions: windows_commit, snapshot, preflight.

## `alie/install.py`
One-command installation orchestration. Never starts inference or approves a profile.

- Local imports: architect, artifacts, common, configure, hardware, lab_deploy, lab_monitor, m4_deploy, model_fetch, native_build, profiles, source_bundle.
- Top-level definitions: report_write, setup_lock, unpack_core, restore_core, checked_build_receipt, build_or_resume, stage_binaries, make_manifest, target_gpu, native_precheck, install, installed_manifest, launch_worker, launch_dual, main.

## `alie/knowledge_assets.py`
Download only explicitly reviewed revision-pinned retrieval model assets; never execute model code.

- Local imports: common.
- Top-level definitions: prepare, main.

## `alie/knowledge_cli.py`
Operator JSON interface, optional read-only MCP tools and approved managed-agent bridge.

- Local imports: agent_store, common, knowledge_documents, knowledge_embed, knowledge_eval, knowledge_repository, knowledge_store, knowledge_web, profiles.
- Top-level definitions: read_json_bounded, worker, Tools, managed_tool, parser, configured, main.

## `alie/knowledge_documents.py`
Read-only text extraction in the bounded knowledge subprocess. No OCR or macros.

- Local imports: common, knowledge_repository, knowledge_store.
- Top-level definitions: office_check, parse_document, ingest_document, limit_parser_process.

## `alie/knowledge_embed.py`
Opt-in FastEmbed CPU adapter, local reviewed assets only, no model auto-download.

- Local imports: common, knowledge_store, profiles.
- Top-level definitions: verified_assets, embedding_identity, embed, reranker_identity, rerank.

## `alie/knowledge_eval.py`
Evaluate actual retrieval on operator-labelled cases, without fabricating relevance labels.

- Local imports: common, knowledge_store, profiles.
- Top-level definitions: evaluate.

## `alie/knowledge_mcp.py`
Opt-in stdio MCP adapter for the supplied SDK v2 API. No arbitrary paths or tool execution.

- Local imports: common, knowledge_cli.
- Top-level definitions: main.

## `alie/knowledge_mcp_probe.py`
Real MCP SDK stdio negotiation against an isolated fixture workspace, no outbound access.

- Local imports: common, knowledge_store.
- Top-level definitions: probe, main.

## `alie/knowledge_native.py`
Offline Linux build of reviewed sqlite-vec C snapshot. Windows extension needs separate qualification.

- Local imports: common, profiles.
- Top-level definitions: build, main.

## `alie/knowledge_repository.py`
Operator-approved Git tracked working-tree synchronization. No hooks or Git network operations.

- Local imports: common, knowledge_store, resource_gate.
- Top-level definitions: reject_credentials, excluded, approved_path, git, inventory, sync_repository.

## `alie/knowledge_store.py`
Workspace-scoped, versioned evidence. FTS5 and optional native sqlite-vec.

- Local imports: common, db_scope, knowledge_repository.
- Top-level definitions: text, scope, limit_int, chunks, vector, KnowledgeStore.

## `alie/knowledge_web.py`
Public HTTPS only, DNS-pinned connections; trusted SearXNG is a separate local route.

- Local imports: common, knowledge_store.
- Top-level definitions: public_url, public_addresses, PinnedHTTPS, read_response, fetch, search.

## `alie/knowledge_worker.py`
Bounded subprocess entry point; only caller-created JSON requests are accepted.

- Local imports: common, knowledge_documents, knowledge_embed, knowledge_web, profiles, resource_gate.
- Top-level definitions: supervised, watch_parent, main, dispatch.

## `alie/lab_bench.py`
Actual gateway request measurements; no fabricated coding or physical approval.

- Local imports: common, probe, profiles.
- Top-level definitions: benchmark, summarize.

## `alie/lab_deploy.py`
Verified, explicitly supervised Windows lab deployment. No production activation.

- Local imports: architect, artifacts, common, configure, governor, lab_monitor, lab_runtime, lab_service, ledger, profiles, resource_gate, winjob.
- Top-level definitions: render_trial, run_windows, execution_hash, trial_profile.

## `alie/lab_monitor.py`
Independent lab watchdog and actual global-memory telemetry. No WDDM emulation.

- Local imports: common, governor, hardware, profiles.
- Top-level definitions: GlobalSampler, fingerprint, Watchdog.

## `alie/lab_runtime.py`
Private, bounded HTTP seam for the pinned llama-swap/llama.cpp lab.

- Local imports: common, profiles, protocol.
- Top-level definitions: require_identity_encoding, SwapRuntime, verify_usage, verify_choice.

## `alie/lab_service.py`
Restricted, single-profile lab API. Only generation crosses the client boundary.

- Local imports: common, db_scope, governor, requests, resource_gate.
- Top-level definitions: ClientAdmission, RequestRejected, LabService, create_app.

## `alie/ledger.py`
SQLite contract ledger. Prototype control-plane only; no runtime lifecycle mutation.

- Local imports: common, db_scope, profiles.
- Top-level definitions: Ledger.

## `alie/m3_bundle.py`
Bind M3 advisory evidence to exact local files and registered identities.

- Local imports: architect, artifacts, common, m3_evidence, profiles, registry.
- Top-level definitions: verify_bundle, verify_registered_architect.

## `alie/m3_evidence.py`
Offline M3 paired qualification. No self-reported document can enable live inference.

- Local imports: architect, common, governor, profiles.
- Top-level definitions: suite, trace, run_result, compare, rank_trials.

## `alie/m4_deploy.py`
Opt-in dual-model Windows lab. Reuses the v0.5 audited renderer and job.

- Local imports: common, lab_deploy, lab_monitor, lab_runtime, lab_service, ledger, m4_service, profiles, resource_gate, winjob.
- Top-level definitions: render_dual, run_dual.

## `alie/m4_probe.py`
Bounded sequential switch probe. No real tools or commands executed.

- Local imports: common, probe.
- Top-level definitions: probe, run.

## `alie/m4_service.py`
Two aliases, one lease and one upstream lifecycle owner. LAB ONLY.

- Local imports: common, lab_service, profiles.
- Top-level definitions: plan_id, DualLabService.

## `alie/m4_workflow.py`
Client-side workflow contracts, not an agent runner or command executor.

- Local imports: common, profiles.
- Top-level definitions: workflow, text, validate_handoff, next_action, render_agents.

## `alie/m5_acceptance.py`
Release evidence integrity and eligibility report. Never grants production permission.

- Local imports: common, m5_checks, profiles.
- Top-level definitions: assess_release.

## `alie/m5_checks.py`
Read-only security probe and sequential lab soak. No tool execution, replay or promotion.

- Local imports: common, probe, profiles.
- Top-level definitions: security_evidence_valid, soak_payload, security_probe, health_identity, soak, run_security, run_soak.

## `alie/m5_release.py`
Verified, offline release staging and rollback. No runtime activation or execution.

- Local imports: common, profiles.
- Top-level definitions: permitted, inventory, verify, ReleaseStore.

## `alie/model_fetch.py`
Revision-pinned, opt-in artifact acquisition. Never load repository code.

- Local imports: architect, artifacts, common, configure.
- Top-level definitions: model_record, fetch_model.

## `alie/native_build.py`
Build supplied, hash-verified upstream snapshots without a Git checkout.

- Local imports: common, profiles, source_bundle.
- Top-level definitions: cmake_commands, go_version, go_required, stage_cuda_libraries, cuda_compiler, build_native.

## `alie/parallel_probe.py`
Isolated native two-slot experiment. Never alters ALIE's single-lease service.

- Local imports: common, lab_runtime, profiles, protocol.
- Top-level definitions: probe.

## `alie/parity.py`
M1 native token-count parity probe: standalone, already-loaded isolated runtime only.

- Local imports: common, probe.
- Top-level definitions: get_json, idle_slot, parity.

## `alie/probe.py`
Sequential lab probes. No runtime startup, no retry, no tool execution.

- Local imports: common, protocol.
- Top-level definitions: bounded_json, chat, run, local_client.

## `alie/profiles.py`
Immutable profile/evidence validation. Local operator inputs, not remote API data.

- Local imports: common.
- Top-level definitions: integer, number, exact, budget, Profile, assess, rank.

## `alie/protocol.py`
Strict lab protocol validator; never executes model-generated tools.

- Local imports: common.
- Top-level definitions: SSE, Completion, validate_json_completion.

## `alie/registry.py`
Content-addressed local records. No runtime launch, network install or activation.

- Local imports: artifacts, common, profiles.
- Top-level definitions: manifest, Registry.

## `alie/requests.py`
Closed text-only MVP request contract; no execution of model-generated tools.

- Local imports: common, profiles.
- Top-level definitions: require_text, name, walk_schema, tools_check, normalize, normalize_body.

## `alie/resource_gate.py`
Cooperating native-host workloads share one OS-owned lock. Not a security sandbox.

- Local imports: common, hardware.
- Top-level definitions: ResourceBusy, default_gate, ResourceGate, memory_check.

## `alie/source_bundle.py`
Offline import of reviewed source snapshots. Never executes upstream code.

- Local imports: common.
- Top-level definitions: portable_name, tree_inventory, source_gaps, verify_snapshot, import_bundle, restore_bundle.

## `alie/test_runner.py`
Run installation regressions in bounded subprocesses, with failure diagnostics.

- Local imports: none.
- Top-level definitions: groups, run.

## `alie/winjob.py`
Windows-only containment for the *llama-swap service*, not individual models.

- Local imports: common.
- Top-level definitions: WindowsJob.
