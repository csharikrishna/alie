# ALIE v0.13 — Deployment qualification guide

**Status: software-tested lab candidate; not production-approved.** The purpose of this release is to close implementable gaps and minimize work on the RTX 3060 desktop. No previous qualification gate is waived. Keep the v0.12.1 release and a backup of private state; extract v0.13 into a new directory. The bundled reviewed inference and vector sources are retained. No new source ZIP is required.

## 1. Setup once on native Windows x64

Review the sources/licenses, `INSTALL.md`, and this guide. Open PowerShell in the extracted source root:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Setup-ALIE.ps1 -InstallToolchains -ReviewedUpstream -Knowledge -KnowledgeDocuments -KnowledgeSemantic -KnowledgeWeb -Architect qwen4-iq4xs -Work D:\ALIE
```

Choose a private writable SSD path with ample space for the toolchains, build trees and models (prefer 100 GB or more free for the dual-model setup; actual requirements vary). If disk space is limited, omit `-Architect qwen4-iq4xs`. If optional dependency installation fails, correct the specific error, or explicitly omit the optional feature for a worker-first lab. Do not skip required inference regressions, bypass the incomplete-bootstrap marker, or force a model to fit. Setup installs the native stack, creates isolated inference and knowledge environments, downloads/verifies the pinned worker and selected architect artifacts, checks dependencies, and runs bounded regressions. The Windows installer itself remains unexecuted in the development environment. Official toolchain downloads, vendor prompts, restart and network availability are external prerequisites. No paid inference API is required.

`-KnowledgeDocuments` installs candidate binary document parsers and runs focused parser tests. `-KnowledgeSemantic` installs candidate FastEmbed, sqlite-vec and Hugging Face packages; actual retrieval models are not silently downloaded. `-KnowledgeWeb` installs candidate Trafilatura but does not start SearXNG or authorize external requests. Optional dependencies are not fully transitively hash-locked. `-McpWheel` and `-McpWheelSha256` specify an explicitly reviewed **v2** SDK wheel and trigger an actual stdio smoke probe. The ordinary setup does not require MCP. `-EmbeddingRevision` and `-RerankerRevision` are optional exact reviewed 40-character Hugging Face commit IDs for the models in section 5; no mutable model revision is accepted. The download helper verifies remote revision metadata and file identities, retains a manifest and never executes repository model code. Live asset download is not yet verified.

## 2. Physical inference acceptance (unavoidable)

Use the memory budget review in `INSTALL.md` section 4. Use measured positive incremental budgets and initial 8K context; do not treat the placeholder JSON in config as an approved budget. The 35B download is not activation. Launch the isolated worker once budgets are reviewed:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Start-ALIE.ps1 -Work D:\ALIE -Peaks D:\ALIE\peaks.json -ReviewedBudgets
```

In a second PowerShell, run the new consolidated acceptance collector:

```powershell
$py = 'D:\ALIE\venv\Scripts\python.exe'
& $py -m alie.desktop_acceptance --isolated-lab --smoke --output D:\ALIE\acceptance-smoke
& $py -m alie.desktop_acceptance --isolated-lab --output D:\ALIE\acceptance-worker
```

Use a fresh output directory for every invocation. Enter the private lab key when prompted. The second command runs full worker security, text/tool benchmarks; each stage is recorded atomically in `summary.json` and individual JSON files. Add reviewed populated-context fixtures with `--context-fixture FILE` and a short trial `--soak-seconds 1800` or the final eight-hour soak `--soak-seconds 28800`. It refuses a changed service instance or an unexpected model catalog. This collects evidence only; no automatic production approval or WDDM measurement is implied. Do not run simultaneous benchmarks or indexing. The output does not include the client key. Do not share private tool data or raw runtime logs indiscriminately.

Qualify each architect in its own reviewed single-model lab before dual startup (see `M3_ARCHITECT_QUALIFICATION.md` and `M4_MULTI_AGENT.md`; older document names may differ, consult the repository guide). Dual launch uses the exact `Start-ALIE.ps1` parameters `-Architect`, `-ArchitectPeaks`, `-ArchitectSettings`, `-ReviewedSingleModelTrials` in addition to worker parameters. Then repeat the collector with `--dual` in a fresh output directory. If the model does not fit, do not increase memory pressure; qualify a smaller context or alternative model/runtime. Actual coding quality requires paired, independently scored repository tasks; the collector's protocol tests are not that benchmark.

## 3. Shared resource protection

Native Windows gateway and heavy knowledge workers use one per-user lock under `%LOCALAPPDATA%\ALIE\resource-v1.lock`. The lock covers admitted inference from preparation to verified release, and cooperating knowledge parse, embedding, reranking, network acquisition and Git sync. Knowledge subprocesses check RAM and Windows commit headroom; they stop if the caller disappears or reserve falls below 2 GiB. Initial knowledge reserve is 3 GiB. A competing request can be rejected before inference dispatch (HTTP 429); retry only a known pre-dispatch rejection with a new approved operation. No automatic replay of uncertain tool actions. The memory watchdog remains authoritative. Keep the lock file in place. This does not coordinate arbitrary programs, another Windows user, WSL/container processes or all SQLite reads, and is not WDDM measurement. Idle model residency still consumes memory; heavy work can be refused even when the gate is free. Windows-specific lock and process enforcement require target validation.

## 4. Repository and document knowledge

Use the isolated knowledge interpreter and a separate private DB per workspace:

```powershell
$kb = 'D:\ALIE\knowledge-lab\venv\Scripts\python.exe'
& $kb -m alie.knowledge_cli --db D:\ALIE\project.sqlite --workspace project --source-root D:\Projects\myrepo --command .\config\knowledge-sync.example.json
& $kb -m alie.knowledge_cli --db D:\ALIE\project.sqlite --workspace project --command .\config\knowledge-search.example.json
```

The first command scans tracked working-tree text files in an operator-approved, quiescent Git repository, including staged/unstaged edits. It atomically updates changed sources and deactivates missing/deleted tracked files; unchanged files retain their identities, historical citations remain readable. Re-run after changes. This is not a watcher, does not index untracked files, and has bounded scan, byte and database limits. Built-in path and credential-pattern checks are defense in depth, not a complete secret scanner. Do not index unreviewed secrets. Only Python AST symbols are currently supported; other languages are text/line indexed. Use live file tools to check citations before editing.

`knowledge-document.example.json` is an operator command template: set `path` to a reviewed relative PDF/DOCX/XLSX/PPTX file under `--source-root`. Parsing executes in a bounded subprocess, with a 768 MiB parser-process memory ceiling (Linux verified, Windows Job Object implementation untested here), deadlines, small file limits, ZIP expansion/member checks, external Office relationship rejection and no active content execution. Only text is extracted. No OCR, embedded-object execution, full layout/table fidelity or arbitrary hostile-document sandbox. References are extracted text ranges; do not claim page-perfect citations.

## 5. Semantic search and retrieval evaluation

Candidate models: `Qdrant/bge-small-en-v1.5-onnx-Q` and `Xenova/ms-marco-MiniLM-L-6-v2`. Review the exact Hugging Face revision and artifacts. Optional setup flags can prepare them, or run:

```powershell
& $kb -m alie.knowledge_assets --candidate embedding --revision REVIEWED_FULL_COMMIT --root D:\ALIE\knowledge-lab\embedding-model --manifest D:\ALIE\knowledge-lab\embedding.json --reviewed-model
& $kb -m alie.knowledge_assets --candidate reranker --revision REVIEWED_FULL_COMMIT --root D:\ALIE\knowledge-lab\reranker-model --manifest D:\ALIE\knowledge-lab\reranker.json --reviewed-model
```

Replace each placeholder with its independently reviewed full commit. The runtime uses only verified local artifacts, CPU provider and bounded batches, with no automatic model downloads. For vectors, follow `KNOWLEDGE.md` for an independently reviewed Windows sqlite-vec extension and hash. The Linux native extension is not a Windows DLL. Pass `--extension ABSOLUTE_PATH --extension-sha SHA256 --embedding-manifest D:\ALIE\knowledge-lab\embedding.json` to the knowledge CLI and run `config/knowledge-embed-pending.example.json` until `remaining` is false. Each source commits atomically; first failure stops the batch, reports partial progress. Add `--reranker-manifest D:\ALIE\knowledge-lab\reranker.json` to enable reranking. Model identities, dimensions and score validity are checked; retrieval with missing indexed vectors cannot be called a successful semantic benchmark.

Edit `config/knowledge-evaluate.example.json` to contain actual operator-labelled relevant locators and choose `knowledge_search`, `hybrid_search`, `reranked_search` as appropriate. The evaluation runner reports precision@k, recall@k, reciprocal rank, nDCG and median latency (v0.13.1 adds precision@k) for each mode, with duplicate locators receiving no extra relevance credit. The included measured lexical smoke report covers six selected real ALIE modules, not a representative test corpus. Actual semantic/reranking scores are unavailable until real assets are installed and tested.

## 6. Action and memory integration

ZCode still owns tool authorization, orchestration and its own private context. The optional MCP v2 stdio adapter exposes only explicitly configured tools; local search is the default. The setup can run the MCP probe using a reviewed SDK wheel. Use `config/knowledge-zcode.example.json` as a template with actual absolute paths; configure installed ZCode using its version-specific settings. The MCP probe does initialization, list, search and citation round trip; it is not a live ZCode test. The current environment does not contain the SDK/dependencies. Keep remote access and web tools disabled until approved. Do not expose an unrestricted browser or personal browser session.

Managed agents retain their existing durable operation journal. `compact-review` (see `config/agent-compact-review.example.json`) checks labelled literal constraints against the exact current compression plan and the proposed source-linked summary. Fill the summary and source IDs from a real plan. This is a non-mutating quality aid, not semantic equivalence, token savings or automatic approval. Keep the human review and original archive. Evaluate actual full-model compression quality using representative long engineering tasks. No direct ZCode context rewriting is performed.

## 7. Production gates that remain open

Physical CUDA and llama-swap execution; actual Ornith and 35B fit/reasoning, WDDM/shared GPU accounting; Windows resource gate and parser containment; installed FastEmbed model quality and Windows vector extension; live MCP/ZCode sessions; actual SearXNG/public web; OS-level egress/parser sandbox and DLP; isolated browser automation; multilingual AST/dependencies; semantic compression quality; paired repository task evaluation; physical cancellation, installation/rollback and eight-hour soak. None are waived. The next action is a controlled desktop installation and lab qualification, not another speculative expansion. If the first run fails, preserve the stage summary, sanitized error and installer console output, not API keys. Do not run as administrator except where an official vendor installer requires elevation.
