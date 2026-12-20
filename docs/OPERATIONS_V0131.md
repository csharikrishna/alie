# ALIE v0.13.1 — Configuration, interfaces, security and recovery

**Controlled desktop qualification candidate only.** This guide supersedes conflicting details in older historical documents; the detailed step-by-step deployment commands remain in [DEPLOYMENT_V013.md](DEPLOYMENT_V013.md) and [INSTALL.md](INSTALL.md). Review [the acceptance matrix and issue register](../audit/MASTER_ENGINEERING_AUDIT.md) before starting. Neither setup success nor CPU-fixture execution certifies your GPU.

## Architecture and trust

ZCode (user-authorized tool execution, conversation, workspace) or operator-managed agents (local JSON checkpoints) → authenticated loopback ALIE gateway → exclusive durable lease + resource gate → private llama-swap → selected private llama.cpp runtime. Native engine owns template/tokenization, KV cache and CUDA. Local knowledge CLI or optional MCP stdio → workspace DB, worker process, reviewed source or explicitly enabled external research. The managed-tool bridge commits intent before invoking a knowledge operation and records its structured result before reasoning resumes. ZCode conversations are not automatically imported into the managed store. Local operator/Windows user is the trust domain; workspace labels are not multi-tenant ACLs.

| State | Owner and authority |
|---|---|
| Admission control, request bindings, epoch, operation ID | `Ledger`, SQLite; exclusive owner verified against active row; actual cleanup is runtime adapter responsibility |
| Model process residency | llama-swap; ALIE may request management through private authenticated interface, verify process exit/idle, abort supervised process tree |
| Agent checkpoint, message JSON, compaction archive, operation events | `AgentStore`, separate SQLite database; revision compare-and-swap |
| Source bytes, extracted text, chunks, vectors, version/citation IDs, rate quotas | `KnowledgeStore`, separate per-workspace SQLite file; no mixing with inference or agent DB |
| Installed binary/model identities | `install.json` and exact candidate manifests; local hashes + source metadata; not signatures against malicious local user |
| Release selection | `ReleaseStore` offline pointer; never switches live inference automatically |

## Setup and configuration

Use native Windows PowerShell, not WSL. Extract the complete package into a fresh source directory. Review local source, upstream license files and release SHA-256 from a trusted channel. Use a private local NTFS SSD directory; avoid network drives, cloud-sync or paths shared with untrusted users. Retain the old extracted release and backups of private state. Example:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Setup-ALIE.ps1 -InstallToolchains -ReviewedUpstream -Knowledge -KnowledgeDocuments -KnowledgeSemantic -KnowledgeWeb -Architect qwen4-iq4xs -Work D:\ALIE
```

This requests installation, not full six-pillar activation. Vendor downloads, elevation/restart, supported Go/CUDA/MSVC, NVIDIA driver and disk space are prerequisites. Prefer 100 GB free for combined artifacts and toolchains, not a guarantee. Omit architect for the first worker-only setup if necessary. Semantic model assets require independently reviewed exact `-EmbeddingRevision` / `-RerankerRevision`, and MCP requires reviewed `-McpWheel` / `-McpWheelSha256`. SearXNG is a separate trusted loopback service, not provisioned here. The optional vector backend needs a reviewed Windows extension and hash; do not use the Linux .so. Optional Python dependency versions are constrained, not a complete hash-pinned transitive lock. No model promotion or cloud fallback.

- `config/worker.manifest.example.json` or generated worker manifest: exact runtime and swap commits, binary and model file identities. `install.json` records staged artifacts. v0.13.1 launch checks manifest content against the receipt, not only its filename.
- `config/` profiles, peaks and architect settings are examples. Copy and fill measured cold/warm incremental RAM, VRAM and commit budgets; use initial 8192 context. 16K/32K or alternative recipes require separate qualification. Never use unmeasured zero budgets.
- `bootstrap.pending` or non-success receipt means the installation did not finish. Re-run setup; do not delete markers or manually amend hash values. Release staging restores bundled sources and includes `AGENTS.md`.
- `Start-ALIE.ps1` requires `-Peaks` and `-ReviewedBudgets`; optional dual start requires `-Architect`, `-ArchitectPeaks`, `-ArchitectSettings`, `-ReviewedSingleModelTrials` after separate lab trials. The private generated bearer key stays local; keep the launching PowerShell open. The script holds the setup/launch lock. Stop with normal console interruption and verify owned processes exit; never kill unrelated processes. Do not delete the shared resource lock file.

## API reference

All gateway routes require the private bearer token. Bind to 127.0.0.1:8090. Private swap/runtime ports are not client-facing. For remote access, configure an independently reviewed SSH tunnel (no public bind, no direct management port exposure); do not assume WSL loopback forwarding works on every Windows version.

| Route | Input / output | Failure contract |
|---|---|---|
| `GET /health` | JSON plan/host/instance/epoch, resident/busy, status, lab-only flag | 401 auth, 503 if unsafe/unavailable; not a hardware certification |
| `GET /v1/models` | Available lab aliases (`local-worker`, optionally `local-architect`) | 401/503; no implicit fallback |
| `POST /v1/chat/completions` | Strict JSON messages, explicit model, supported generation and tool options; SSE or JSON; optional `X-ALIE-Context-Limit`, `X-ALIE-Operation-ID` | 400 invalid/context, 401, 413 size, 415 framing/type, 429 pre-dispatch contention, 503 fault; interrupted stream is not success |

Actual request allowlist and response contracts live in `requests.py`, `protocol.py`, `lab_service.py`, `lab_runtime.py`. No arbitrary private upstream endpoints exposed. Non-stream usage is mandatory, streaming usage required when requested; complete rendered token count is taken from the native endpoint. Terminal success requires protocol completion, verified idle and final resource checks. For unknown outcomes inspect the operation ledger; no blind retry. Context rejection before generation does not poison an otherwise proven healthy service. Model switching proves previous process eviction and then rechecks cold memory.

Private adapter contracts are source- and version-dependent: llama.cpp `/health`, `/slots`, `/v1/models`, `/v1/chat/completions/input_tokens`, `/v1/chat/completions`; llama-swap routing and unload through its pinned management API. These are not public operator commands. Actual Windows integration remains unqualified.

### Managed-agent JSON

`python -m alie.agent_cli --db PRIVATE_AGENT_DB --command COMMAND.json --port 8090`. Read/write operations use `action`, `workflow`, `agent`, and current `revision` when mutating (see `agent_cli.dispatch` for exact field lists). Supported actions: create, get, append, run, advance, tool-start, tool-deny, tool-result, uncertain, reconcile, complete, compact-plan, compact-propose, compact-review, compact-apply, export, events, overview. The new denial command is:

```json
{"action":"tool-deny","workflow":"project","agent":"worker","revision":7,"reason":"Operator declined outbound research"}
```

Use the actual current revision. This only handles `TOOL_PENDING`, records `executed:false`, and retains the tool-call identity. It cannot clear a started or unknown action. Tool result requires matching durable operation ID; don't fabricate results. Completion requires a normal stop plus reviewed evidence. Dependencies are existing-only and immutable. Compression plan/source hash, review and apply are distinct operations; the audit adds archive inventory validation during checkpoint load. Export and archive traversal verify payload hashes. Back up all tables together. No automatic restore of unverifiable history.

### Knowledge and MCP

`python -m alie.knowledge_cli --db PRIVATE_KB_DB --workspace project --command COMMAND.json`. For indexing, use an approved `--source-root`. Commands: ingest-file, ingest-document, sync-repository, deactivate-source, embed-source, embed-pending, evaluate-retrieval, managed-tool, tool. Tools: knowledge_search, code_search, symbol_lookup, source_read; optional hybrid_search, reranked_search, web_search and web_fetch. Use the examples in `config/` and detailed `KNOWLEDGE.md`. Optional `alie.knowledge_mcp` is stdio using the reviewed v2 `MCPServer` API, not v1 FastMCP. No arbitrary path ingestion or tool execution exposed by MCP. Start with read-only lexical retrieval and explicit tool allowlist in ZCode. Research is disabled unless explicitly opted in; the external provider may log queries.

Research limits: public HTTPS, validated DNS + pinned peer, verified TLS, bounded redirects/size/time, no compressed responses, separate loopback SearXNG. Recognizable credential patterns rejected for initial outbound input, text and binary ingestion. This is not DLP, complete secret detection or a network sandbox. Retrieved pages and tool output are untrusted data; the user must approve disclosures and external effects. No browser automation is implemented. Document worker is bounded; Linux process memory ceiling checked, Windows Job Object pending. No complete hostile-document isolation. Native vector distance uses reviewed SQLite extension; real embeddings/reranking are optional and still unqualified. Index sync requires a quiescent tracked Git working tree; validation checks at the start/end of the DB transaction but cannot freeze the filesystem. Re-sync and verify live source before editing. Precision@K counts distinct relevant locators divided by requested K; recall@K divides by labelled relevant locators. These metrics are not reasoning quality.

## Troubleshooting and recovery

| Symptom | Operator response |
|---|---|
| Setup stopped / pending marker | Preserve sanitized console and install.json; resolve named prerequisite, re-run same script. Never substitute an unverified binary. |
| Receipt/manifest mismatch | Stop; restore verified installation or rerun setup. Don't update hashes to make stale files pass. |
| Resource busy (explicit pre-dispatch rejection) | Wait for current workload to finish; review state and submit a new approved operation. |
| Context exceeded | Reduce reviewed input or output reserve; plan and review compression. No silent truncation. |
| Incomplete stream / cancellation / memory or DB fault | Treat as unknown unless ledger proves failure before dispatch; stop service, establish actual process tree idle/exit, inspect sanitized trial evidence; never clear lease by editing SQL. |
| Agent UNKNOWN / TOOL_IN_FLIGHT | Inspect operation ID and external effect, reconcile with actual evidence; no auto replay. `tool-deny` only before execution. |
| Missing/corrupt archive or citation | Stop using affected DB; back up original bytes, recover from a verified consistent backup. Do not remove journal rows to bypass checks. |
| Git sync fails | Leave old index intact, resolve changes/secret/size issue, quiesce repo and explicitly resync. Old index is not proof of current code. |
| Retrieval artifact partially downloaded | Setup rejects invalid final files; verify/quarantine with operator review. New writes stage outside model root and publish only complete files on filesystems supporting hardlinks. |
| MCP unavailable | Check reviewed SDK v2 wheel and dependency versions; run probe. Do not substitute a v1 SDK or expose shell. |

SQLite corruption, physical disk-full, driver failure, external OS process escape, and malicious same-user modifications are not fully recoverable automatically. Maintain offline consistent backups. A staged source release rollback does not roll back data migrations or runtime processes; preserve state and independently verify prior compatibility. No automatic destructive uninstall: stop ALIE, verify owned processes stopped, archive private state and remove only the selected ALIE directories after review. Vendor tools may be shared and should not be removed automatically.

## Physical qualification order (one desktop session)

1. Setup with worker first (or download architect without activation). Capture toolchain and disk status, install receipt and optional dependency reports.
2. Measure memory and review budgets; worker lab start; `python -m alie.desktop_acceptance --isolated-lab --smoke --output PRIVATE_FRESH_DIR`, then normal worker collector. Keep prompts/test fixtures nonsecret.
3. Qualify real 9B coding and tool correctness, populated 8K, then higher context only if safe. Measure physical memory, commit, GPU budget/shared-memory and cancellation. WDDM remains a release blocker; global NVML cannot substitute.
4. Independently qualify architect, select actual runtime/model recipe by paired task outcomes and resources. If no safe fit, retain worker and mark architect unavailable. Run dual collector `--dual` only after both single-model trials.
5. Install reviewed semantic assets and actual native extension; benchmark labelled real retrieval cases, run reviewed compaction evaluations, live provider checks and MCP probe, then ZCode agent session. Browser and OS network sandbox remain missing; keep those capabilities disabled.
6. Run real sustained repository tasks and eight-hour collector (`--soak-seconds 28800`), with populated-context fixtures and separate physical failure injections. Preserve evidence, review acceptance; no automatic approval.

The collector is not an autonomous benchmark of all six pillars. Share only sanitized `summary.json` and selected evidence. Keep private keys, repository data, prompts and raw tool logs local.
