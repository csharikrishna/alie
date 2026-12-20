# ALIE v0.14.1 — Five-phase revalidation and reliability refinement

## Scope and decision

Local patch of the supplied v0.14 ZIP, no remote repository or active installation modified. First-party modules inventoried and execution paths reviewed. This is a controlled desktop qualification candidate, not a production-qualified or demonstrated plug-and-play release. No paid model API, new mandatory dependency, model substitution, or bypass of qualification gates. Upstream binary/source ownership remains unchanged.

## Reproduced failure classes and changes

| Phase | Failure witness | Change |
|---|---|---|
| 1 | ReleaseStore accepted symlink root and database, added selection table to agent storage, silently recreated missing selection record | Preserve absolute path before alias checks, check database and sidecars, enforce storage domain and selection state, reject aliased staging source, reject invalid selection digests |
| 2 | Recall matched protocol field names (`role`, `content`) with no matching message content | Rank actual message payload and tool name/arguments; preserve scoped archives, review and revision safeguards |
| 3 | A long definition spanning overlapping source chunks could occupy multiple symbol result slots | Deterministically select one slice per definition before applying result limit, preserving distinct definitions and source identity |
| 4 | Complete serialized research report could exceed 24 KB through locator metadata; credential-bearing provider URLs could appear in report and cache lookup | Bound complete canonical output (whole records, explicit result-budget stop), reject recognizable credential-bearing decoded URLs at provider, discovery and cache boundaries, do not echo rejected discovery URL |
| 5 | Malformed receipt caused exception; linked worker manifest accepted; dangling setup marker could be missed | Structured blocked diagnostic, check private environment and marker aliases, check installed manifest and setup paths |

Static filesystem checks assume a private operator-owned root; they do not eliminate concurrent hostile filesystem races. Credential matching is defense-in-depth, not comprehensive detection. The research cap controls the returned serialized report, not all worker output or strict overall wall-clock deadline. Existing PowerShell bootstrap performs operations before Python setup checks; its path handling and actual installer execution require native Windows validation.

## Full acceptance gates (all remain open)

| Phase | Locally exercised | Required evidence before full acceptance |
|---|---|---|
| 1 | Regression modules; state isolation, path checks, persistence, recovery and control plane fixtures | Native Windows job and filesystem semantics, WDDM process telemetry, fault/kill/restart tests, vulnerability scan, dependency lock and supply-chain evidence |
| 2 | Archived recall, governed memory, revision and dependency gates, compaction and operation uncertainty | Real 9B long-horizon coding and compression quality, token accounting, preserved facts and original evidence across restart |
| 3 | SQLite FTS5, AST, native sqlite-vec fixtures, incremental Git and evidence freshness | Held-out retrieval suite with real embedding/reranker assets; quality, latency and RAM; representative languages/documents; Windows parser containment |
| 4 | Local-first and bounded research, provider/worker fixtures, managed-tool journal | Live configured SearXNG/Trafilatura, MCP SDK and ZCode, outbound policy and OS isolation, citation-backed end-to-end coding task |
| 5 | Installer source and diagnostic contract, release selection, manifest verification | Clean native Windows installation and repeated setup, NVIDIA CUDA/llama-swap, measured worker budgets, actual model smoke and extended soak, safe stop/restart and user-facing workflow |

Do not enable architect model by default. The 35B model must independently demonstrate memory fit, sufficient throughput and safe eviction; combined nominal RAM and VRAM is not a usable unified allocation budget. Browser automation and parallel generation stay disabled. Continue using the existing controlled qualification guides and explicit operator approvals. The target hardware is absent in this Linux environment; the compiled vector fixture is not a Windows DLL or real embedding model.

## Qualification workflow

1. Extract into a new reviewed source directory; preserve original archive and private state snapshots. Verify release manifest using a trusted expected digest (the supplied digest is not a signature).
2. On the target Windows RTX 3060 host, run Minimal installation with reviewed upstream and toolchains; no model starts automatically. Capture install receipt and doctor full-hash output. Repeat installation to verify reuse and no corruption.
3. Run the documented controlled worker calibration and measure actual RAM, VRAM, commit, context and token throughput. Do not use guessed peaks. Launch with reviewed measured budgets; run smoke and sustained worker tests, then clean shutdown and recovery.
4. Enable knowledge first (lexical by default), then optional semantic model and research services only when reviewed assets are available. Verify scoped data, real semantic quality and live provider/MCP integration independently.
5. Demonstrate one representative coding task from repository ingestion through retrieval, reasoning, approved actions, tests, memory restart and evidence report. Extend to dual model only after independent qualification. Production readiness is not granted by regression counts.

## Verification evidence

See `v0141-original-witnesses.txt`, `v0141-fixed-witnesses.txt`, `v0141-native-vector.json` and `v0141-regression.txt` for actual execution evidence. Prior v0.14 native CPU and retrieval benchmarks are historical; no new model quality/performance or competitive superiority claim is made. No actual Windows PowerShell, model weights, live external search, ZCode or MCP SDK was executed for this patch.
