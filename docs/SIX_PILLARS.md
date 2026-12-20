> **v0.13 update:** See [current deployment guide](DEPLOYMENT_V013.md). Historical capability and pending-work statements below refer to earlier releases and are superseded where explicitly described.

# ALIE v0.12.1 — Six pillars: ownership, operation and acceptance

**Release status: controlled lab / integration candidate.** No production approval is conferred by this release, source review, synthetic model output, or test count. This document supersedes previous readiness claims where they differ.

## Ownership and integration

| Pillar | Owner and actual implementation | Verified scope | Unresolved acceptance |
|---|---|---|---|
| Reasoning | llama.cpp computation; llama-swap lifecycle; ALIE gateway and resource governor; 9B/35B candidate profiles | Existing compiled native Linux CPU tiny random-weight fixtures; fresh input-count parity, cache and idle probes; scripted HTTP model routing and error paths | Real Windows CUDA models, actual llama-swap execution, 35B fit and reasoning quality, native WDDM, full engineering benchmarks |
| Memory | ALIE optional AgentStore, per-agent JSON SQLite checkpoints, raw archives and reviewed compaction; independent ZCode client memory | Persistence, crash/revision recovery, tool identity across compaction, archive integrity, context budget and dependency handoff | Full-model compression fidelity, long-context ZCode compatibility, automatic review-free summarization intentionally not authorized |
| Action | ZCode owns its permissions and execution. ALIE managed tools require explicit operator approval and durable tool intent | Managed read-only research/knowledge bridge; denial before dispatch; failed result commit cannot replay | Actual installed ZCode/MCP negotiation, ZCode file/terminal/action policies and integration tests; no automatic action authority granted to ALIE |
| Coordination | ALIE single generation lease, bounded affinity and fairness, task DAG, verified completion | Two aliases over actual loopback HTTP to scripted upstream doubles; dependency isolation, model-switch proof contract, ledger damage and timeout handling | Actual model eviction/switching cost, physical soak and real multi-agent task quality; GPU parallel inference disabled |
| Research | Opt-in SearXNG-compatible loopback API, bounded worker, DNS-pinned HTTPS and extraction adapter | Loopback search request, public URL/DNS/redirect fault tests, persistent quota, raw archive path via fetch fixture | Live SearXNG, public TLS/HTML extraction, browser sandbox, host-global resource admission and egress/DLP controls |
| Knowledge | SQLite FTS5; reviewed sqlite-vec native extension; optional FastEmbed; versioned chunks and source citations | Actual local retrieval and compiled vector extension with deterministic fixture vectors; raw/citation integrity; cross-workspace checks | Real embeddings, reranking and retrieval-quality benchmark, Windows extension, incremental Git indexing, multilingual AST, isolated binary document parsing |

## Complete managed workflow tested

An isolated worker alias sends `web_search` through the managed client; explicit approval precedes tool intent and execution. A real loopback HTTP provider returns an unverified search snippet. A second explicitly approved fetch uses a fixture (no public Internet request). The raw bytes are archived, and a third approved knowledge search retrieves the stored citation. A subsequent worker response is committed, an operator-approved completion unlocks the architect dependency, and the scheduler switches to the architect alias. The architect receives only the approved handoff summary and references, not the worker's full history. Every inference is routed through the actual gateway and upstream HTTP double; the reasoning responses are scripted. Assertions cover no action before approval, one search request, two persisted outbound quota entries, exact citation resolution, model switch, no residual lease, and three durable tool-intent events. A separate test exercises purely offline knowledge retrieval and verifies inference-operation correlation end to end.

This is a cross-pillar contract test, not proof of a fully autonomous ZCode session or actual LLM reasoning. The native CPU probe is separate from these scripted workflow tests.

## Safety invariants

- Each storage component owns its SQLite file. The schema guard rejects foreign tables, views or triggers and incomplete runtime domains; it is not cryptographic database authentication or protection against a privileged local attacker. Use private directories and separate databases.
- A corrupt or mismatched active ledger plan fails closed and starts containment. Missing control records cannot report healthy. The normal runtime owner remains llama-swap.
- A truncated response cannot mark an agent DONE. Dependency gates stay closed until an operator records a normal finished response and reviews the evidence. A `stop` reason is necessary, not sufficient evidence of factual correctness.
- Compaction preserves original archived messages and historical tool IDs. A duplicate ID in archived history is rejected; ambiguous side effects never replay automatically. A semantic repeat with a new tool ID still needs human authorization; IDs alone cannot identify equivalent side effects.
- Raw-source integrity is checked during lexical, semantic/hybrid and symbol retrieval as well as direct citation access. Hashes verify stored content, not truth or source authority. Retrieval is untrusted data.
- The managed knowledge bridge records intent before execution and records UNKNOWN on tool or result-persistence failure where storage remains writable. If storage is broken, the old durable in-flight intent still blocks automatic replay.
- Internet remains opt-in. Application filtering is not an OS sandbox or complete data-loss prevention. Do not expose private code, credentials, or personal browser profiles. ZCode action and permission enforcement are independent.
- Knowledge, inference and agent memory continue to have distinct resource domains. No new GPU model or database server is introduced. Joint physical RAM/commit/WDDM admission is still required.

## Deployment and acceptance order

1. Extract the new release into a fresh private directory. Back up existing state; reuse only verified artifacts and established separate state files. Do not overwrite older releases or mix database roles. Installation instructions remain in INSTALL.md and KNOWLEDGE.md.
2. Qualify Windows installer, pinned llama-swap and 9B native inference. Verify actual context budget, token counts, cancellation, process containment and resource telemetry. No 35B promotion based on a source manifest or tiny CPU fixture.
3. Qualify actual 35B fit and engineering benefit; preserve one resident model and one generation lease until proven otherwise.
4. Enable local lexical RAG first. Qualify Windows native vector support and reviewed CPU embeddings against labelled repository/document retrieval fixtures. Measure concurrent resource usage with inference.
5. Bring up a reviewed local SearXNG provider and qualify live fetch/extraction under egress restrictions. Avoid browser automation until an isolated process and permission model are verified.
6. Verify the installed MCP SDK and ZCode version end to end: permissions, structured tool results, context compaction and remote execution. Run actual engineering workflows and a physical eight-hour soak; retain failure evidence and rollback paths.

The one-command inference installer is still an installation candidate and does not start unqualified workloads. The knowledge setup is separate, optional and not yet Windows-qualified. No production flag or safety gate was weakened.
