# v0.13 pre-deployment engineering pass

Base: actual v0.12.1 release source. Existing bundled core upstream inference source and native vector source remain unchanged. This is a lab candidate, not a certification of the 35B model or production deployment.

## Implemented work and evidence

- Shared cooperating native-host resource admission, OS-owned lock with crash release, predispatch busy rejection without quarantine, durable managed-agent busy handling. Existing inference watchdog remains the authority; idle model residency, external processes, different users/WSL and WDDM are outside this lock's guarantees. Actual cross-process lock tests executed on Linux; Windows code not executed.
- Explicit Git-tracked working-tree synchronization: real Git repository edit/delete/no-change, historical citation resolution, secret-pattern rejection, entire transaction rollback under quota. Not a background watcher or complete credential scanner.
- Real PDF, DOCX, XLSX and PPTX fixtures parsed with installed upstream parser libraries in worker processes. Office external relationships and excessive ZIP expansion rejected. Parser memory cap uses Linux RLIMIT_AS (tested parser path) or Windows Job Object (not executed). No OCR, complex layout fidelity or arbitrary-file sandbox.
- Optional CPU FastEmbed cross-encoder reranking and revision-pinned local model asset acquisition. Actual asset metadata verification and reuse/corruption tests use fixture metadata, not Hugging Face network. Embedding/reranking quality remains unmeasured; native sqlite-vec deterministic-vector tests use the previously compiled real extension. Retrieval metrics use manually labelled locators, with duplicate-credit suppression. Six selected actual ALIE source files gave recall@5/MRR@5/nDCG@5 of 1.0 on six exact-term queries; this is intentionally a small lexical smoke, not a competitive or semantic benchmark. Raw report included.
- Source-backed MCP v2 stdio probe implements initialize/list/search/read with structured results. The probe cannot run here: ModuleNotFoundError for SDK/dependencies. Setup can run it after reviewed wheel installation; actual ZCode execution remains unqualified.
- Non-mutating compression review catches literal constraints omitted from source-linked proposals and rejects stale plans. Test deliberately drops a constraint. Does not prove semantic truth or automatically authorize summary application.
- Consolidated desktop acceptance collects security, protocol/tool benchmark, optional dual switching, populated context and soak evidence with immutable instance identity. Actual TCP gateway and controlled model fixtures passed; no physical model benchmark or eight-hour soak was run. Each stage stores JSON, with interrupted state distinct from successful completion.
- Knowledge setup integrated into main installer with optional reviewed model revisions, parser dependencies and SDK wheel. PowerShell and target native toolchains not available; not executed here.

## Regression evidence and limitations

An initial heavily parallel independent-module run recorded one failure: the agent-memory subprocess startup timed out under contention. The same entire module passed on isolated rerun. Other module runs passed, with the pre-existing Windows-only skip. The subsequent focused final run includes knowledge, new cross-component checks and installer checks. Logs are included, including the initial timeout. There is no claim of one clean uninterrupted all-module runner invocation. The installer continues to run each module in a bounded separate process and blocks on failure. Actual Linux CPU inference evidence from earlier release is retained but full production model quality remains untested.

## Deliberately not enabled

No Playwright/browser tool was enabled without an OS sandbox, network policy and explicit permission control. No fake full-model benchmarks, unsafe memory defaults, arbitrary web auto-approval, unverified model activation or forced production status. The 35B remains a candidate. Live public Internet, actual ONNX models, MCP, Windows GPU, WDDM, ZCode and sustained real engineering must be qualified physically. See docs/DEPLOYMENT_V013.md for the shortest supported setup and acceptance sequence.
