# ALIE v0.14 — Five-phase engineering tranche, issue register and acceptance

## Decision

Controlled desktop qualification candidate, **not production-qualified**. This is a bounded implementation tranche across five phases, not completion of every item or a certification that all phase gates were met. No scoring increase is asserted. No target Windows hardware, full-model weights, live ZCode, MCP v2 runtime, real FastEmbed assets or live SearXNG service was available for execution. Browser and parallel GPU execution stay disabled. No new mandatory runtime dependency or persistent service. No remote repository or user installation was modified.

## Baseline and method

The actual v0.13.1 release archive was extracted to a separate working directory, with pristine local baseline commit ef82918 and detached baseline worktree. Targeted first-party source review covered persistence, artifact writes, installer, agent lifecycle and compaction, knowledge, research, CLI and MCP integration. Static AST inventory covers all 66 top-level first-party Python modules; this is not exhaustive line-level audit or dynamic dependency proof. Prior audit and source snapshots remain. Upstream research was targeted rather than exhaustive. Reproduce original failure, patch smallest safe boundary, run affected tests, rerun full isolated regression, native CPU probes and package verification.

## Phase 1 — confirmed issue register

| ID / severity | Location / root cause and trigger | Impact | Correction and verification | Status |
|---|---|---|---|---|
| V14-01 high | common.atomic_write: link in parent chain | write to unintended local destination | reject link ancestors and target before publication; baseline unsafe_write_allowed, corrected rejected | resolved for demonstrated static alias |
| V14-02 high | common.safe_relative: artifact root nested beneath alias | artifact path could escape intended operator root | check full ancestor chain; baseline unsafe_path_allowed, corrected rejected | resolved for demonstrated static alias |
| V14-03 high | install.setup_lock / install path: linked parent accepted | lock and setup state may use unintended path | reject aliases before work and lock acquisition; baseline unsafe_lock_allowed, corrected rejected | resolved for demonstrated static alias |
| V14-04 high | knowledge_store.ingest: direct method bypassed credential scanning | recognizable local secret stored in knowledge | enforce check at storage boundary for local code/docs (raw/extracted); baseline unsafe_ingest_allowed, corrected rejected | resolved for fixture pattern; not comprehensive secret detection |
| V14-05 high | KnowledgeStore initialization: CREATE IF NOT EXISTS hid missing table; script transaction implicit commit | partial schema could look initialized after data loss | reject incomplete domain and use transaction for initialization; baseline silently_recreated, corrected rejected | resolved for demonstrated missing table |
| V14-06 high | knowledge_web.fetch: redirect lacked decoded credential scan | recognizable token could reach second destination | check every decoded redirect before DNS; baseline second_destination_contacted, corrected rejected | resolved for demonstrated pattern |

Original and fixed observations: v014-original-witnesses.json and v014-fixed-witnesses.json. Reproduction script v014-witness-script.txt (Python source, run with the baseline/current repository on PYTHONPATH; synthetic credentials, temporary data). Root cause and scope intentionally limited: static path checks do not defeat a hostile process racing filesystem operations; private ACLs still needed. No exhaustive critical-defect clearance claimed.

### Persistence, maintainability and supply chain

`state_backup.snapshot_state` uses SQLite VACUUM INTO, domain/schema/SQLite integrity checks, agent checkpoint/archive or source/chunk identity checks, 1 GiB input cap, progress deadline, Windows cooperating resource gate, private staging and no-overwrite publication. Restore verifies expected hash and requires explicit offline review; creates a new database only. WAL and unknown-operation preservation exercised, corrupted source rejected. No inference ledger restore, live switch, global DB snapshot or general migration framework. Windows hardlink/ACL semantics not tested. New optional schema-1 checkpoint fields require forward-only usage of newly governed state; previous release can ignore them. Preserve pre-upgrade snapshot and use old data with old code only.

`audit/v014-module-inventory.json` gives source hashes, top-level definitions and AST imports; `v014-component-inventory.json` records selected installed dependency versions and license metadata. Compileall and git diff --check passed. This is not a complete SBOM, transitive hash-lock, reproducible vulnerability scan, static type analysis or CI. Ruff/pip-audit not installed; no vulnerability results invented. No first-party license chosen by assistant. No dead-code deletion without dynamic evidence. Existing dependency manifests and exact source hashes retained.

## Upstream decision register

| Source | Actual inspected contract or evidence | Decision |
|---|---|---|
| llama.cpp, llama-swap, HF Hub | existing pinned source manifests, previously compiled CPU runtime; reuse retained | native computation/lifecycle/download unchanged; no new kernel or competing lifecycle owner |
| Betelgeuse, tandem.cpp, LocalAI, GridCore, Plinth | previous source audit and runtime catalog retained | reference/challenger only; no new build or comparison claimed this turn |
| SQLite | native transactional snapshot API (https://sqlite.org/lang_vacuum.html and https://sqlite.org/backup.html) | reuse native VACUUM INTO rather than raw file copies |
| sqlite-vec | existing actual compiled native extension | keep native vector computation; test identity-scoped embedding reuse |
| FastEmbed | supplied fastembed/text/text_embedding.py: specific_model_path, local_files_only, providers, threads | keep reviewed CPU adapter, no new mandatory ONNX package; real model absent |
| ZCode | supplied session-store.ts and session-store-compact-bundle / memory-provider-body tests; SQLite compaction and project memory | retain client ownership; ALIE managed mode explicit, no hidden double compaction; no live client session |
| MCP SDK | supplied src/mcp/server/mcpserver/__init__.py exports MCPServer v2 | extend existing stdio adapter, probe expectations; real SDK not installed |
| SearXNG | supplied docs/dev/search_api.rst and https://docs.searxng.org/dev/search_api.html | compose existing bounded JSON provider, no new provider |
| Trafilatura | existing extraction adapter | retain; actual HTML library unqualified |
| QMD | supplied package.json: node-llama-cpp dependency, MIT | reference only, avoid second native model stack on 16GB RAM |
| py-tree-sitter | supplied pyproject, MIT, grammar packages not installed | defer multilingual support; reuse Python stdlib AST for narrow actual references |
| MarkItDown, Docling | supplied package metadata, MIT, heavier optional dependencies for Docling | retain existing pypdf and Office parsers; no heavy layout process |
| ripgrep | existing upstream inventory | no new binary dependency for this tranche |
| Playwright MCP | supplied README explicitly describes allowed origins not as security boundary, persistent profiles possible | no browser until OS isolation established |
| LangGraph | https://docs.langchain.com/oss/python/langgraph/durable-execution (side-effect replay and checkpoint patterns) | existing durable intent sufficient; no framework dependency |
| LlamaIndex | https://docs.llamaindex.ai/ (sentence/window retrieval patterns) | bounded adjacent chunk selection; no framework dependency |
| Letta, Mem0, Graphiti, OpenHands, Haystack | not newly audited source in this tranche | no integration or comparative quality claim |

License statements are supplied package metadata, not legal clearance. No exhaustive licensing assessment. Earlier upstream archive source labels are not independently authenticated Git objects.

## Phase 2 — managed memory

`memory_recall.py`, `AgentStore`, `agent_cli`: private reviewed memory categories, governed constraints outside lossy summaries, original-archive recall, explicit selection, source IDs, revision CAS, exact deduplication, explicit supersession; current context remains working memory. Maximum 16 constraints/4 KiB, reviewed records capped at 64, recall bounded, selected evidence at most 8 KiB. No automatic memory write from model output, no unreviewed truth promotion. Resolved evidence appended as data; native token counting and original tool-history rules unchanged. Test two compression cycles, private agent boundaries, supersession and archived source resolution. Prior summaries still used in later proposals; no full semantic contradiction detection or complete memory quality evaluation. No independently measured model recall or long-term reasoning improvement. No permanent process added.

## Phase 3 — retrieval

`knowledge_adaptive.retrieve` routes exact symbol, bounded AST relationships, lexical or explicitly requested hybrid retrieval and adjacent evidence. Dedup by chunk ID and byte cap; final native token accounting remains separate. Abstention only for empty results, no calibrated confidence. `knowledge_relationships.references` returns syntax-derived references from bounded lexical candidates, not a complete call graph. `knowledge_freshness.verify_results` binds optional explicit Git root and alias and rejects stale or deleted active evidence at read time; historical citations preserved. Explicit sync remains required; no watcher, untracked expansion or proof against concurrent change after return. `KnowledgeStore.reusable_vectors` and `Tools.index` reuse exact matching chunks only in same lineage and reviewed model identity; verify existing source/citation and vector shape, atomically publish full new vector set. Tested with actual native sqlite-vec and deterministic embedding fixture, not real ONNX. Existing document extraction and Git sync preserved. New result budget is serialized evidence bytes, not a model context guarantee.

### Measured trade-off

12 manually labelled technical queries across 20 selected first-party source modules, top 5, one negative query. Same local Linux fixture corpus. Results in v014-retrieval-evidence.json (includes query labels and output identities). Lexical: Precision .2333, Recall .9167, MRR .9028, nDCG .8623, median 1.86ms. Adaptive: Precision .2500, Recall .9583, MRR 1.0000, nDCG .9575, median 29.46ms. Index synchronization about .324s. Negative query abstained. Selected small suite, not held-out or representative, not semantic quality; adaptive costs ~16x median latency on this suite and remains opt-in. No fair comparative serving benchmarks. No broad multilingual syntax, verified semantic graphs, automatic sync, layout-aware/OCR, representative semantic/reranking evaluation or multi-query model planning.

## Phase 4 — research and cross-pillar integration

`research_plan.research`: local lookup first, explicit external boolean plus existing opt-in provider policy, one user query, four discovered sources, at most two fetches, cache TTL, partial error and completion reason. Local evidence never auto-copied into outbound query. Existing fetch workers, quotas, approved managed-tool journaling, scoped knowledge, citations, model admission retained. Cache references historical active source bytes and age, not freshly verified claims. Per-operation deadlines with stop check, not strict overall elapsed cap; page evidence budget not cap of all metadata. No automatic query refinement, alternate provider, conditional GET, source-independence analysis or authoritative synthesis. No browser. New CLI and MCP tool definitions for adaptive search, related code and bounded research; MCP probe contract updated, SDK unavailable. Existing six-pillar HTTP integration fixture regressions passed. No actual full autonomous coding run, live ZCode or provider test. ZCode action execution remains external.

## Phase 5 — operations

Root Install-ALIE.ps1 profile wrapper and Start-ALIE.ps1 reviewed-budget wrapper, no duplicated installer or lifecycle logic. Explicit architect candidate; optional reviewed embedding/reranker and MCP inputs; no automatic activation. Doctor checks target hardware, receipt, expected artifact size/hash, setup marker and environment read-only. It never grants production or lab approval. CLI version and snapshot commands. Existing desktop acceptance runner remains, no fabricated calibration values. Windows execution unverified. No new all-in-one daemon status/stop/update/uninstall management; existing foreground service and offline release staging. No automatic WDDM measurement or full configuration generator. Operational documentation and examples updated. Public distribution license, CI, contribution ecosystem and reproducible vulnerability scanning remain pending.

## Actual verification commands and scope

- Original/current `PYTHONPATH=<repo> python /tmp/alie14-witness.py`: six original failures, six rejections after patch.
- `ALIE_TEST_VEC_EXTENSION=/tmp/alie-vec/vec0.so python -m pytest -q tests/test_v014_maturity.py`: 13 passed in final complete regression run (1.74s); includes real SQLite/WAL, Git, native vector and controlled web/embedding worker responses.
- `ALIE_TEST_VEC_EXTENSION=/tmp/alie-vec/vec0.so python -m alie.test_runner`: exit 0, 19 isolated modules, 402 passed, 1 Windows-only skip. Actual log v014-regression.txt. No count used as quality score.
- `PYTHONPATH=. python /tmp/alie14-native.py`: exit 0, actual previously compiled pinned native Linux CPU server, tiny random-weight Llama/Qwen4exp fixtures. Input token parity/idle checks; cached tokens 0/75/84 and 0/0/81 out of 85. v014-native-cpu.json. Not actual 9B/35B model or target GPU.
- `python -m compileall -q alie tests`, `git diff --check`: pass. AST inventory parsed all modules. No Windows PowerShell runtime or vulnerability scanner available.
- Native source/ZIP verification performed separately at packaging; external package verification report records result.

## Final acceptance matrix

Each row is scoped to the named capability, not an endorsement of its entire pillar.

| Capability | Classification |
|---|---|
| Native CPU protocol execution on tiny fixtures | Implemented and verified |
| Single-generation lease, model-affinity and gateway fixture integration | Implemented and verified |
| Static filesystem alias, credential and partial-schema regressions | Implemented and verified |
| Native SQLite snapshots, separate-path restoration in Linux lab | Implemented and verified |
| Windows snapshot publication / profile wrapper / receipt diagnostic | Implemented but physically unverified |
| Managed governed constraints, reviewed private recall and archive recovery | Implemented and verified |
| Real full-model memory compression / long-horizon semantic recall | Blocked by external prerequisites |
| Explicit Git sync and opt-in retrieval freshness | Implemented and verified |
| Adaptive lexical/Python syntax retrieval and evidence caps | Implemented and verified |
| Native vector fixture reuse and identity validation | Implemented and verified |
| Full semantic embedding/reranker quality | Blocked by external prerequisites |
| Existing PDF/Office text parsing and Linux ceilings | Implemented and verified |
| Windows parser containment and native shared gate | Implemented but physically unverified |
| Multilingual grammar support, full semantic call graph, automatic Git watcher | Not implemented |
| Bounded research workflow with provider/fetch fixtures and cache | Implemented and verified |
| Live SearXNG/Trafilatura and actual external evidence acquisition | Blocked by external prerequisites |
| Multi-provider research, conditional HTTP, autonomous source synthesis | Not implemented |
| MCP v2 and real ZCode client execution | Blocked by external prerequisites |
| OS-level research/document sandbox and unrestricted browser | Not implemented |
| Native Windows CUDA and llama-swap | Implemented but physically unverified |
| RTX 3060 full 9B model qualification | Blocked by external prerequisites |
| 35B resource-fit and reasoning candidate | Experimental |
| Parallel GPU generation | Experimental |
| Complete WDDM telemetry | Not implemented |
| Full-model 8-hour stability / autonomous engineering benchmark | Blocked by external prerequisites |
| Versioned migration framework, full SBOM/hash lock, CI and vulnerability scan | Not implemented |
| Full unified service management and automatic calibration | Not implemented |
| Operational documentation and local contribution instructions | Implemented and verified |

Phase 1–5 full acceptance gates remain open due to the above gaps, particularly WDDM, OS sandbox, Windows install/containment, real models, real semantic quality and ZCode. Independent adoption and achieved scores cannot be assigned. Do not activate experimental paths or treat the release as production-ready. Use docs/QUICKSTART.md and the existing reviewed qualification flow; preserve evidence. Further work should be driven by measured failure and actual user workflow, not score targets.
