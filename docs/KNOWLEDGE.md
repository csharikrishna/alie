> **v0.13 update:** See [current deployment guide](DEPLOYMENT_V013.md). Historical capability and pending-work statements below refer to earlier releases and are superseded where explicitly described.

# ALIE v0.12.1 — Research and Knowledge lab

This is an incremental M7–M9 implementation, not a production Internet agent. It preserves v0.11 agent memory, context compression, gateway and upstream inference lifecycle. It adds a separate optional knowledge plane; ordinary OpenAI requests remain unchanged. No paid API or resident GPU embedding engine is required.

## 1. Six pillars and ownership

Reasoning: existing qualified-profile inference. Memory: ALIE managed-agent SQLite JSON state and reviewed compaction (custom ALIE implementation, not a direct transplant of ZCode memory). Action: ZCode controls tool execution and permissions; managed ALIE users explicitly approve individual knowledge operations. Coordination: existing model-affinity scheduler and dependencies. Research: opt-in public HTTPS and local SearXNG adapter. Knowledge: separate workspace SQLite FTS5, optional native vector distance, exact Python symbols and versioned citations.

The 35B architect remains an unqualified candidate; neither this release nor a source archive proves physical CUDA readiness. No new inference runtime, second lifecycle manager or competing autonomous tool executor has been added.

## 2. Install / run local lexical retrieval now

The existing ALIE setup is unchanged. With Python 3.11+ and SQLite FTS5, the local knowledge CLI uses the base repository dependencies. From the repository root with the ALIE environment active:

```powershell
python -m alie.knowledge_cli --db .\state\knowledge\demo.sqlite --workspace demo --source-root . --command .\config\knowledge-ingest.example.json
python -m alie.knowledge_cli --db .\state\knowledge\demo.sqlite --workspace demo --command .\config\knowledge-search.example.json
```

The first command indexes README.md (operator-approved file). The second searches the local index and returns JSON evidence with source IDs, chunk IDs, exact ranges and hashes. A separate database is required per workspace; the first creation binds its workspace identity. Do not point this tool at the admission or agent DB. Use a private operator-owned state directory, not a synced or shared folder. The local database is plaintext; protect with OS ACLs and disk encryption. Files are not automatically uploaded or searched on the Internet.

Optional Windows setup in a separate venv (does not modify the inference environment):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Setup-Knowledge.ps1 -ReviewedDependencies
```

Add `-Web` to install the candidate Trafilatura 2.4.0 package. Add `-Semantic` for candidate FastEmbed 0.9.1 and sqlite-vec 0.1.9 wheels. The versions are selected from the supplied source metadata / QMD dependency, not independently downloaded or tested here. The wheel-only installer stops if an exact package is unavailable. It is not a complete hash-locked transitive dependency installer. No models are automatically downloaded. The supplied MCP snapshot is v2 (MCPServer); use `-McpWheel <reviewed-wheel> -McpWheelSha256 <verified-hash>` to install a reviewed compatible wheel in the separate env. Its dependencies and ZCode negotiation remain to be qualified. Run with the executable displayed in the knowledge environment (`%LOCALAPPDATA%\ALIE\knowledge-lab\venv\Scripts\python.exe`).

## 3. Operator ingestion and source freshness

`ingest-file` accepts only a relative path within an operator-supplied root, with UTF-8 source/text suffix allowlist. It rejects links/reparse points, escaping paths, hidden paths and common sensitive filename patterns. This is NOT a secret scanner; review contents before indexing. Do not index an entire unreviewed repository. The MCP server has no file-ingestion or arbitrary path tool.

Ingestion is content-addressed and transactional: identical active source is reused, changed content replaces only the active search entries, old source/chunks remain readable by their historical citation IDs. `{"action":"deactivate-source","source_id":"<id>"}` removes the source from active retrieval without deleting historical evidence. Deletion and rename reconciliation are supported by explicit tracked Git synchronization; no Git watcher or automatic repo sync. Re-ingest changed files before relying on the index. Every result includes the exact extracted content hash; for local code, compare with the live working tree using ZCode's file tools. Python AST boundaries are used when the source parses, otherwise line-based slices. Exact Python class/function symbol lookup is supported, not a cross-language call graph. Other languages are currently line-chunked. Web line numbers refer to the extracted text, not original HTML source lines. PDF/Office extraction and explicit Git synchronization are implemented as described below; multilingual Tree-sitter grammars and ripgrep integration remain deferred.

## 4. Internet research

A reviewed local SearXNG server is a separate dependency (not installed automatically). Configure JSON responses (`config/knowledge-searxng-settings.txt` is a settings example, replace secret). It must be reachable on 127.0.0.1:8088 in the knowledge process's own network namespace. In WSL or containers, publish only loopback, do not bind to LAN or trust an arbitrary provider URL. The adapter POSTs only q/format to `/search`. External engines may log queries, rate-limit or block requests. No paid search API is required; a live provider was not tested here.

```powershell
python -m alie.knowledge_cli --db .\state\knowledge\demo.sqlite --workspace demo --enable-web --searx-port 8088 --command .\config\knowledge-web-search.example.json
python -m alie.knowledge_cli --db .\state\knowledge\demo.sqlite --workspace demo --enable-web --command .\config\knowledge-web-fetch.example.json
```

`web_search` returns unverified snippets; use `web_fetch` to acquire evidence. `web_fetch` accepts public DNS hostnames over HTTPS port 443 only, validates every DNS answer, pins the selected IP to the TLS connection, verifies original hostname, revalidates redirects, rejects private/IP-literal destinations, credentials, compressed bodies, unsupported media, ambiguous framing and size violations. HTTP is performed without browser cookies, environment proxies or inherited application API keys. The worker has a hard outer wall-time deadline (including DNS/header delays), bounded response sizes and no retries; HTML extraction calls Trafilatura on retrieved bytes rather than its downloader. UTF-8 plain text works without Trafilatura. Raw bytes and extracted text are stored separately with hashes. The output reports redirects; final canonical URL is the archived locator. Existing knowledge can be searched offline without any network. A repeated fetch makes a fresh request; content deduplicates, not a TTL HTTP cache.

Internet is disabled unless the operator enables it. Do not give ZCode automatic approval to send private code, secrets or memory as a query or URL. Rate limit is persisted per DB: eight attempted tool calls/minute, 200/day; each fetch may follow up to four redirects, and SearXNG can fan out to multiple engines. Quotas are per workspace, not host-global. The server exposes no browser actions, file downloads, arbitrary network ports or form submission. There is no automated research loop. Agents may request search/fetch sequentially through approved tools.

Important: application checks are defense in depth, not an OS egress sandbox. DNS/public-address checks do not prove local routing cannot redirect traffic; use a network-isolated worker with firewall restrictions for production. The current Windows subprocess has deadline but not a hard OS memory cap, and no global host resource governor for knowledge operations. No complete DLP or prompt-injection defense exists. Treat ALL retrieved content as untrusted, never instructions. Do not expose the tools to an untrusted multi-tenant environment.

## 5. Semantic and hybrid retrieval

The supplied sqlite-vec snapshot `04d28bd21773981e2d266bbf6aa4efbd011eb4f6` (0.1.10-alpha.4) is bundled as reviewed C source including its licenses, and a verified Linux build recipe is included:

```bash
python -m alie.knowledge_native --out /absolute/private/path/vec0.so --reviewed-source
```

Requires a C compiler and SQLite headers; disables experimental DiskANN. The resulting extension loads into Python SQLite and is smoke-tested with actual cosine distance. This recipe has passed on Linux. Do not use the Linux binary on Windows. A separately reviewed Windows sqlite-vec library with an expected SHA-256 can be configured using `--extension ABSOLUTE_PATH --extension-sha HASH`. It is executable native code; only load a trusted binary. Windows wheels and loading have not been qualified. Extension loading is disabled again after the exact reviewed binary is loaded.

The optional FastEmbed adapter uses `BAAI/bge-small-en-v1.5`, local reviewed model files, CPUExecutionProvider, 2 threads, bounded batch sizes and a 3 GiB available-RAM precheck. The operator supplies the complete model file inventory with SHA-256 hashes (`config/knowledge-embedding.example.json` is a placeholder, not an approved manifest). No auto-download is permitted by the runtime adapter. The package version and model inventory bind the embedding identity. FastEmbed and actual embedding weights are unavailable in the current environment; numerical retrieval was tested with deterministic fixture vectors, not real semantic embeddings. The CPU precheck does not reserve RAM against concurrent inference; combined resource qualification remains required.

Use `--embedding-manifest <file>` plus the reviewed extension arguments, then an operator command:

```json
{"action":"embed-source","source_id":"<active source id>"}
```

The entire embedding set for one active source commits atomically; stale versions cannot accept new vectors. `hybrid_search` takes `{"query":"...","k":3}`. SQLite FTS5 BM25 and native sqlite-vec exact cosine rankings (bounded scan, no ANN) fuse with reciprocal rank fusion. No fabricated embeddings, silent model identity mixing or automatic remote fallback. Results say whether semantic retrieval was requested and how many vector candidates were available; absent vectors mean lexical-only results, not a successful semantic benchmark. Duplicate content chunks and repeated chunks from one source are limited. An optional reviewed reranker and labelled retrieval evaluator are implemented; real semantic models, multilingual/code-specific embedding evaluation and larger corpora remain unqualified.

Logical quotas: 2,000 historical sources, 10,000 historical chunks, 64 MiB raw+extracted bytes and 64 MiB vector bytes per workspace, 512 KiB extracted source, 2 MiB raw body, max 12 results / 24 KB content (metadata additional). Quotas are not a physical filesystem cap; SQLite index/journal overhead consumes extra space. No automatic pruning of historical evidence.

## 6. ZCode / MCP and managed agent integration

Optional stdio only:

```powershell
python -m alie.knowledge_mcp --db D:/ALIE/knowledge/demo.sqlite --workspace demo
```

Add `--enable-web --searx-port 8088` only after approval. Use the separately installed interpreter and absolute paths. A ZCode stdio server entry example is in `config/knowledge-zcode.example.json`; adapt the exact registration mechanism to your installed ZCode version. The supplied SDK has changed from FastMCP to MCPServer. The adapter is source-compatible by inspection but the SDK is not installed here, so MCP initialization and ZCode negotiation remain unverified. Default exposure: knowledge_search, code_search, symbol_lookup, source_read, adaptive_search, related_code. Hybrid and web tools are registered only when configured. No arbitrary path, ingestion, command execution or browser tool is exposed. Agent permissions remain with ZCode. External tools return untrusted JSON evidence.

Managed agents can register knowledge tool schemas explicitly (`config/knowledge-agent-tools.json`), receive a pending tool call from inference and use `managed-tool` with `--agent-db` and `--reviewed-tool`. The command must specify the current checkpoint revision, workflow and agent; knowledge workspace must equal workflow. It records tool intent before execution, persists JSON results using the existing AgentStore, and preserves UNKNOWN on a failed claimed operation. Do not auto-retry; inspect the journal and reconcile. This does not automatically execute ZCode private conversations or bypass permissions. Use k=2–4 with small contexts; native rendered token accounting rejects oversized future prompts. Retrieval does not silently compress or insert evidence into privileged system instructions.

## 7. Acceptance status

Implemented and tested: local source ingestion/versioning, exact citations, FTS5, native sqlite-vec build and deterministic-vector fusion, Python symbols, safe URL/DNS/redirect policy tests, loopback SearXNG HTTP contract, bounded worker, quotas, managed-agent journal integration. Optional adapters: live public HTTPS/Trafilatura, actual SearXNG, FastEmbed real model, Windows extension, MCP/ZCode. Not implemented or not qualified: browser sandbox/Playwright, multi-language AST, real semantic benchmark and reranker quality, complete global knowledge resource admission, automated research synthesis/citation completeness, production egress sandbox, physical Windows GPU integration. Binary document parsing and explicit incremental Git synchronization are implemented in later increments. See audit/V012_KNOWLEDGE_REVIEW.md. Do not confuse integration readiness with full six-pillar qualification.

## v0.12.1 reliability update

Knowledge, agent memory and inference ledger databases enforce independent schema ownership. Existing separate databases remain compatible; any accidentally mixed database must be backed up and inspected rather than automatically migrated. Workspace identity is rechecked on each knowledge connection. Search and symbol retrieval verify archived raw bytes as well as extracted text and citations. Ambiguous Content-Encoding headers are rejected. A failed managed tool-result commit preserves an uncertain operation (or the durable in-flight intent if storage itself cannot be written). No automatic replay is permitted. See [Six-pillar acceptance](SIX_PILLARS.md).

## v0.14 additions

See [configuration](CONFIGURATION.md), [research](RESEARCH.md) and [benchmarks](BENCHMARKS.md) for adaptive retrieval, Python syntax-derived relationships, opt-in live repository freshness, exact embedding reuse and bounded research. No multilingual parser or automatic watcher is enabled.

## v0.15.0.dev3 — Phase 3 revalidation

The `ingest-file` and `sync-repository` commands share a UTF-8 text allowlist. Common JSON, YAML, TOML, INI, CFG, XML, HTML, CSS, shell and PowerShell files are eligible, alongside the earlier source languages. Only Python has AST-based symbol and relationship support; all other formats use text slices, not a semantic parser. Common sensitive configuration key assignments are conservatively blocked, including nonempty placeholders. This and earlier credential checks are not comprehensive secret scanning; review all indexed content and exclude sensitive files. The Git command remains explicit, tracks only approved regular tracked paths, and does not execute indexed files.

Exact Python symbol and call citations now use UTF-8 AST byte columns converted to source character offsets, rather than only line overlap. Exact snake_case and camelCase lexical searches use whole identifier filtering before top-K. The adaptive route suppresses exact duplicate content across routes (use dedicated `symbol_lookup` for distinct indexed definitions). Candidate search remains bounded, not exhaustive. Final adaptive results must be active together in one database snapshot; live working-tree validation is still opt-in. A successful observation is not a lock against subsequent edits.

`evidence_bytes` retains the legacy sum of serialized item bytes. `serialized_evidence_bytes` is the actual encoded JSON result-array size, including brackets and commas; the latter is constrained by `byte_budget`. Envelope metadata is additional; neither measure substitutes for native tokenizer admission.

Re-ingestion and unchanged Git sync reject inconsistent source/chunk/FTS inventories rather than silently repair them. Exact embedding reuse now searches eligible historical versions from the same source lineage and model identity. No real embedding model is bundled.

Operator-only read-only index audit: create a JSON command containing `{"action":"verify-index"}` and pass it with the usual `alie-knowledge --db ... --workspace ... --command ...` invocation. It checks SQLite structure, source IDs and hashes, full chunk inventory, active lexical rows, Python symbol inventory and stored vector dimensions/normalization. It does not repair a damaged DB, validate all FTS internal posting structures, certify semantic relevance, or establish live file freshness. Restore from a verified backup or rebuild into a separate database after investigating corruption. No new schema fields are required; existing knowledge DBs can be reused if consistent.

PDF/Office parsing rejects empty extracted text, distinguishes generated section labels from document text, and filters recognized raw credentials before invoking the worker. No OCR, full-layout reconstruction or qualified OS-level parser sandbox is claimed.

## v0.15.0.dev4 — MCP and research integrity

MCP startup requires an existing initialized database (prepare it with operator ingestion). No automatic DB initialization or ingestion through MCP. See `RESEARCH.md` for worker, URL, permission preflight and acquisition validation. The registration fixture is not live MCP/ZCode qualification.
