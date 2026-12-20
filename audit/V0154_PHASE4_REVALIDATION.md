# ALIE v0.15.0.dev4 — Phase 4 revalidation

## Scope and release decision

Preserve the original `ALIE_v0.15.0-dev3_Phase3_Revalidation.zip`. Its 344 manifest-listed files match their byte counts and SHA-256 digests. This is a defect-focused development increment of the five-phase program. No new mandatory runtime dependency, schema migration, inference model, resident process, network listener or browser capability was added. No qualification gate was weakened. The local development environment is Linux with Python 3.13; the previous dev3-built native SQLite vector extension is used in the cross-phase suite (see `v0154-environment.txt`). It is not shipped or a qualified Windows binary. No live public provider, public TLS request, real ZCode client, actual MCP SDK v2, Trafilatura HTML extraction, Windows GPU or real worker/architect model was available for qualification.

## Confirmed issues and regression witnesses

The original dev3 code with the new test file produces 17 failures and five passes; dev4 passes all 22 cases. The parameterized fetch response test has five separate defect witnesses. See the raw before/after logs. These are bounded reproductions; they do not prove that all bugs or security vulnerabilities are eliminated.

| ID | Observed problem | Correction | Test |
|---|---|---|---|
| P4R-01 | Nested percent-encoded recognized credentials bypassed single-decoding URL check and reached worker | Bounded repeated decoding for policy checks before quota/dispatch, on redirects and cached URLs; do not change the wire encoding | test_nested_encoded_credential_rejected_before_dispatch |
| P4R-02 | URL joining could strip raw tab/control characters from redirect location before validation | Reject malformed raw Location before normalization | test_redirect_control_characters_before_normalization |
| P4R-03 | Conflicting Content-Type fields were accepted | Require one declared Content-Type for fetch/search responses | test_ambiguous_content_type_rejected |
| P4R-04 | Worker-provided private final locator could be persisted | Parent revalidates canonical public HTTPS redirect history and final locator | test_invalid_worker_fetch_response_not_persisted[changes0] |
| P4R-05 | Redirect history could start at unrelated request | Bind first history entry to original normalized request and last entry to final locator | changes1 |
| P4R-06 | Repeated redirect history could be persisted | Reject duplicate history entries and bound chain length | changes2 |
| P4R-07 | Worker plain-text body could disagree with raw bytes | Validate base64, size and UTF-8-sig decoding equality before persistence | changes3 |
| P4R-08 | Unreviewed parser identity could be archived | Allow only supported utf8-v1 / trafilatura identifiers | changes4 |
| P4R-09 | Malformed success envelope raised unstructured KeyError | Validate exact worker success envelope | test_invalid_worker_envelope |
| P4R-10 | Invalid provider result shape crashed bounded research | Return structured provider_failed outcome | test_provider_invalid_shape_reports_failure |
| P4R-11 | Different discovered URLs resolving to same final source duplicated research evidence | Deduplicate final URL/source identity, preserve fetch budget | test_redirect_aliases_do_not_duplicate_research_evidence |
| P4R-12 | Agent export created directories through linked ancestors before rejecting writes | Check every path component before mkdir | test_export_does_not_create_directory_through_alias |
| P4R-13 | Managed tool could initialize a missing agent database | Require existing regular database and validate path before load | test_managed_tool_does_not_initialize_missing_agent_database |
| P4R-14 | Direct search trusted worker metadata and unsafe/duplicate URLs without parent revalidation | Share discovery normalization, force unverified trust label, reject recognized credentials and unsafe URL shapes | test_direct_search_worker_metadata_cannot_bypass_policy |
| P4R-15 | Invalid acquisition response crashed research | Check acquisition shape, URL and cache age before assembly | test_malformed_fetch_result_is_structured_failure |
| P4R-16 | Disabled managed web action recorded intent and UNKNOWN despite no attempted execution | Pure shared web request validation before durable intent, repeat at dispatch boundary | test_disabled_managed_web_call_keeps_pending_checkpoint |
| P4R-17 | MCP startup created an empty database when given a missing path | Require existing workspace database for MCP startup | test_mcp_missing_database_fails_without_initialization |

The remaining five passing baseline cases are preserved behaviors: uncertainty after attempted dispatch, default and enabled MCP registration contracts (two fixture cases), competing managed approvals, actual loopback HTTP research and cache reuse. The new cases use synthetic credentials and local fixtures only. The credential regex remains a limited defense-in-depth check, not comprehensive DLP. URL syntax validation at the parent is not a substitute for the worker's DNS checks or verified OS isolation. Static path validation does not eliminate hostile local races. The parent cannot verify HTML extraction semantics solely from raw bytes.

## Research and action contracts

- `web_research` stays local-first. External query is exactly the approved query; private local matches are not appended. The existing 24,000-byte report bound, single search, max four discoveries, max two fetches, per-DB quota and bounded subprocess timeouts remain. Overall operation is not a strict wall-clock SLA. Redirect alias duplicates are suppressed in returned evidence, not necessarily network requests, because aliases may not be known until fetched. Cache freshness remains conservative; identical source re-ingestion may retain an older timestamp.
- Search output is sanitized both at the worker and at the parent. The trust label is always `unverified_search_snippet`; it is never authority to execute actions. Parent checks worker fetch history and raw payload before ingest. Unverified web content remains untrusted evidence.
- Managed web validation is side-effect-free before `tool_start`. Denied preconditions leave the checkpoint pending and unmodified. Once a call is durably claimed, uncertain outcomes still require manual reconciliation; no auto-retry. A competing approval cannot acquire the same checkpoint revision twice. MCP is not an independent permission authority; its registration is controlled by the operator/client. ZCode owns actual coding tools and approval.
- MCP server now requires an existing initialized knowledge DB. There is no arbitrary command execution, repository write or ingestion tool in MCP. Default six local tools and web opt-in registration contract are preserved. Registration fixture tests are not SDK protocol verification.

## Verification

- `v0154-witness-before.txt`: original dev3, 17 failed and five passed.
- `v0154-witness-after.txt`: final Phase 4 module, 22 passed.
- `v0154-regression.txt`: isolated regression suite on final implementation, 497 passed, one Windows-specific skip, 24 modules, exit 0. Every original test file is preserved byte-for-byte. Native sqlite-vec is exercised with numeric fixtures; no real embedding weights were used.
- `v0154-mcp-probe.txt`: real probe was attempted; SDK absent (`ModuleNotFoundError`), exit 1. This is an explicit open prerequisite, not a passed MCP test.
- Actual local HTTP/SearXNG-shaped provider fixtures use a real loopback HTTP server and real subprocess for search. Fetch payloads and inference responses in the integration tests are controlled fixtures, not live public websites or real model generation. Local research-cache witness checks exactly two search requests, one fetch attempt, no appended private local content, and three persisted quota attempts. Existing research-to-knowledge-to-architect test uses actual local gateway transport with controlled inference/fetch responses.

## Phase 4 acceptance matrix

| Requirement | Current evidence / remaining gate |
|---|---|
| Local-first research | Actual SQLite retrieval; offline behavior verified |
| Explicit outbound permission | Managed approval and preflight witnesses; default web disabled |
| Safe public HTTPS URL and redirect policy | Controlled URL, DNS, redirect and payload fault tests; live TLS and OS egress isolation unqualified |
| SearXNG adapter | Actual loopback HTTP request/response against provider-shaped fixture; actual SearXNG instance pending |
| Wire size/framing/media validation | Regression fixtures for oversized, compressed, ambiguous, truncated responses |
| Discovery integrity | Parent and worker validation, trust labels, normalization/dedup tests |
| Cache and quota | SQLite cache reuse, persistent limits and clock rollback exercised |
| Research stopping / error handling | Bounded operations and structured partial failures; no autonomous query loop or hard whole-operation deadline |
| Source provenance | Verified stored raw/extracted identity and retrieval citations; no independent truth/credibility guarantee |
| Query refinement / multi-provider / source comparison | Not implemented; explicit authorization design still needed |
| Secure browser fallback | Disabled pending OS isolation |
| MCP tool exposure | Registration fixture verified; real SDK negotiation, cancellation, reconnection and client interoperability unqualified |
| ZCode | Existing exported role/handoff contracts and actual gateway fixture tests; live client pending |
| Managed tools | Revision CAS, approval, duplicate dispatch prevention and uncertain-operation recovery verified |
| Coordination | Existing dependency, fairness, bounded repair, model residency and handoff tests; no actual multi-agent model workload |
| End-to-end engineering | Controlled cross-pillar integration exercised; actual coding task benchmark pending |

## Cross-phase acceptance

The isolated suite exercises Phase 1 core control, security and release faults; Phase 2 memory/agent state; Phase 3 knowledge/documents/native vector retrieval; Phase 4 research, workflow and gateway integration; and Phase 5 install, recovery and release. Passing software regressions do not close all phases. Remaining gates include Windows WDDM, automatic calibration and OS sandboxing (Phase 1); semantic memory and real-model context quality (Phase 2); multilingual AST and real semantic evaluation (Phase 3); live integrations, source comparison and actual autonomous tasks (Phase 4); and clean Windows install, model qualification, upgrade/recovery and soak testing (Phase 5). See prior acceptance reports for details.

## Upgrade and desktop checks

Back up agent, ledger and knowledge databases before switching versions. No schema change in dev4. Create the workspace database through existing operator ingestion before starting MCP, and review actual ZCode permission settings before enabling any outbound tools. Use `python -m alie.knowledge_mcp_probe` from the reviewed MCP v2 environment to test stdio. Run the existing isolated suite with `ALIE_TEST_VEC_EXTENSION` pointing to a verified native library; do not import a Linux binary on Windows. See `docs/RESEARCH.md`, `docs/KNOWLEDGE.md`, and the prior desktop guide. Do not promote any experimental capability or profile until the appropriate real qualification passes.
