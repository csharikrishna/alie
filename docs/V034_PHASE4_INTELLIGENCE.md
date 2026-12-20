# ALIE v0.3.4 — Phase 4 intelligence efficiency

**Scope:** local software checkpoint. Preserve prior hardware, resource admission, context-token, permission, ledger, source identity, archive integrity and independent qualification gates. No additional mandatory models or dependencies. No physical inference results in this release.

## Memory and context operations

Use the existing operator-owned JSON interface:

```powershell
python -B -m alie.agent_cli --db D:\ALIE\state\agent.db --command command.json
```

Use actual workflow/agent names and the current revision. Existing `recall` results and `selectable_ids` remain compatible. Archive integrity is still validated end to end. Recall hashes only surviving archived message IDs; selected-evidence reconstruction stops hashing individual messages after all requested originals are located, but continues verifying every archive/event pair. No new index, memory database or persistent cache.

### Preview a proposed evidence selection without modifying memory

```json
{"action":"context-preview","workflow":"w","agent":"a","revision":12,"ids":[]}
```

Supply up to six currently valid IDs from `recall`, or an empty array to preview clearing selected historical evidence. Requires READY state, completed dependencies and unanswered input, just like request assembly. Returns exact canonical JSON body bytes, message count, tool schema bytes, request hashes, candidate delta, context limit and output reserve. Current state is unchanged. `native_input_tokens: null` is intentional: bytes are not tokens. The gateway still uses native input-token accounting on every real inference request. A preview does not reserve memory, authorize activation, dispatch inference or guarantee that a request will fit; normal revision CAS, admission and native count checks remain mandatory. No system, governed constraint, tool schema or active transcript is silently removed.

### Propose zero-model extractive compaction

1. Obtain the current `compact-plan` (use `{"action":"compact-plan","workflow":"w","agent":"a","revision":12,"keep":1}`). It contains source identifiers and original data.
2. Choose one to 32 exact decoded excerpts from the plan. For example, replacing the placeholder source with the actual key returned by `compact-plan`:

```json
{"action":"compact-extractive","workflow":"w","agent":"a","revision":12,"keep":1,"selections":[{"source":"ACTUAL_SOURCE_ID","literal":"ACTUAL_LITERAL_IN_SOURCE"}]}
```

The command requires no lab key and no inference call. It verifies every chosen literal, labels it as an unverified historical excerpt, lists uncited sources as omissions, checks the existing provenance and size contracts and requires a smaller replacement than the archived-message byte count. It returns `approved: false`, `model_calls: 0`, exact archived and replacement byte counts, and the existing summary/source hash fields. It does not apply the proposal. Use `compact-review` with explicit preservation requirements and then `compact-apply` with `reviewed: true` only after reviewing semantic fidelity, omitted portions and unresolved constraints. Revision CAS and source hash verification remain in force. All originals are retained in the archive on application. This is intentionally lossy extractive memory, not an automatic substitute for reasoning or the existing LLM proposal path.

## Optional lexical-first retrieval

The default `adaptive_search` behavior, including `semantic: true`, is unchanged. For an explicitly configured, reviewed local semantic adapter, the operator may opt into the lexical-first policy:

```json
{"action":"tool","name":"adaptive_search","arguments":{"query":"cache invalidation","k":3,"budget":12000,"semantic":true,"lexical_first":true}}
```

Run through the existing knowledge CLI, providing the verified local embedding manifest, workspace and reviewed sqlite-vec extension path/hash. MCP `adaptive_search` also accepts the optional boolean `lexical_first` (defaults false). `lexical_first` requires explicit semantic authorization; the ordinary lexical-only `semantic:false` route remains unchanged.

Existing exact-symbol and relationship routing runs first. When the fallback stage is reached, lexical-first runs a lexical probe. It avoids a semantic worker only when distinct verified lexical results fill the requested evidence slots within the byte budget and at least one admitted lexical passage covers every query word. Otherwise it performs the existing hybrid search; no unqualified semantic assets or external services are activated. Route labels indicate `lexical_probe`, `knowledge_search` or `hybrid_search`, and `semantic_executed` reports the actual selected route. All final results still pass active snapshot and live-working-tree checks. This is a cheap deterministic policy, not a relevance-confidence score or a guarantee of abstention. The probe can add latency when semantic fallback is necessary. Keep it opt-in until measured with actual model assets and representative relevance labels.

`evaluate-retrieval` accepts the additional mode `adaptive_lexical_first`; it uses the same labelled evaluation and includes semantic call counts. Use the existing verified assets; it is not an automatic download. The fixture quality benchmark in this release is not sufficient to choose production routing thresholds.

## Embedding and research efficiency

Identical text within a single source/model passage batch is sent to the reviewed embedding adapter once. `computed_chunks` counts distinct inputs actually sent; `reused_chunks` includes intra-batch identical passages and previously stored same-lineage vectors. The sum equals `embedded_chunks`. Each chunk still has its own stored vector and citation; validation and transactional publication remain unchanged. No cross-workspace or unrelated model reuse, no new resident embedding/reranking model. Real FastEmbed floating-point parity and semantic quality require physical evaluation.

Research uses exact incremental JSON byte accounting rather than encoding the growing report repeatedly. Existing whole-record limits, authorization, URL/credential checks, quota, SSRF and parser policies remain. It does not broaden outbound queries or silently synthesize facts.

## Reproduce the software benchmark

On Linux, build the reviewed bundled sqlite-vec component in a **new** path (Windows requires a reviewed Windows extension; the bundled build recipe is Linux-only):

```bash
python -B -m alie.knowledge_native --repo . --out /tmp/alie-p4-vec/vec0.so --reviewed-source
python -B -m alie.phase4_bench --extension /tmp/alie-p4-vec/vec0.so --out /tmp/alie-p4-current.json --repeats 5
```

Use the same interpreter and extension for both releases. Copy `alie/phase4_bench.py` to a private external directory, set `PYTHONPATH` to the verified v0.3.3 extracted root and run that external script from the root. Then repeat against v0.3.4. Do not modify the verified baseline. Use different, new output paths; avoid concurrent tests or workloads during definitive timing comparisons. The script uses temporary databases, real SQLite archive digest validation and native sqlite-vec, fixed synthetic records and a deterministic mock embedding worker. It never downloads a model or accesses the network. Raw timings, CPU and Python allocation observations are in `audit/v034-bench-*.json`. Query quality numbers cover only the frozen toy fixture. No native model throughput, GPU memory, semantic equivalence or production approval is claimed.

## Freeze criteria

The measured, regression-verified interfaces are the Phase 4 checkpoint. Do not rewrite them without a demonstrated problem. Full Phase 4 acceptance is not yet established: actual native-token reduction, real-model compaction fidelity, general semantic/no-evidence retrieval quality, automatic prefix-cache reuse, representative autonomous coding/agent model-call benchmarks and live ZCode/MCP/physical behavior remain open. Do not turn the synthetic dense negative-case finding into an arbitrary real-model similarity threshold.
