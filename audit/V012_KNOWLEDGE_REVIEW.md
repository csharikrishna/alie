# ALIE v0.12 knowledge/research source integration review

## Source evidence

Reviewed `ALIE_Knowledge_Upstreams.zip` directly: 27,627 ZIP entries, 691,401,061 uncompressed bytes, twelve repository records, thirteen snapshot records including Tree-sitter's gitlink, no collector-reported failures. The full manifest and archive SHA-256 are retained in `config/knowledge-upstreams.json`. These are supplied snapshot identities, not independently authenticated Git commits. This is a targeted source-level review, not exhaustive certification.

| Repository | Inspected source boundary | Decision |
|---|---|---|
| SearXNG | `searx/webapp.py` /search GET/POST, formats check, JSON results; `searx/settings.yml` formats | Separate trusted loopback service adapter; do not embed the AGPL service in ALIE. Live service pending. |
| Trafilatura | `trafilatura/core.py` extract signature, metadata and extraction flow; package version 2.4.0 | Optional byte-input HTML extractor; do not delegate fetching or SSRF checks to extractor. Dependencies absent locally. |
| FastEmbed | `fastembed/text/text_embedding.py` constructor, passage_embed, query_embed; `fastembed/rerank/cross_encoder/text_cross_encoder.py` rerank API; 0.9.1 metadata | CPU-only local reviewed model adapter, no implicit downloads. Actual embeddings/reranker qualification pending. |
| sqlite-vec | `sqlite-vec.c`, `sqlite-vec.h.tmpl`, Makefile, VERSION and licenses | Direct upstream C source reuse; native Linux build and cosine SQL verified. Pre-release snapshot, disable DiskANN, bounded exact scan. Windows wheel separately reviewed. |
| MCP SDK | `src/mcp/server/fastmcp.py` removal notice, `mcpserver/server.py` tool/run methods, `examples/mcpserver/readme-quickstart.py` | Use MCPServer v2 stdio adapter; released wheel and ZCode negotiation pending. |
| MarkItDown | `packages/markitdown/src/markitdown/_markitdown.py` local/stream/url converter boundaries, dependencies | Future isolated local parsing; avoid URL convenience path bypassing fetch policy. |
| Tree-sitter | README node ranges/query captures and gitlink manifest | Future multilingual grammar adapter; current Python stdlib AST supports exact definitions without extra resident dependency. |
| QMD | `package.json`, `src/store.ts`, `src/llm.ts`, `src/mcp/server.ts` | Reference hybrid/RRF/reranking, but node-llama-cpp is another native stack. Benchmark separately before adopting. |
| Playwright MCP | README stdio/browser configuration | Defer until actual egress and browser sandbox verified. No browser permission escalation. |
| Docling | `docling/document_converter.py` format options | Document pipeline challenger; evaluate isolated PDF/tables and RAM. Not included in baseline. |
| ripgrep | `GUIDE.md` ignore and binary filtering | Future repository exact search; existing ZCode tools already handle file search. |
| ZCode | `apps/zcode-cli/packages/core/src/subagent/mcp-config.ts`, MCP runtime CONTRACT.md, source memory directory inventory | Client owns actions, approvals and its own context. Optional ALIE MCP tools; no automatic client memory replacement. |

## What changed

- `knowledge_store.py`: one workspace per operator-owned DB; transactional version and historical citation preservation; FTS5/BM25; Python AST/line slices and symbols; optional sqlite-vec cosine distance, RRF, deduplication; logical quotas and outbound quotas; citation content/metadata/range checks, raw hash check on citation read.
- `knowledge_web.py` + `knowledge_worker.py`: trusted loopback SearXNG POST, direct HTTPS DNS-pinned fetch with TLS hostname verification, redirect validation and framing/body limits; bounded child process; HTML extraction dependency gated. No environment proxy or application key inheritance.
- `knowledge_embed.py`: explicit reviewed local model inventory and CPU provider, offline model adapter. No embedding runtime or weights present here.
- `knowledge_cli.py` + `knowledge_mcp.py`: fixed-scope tools, opt-in external queries, managed-agent durable intent bridge; MCP stdio registration based on supplied SDK API, not yet executed.
- `knowledge_native.py`: actual compact C source bundle, licenses, SHA-256 manifest, Linux build and native probe. No foreign binary merged into inference runtime.
- Optional separate Windows dependency setup; no change to existing inference setup. Preserve all v0.11 files. Release inventory includes both core source and knowledge C source bundles.

## Evidence and limits

- `v012-native-vec.json`: actual compilation of upstream sqlite-vec v0.1.10-alpha.4 with gcc/cc, successful dynamic load into SQLite 3.46.1 and cosine self-distance 0.0.
- `v012-knowledge-tests.txt`: focused fault and functional tests using actual SQLite FTS5, native extension and deterministic fixture vectors; includes loopback provider, worker, workspace binding, stale historical versions, data mutation, quota rollback, malicious URL/DNS/redirect, wire framing, raw archive and managed-agent journal checks. No real semantic model quality claim.
- `v012-core-regression.txt`, `v012-agent-regression.txt`, `v012-policy-regression.txt`, `v012-wire-regression.txt`: separately executed groups of previous and new tests; core log includes an earlier 35-case knowledge suite, superseded by final focused results. One Windows-only skip. Do not sum duplicate tests as an achievement.
- CLI ingested the actual ALIE README and retrieved three matching evidence chunks with exact source location.
- Live public research, Trafilatura extraction, FastEmbed model, MCP handshake, SearXNG actual engine behavior, Windows setup, and physical GPU execution not tested. DNS and optional dependency availability prevented these checks. Actual SearXNG-compatible loopback HTTP is a provider test double, not the SearXNG program.

## Open release gates

M7: real SearXNG, live HTTPS and extraction, TLS/rebinding integration, egress sandbox, browser isolation, bounded research orchestration and optional cache freshness. M8: real local embedding artifacts, hybrid relevance and reranking benchmark, Git incremental sync/deletion, multilingual AST and parser isolation, PDF/Office, resource measurement. M9: real MCP v2/ZCode negotiation and permissions, model-side tool reliability and evidence/context selection. M10: OS-level sandbox and shared resource admission, secret/PII leakage defense, injection and data poisoning testing, physical stress tests, installation/rollback, real autonomous coding benchmarks. This is an initial knowledge tranche, not full M7–M10 acceptance.
