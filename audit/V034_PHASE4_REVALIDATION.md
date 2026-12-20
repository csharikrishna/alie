# ALIE v0.3.4 — Phase 4 engineering revalidation

## Decision and scope

The verified Phase 4 implementation is the intelligence-efficiency checkpoint. No Phase 5 development was undertaken. Preserve v0.3.3 as the immutable baseline. Do not interpret a passing software suite as real-hardware or semantic-quality qualification. Full original Phase 4 acceptance remains partial; the verified interfaces may be frozen, but native-token savings, actual embedding/model parity, general no-evidence retrieval and complete autonomous engineering evaluation remain open. Prior-phase unresolved requirements remain explicitly open in their reports. No first-party license, external account, deployment, Git commit, hardware budget or automatic authorization was changed.

## Independent baseline

- Original ZIP SHA-256 verified with supplied checksum; all 516 declared files and exact clean inventory verified against the supplied manifest identity.
- Complete isolated original test run: 751 passed, 0 failed, 1 Windows-specific skip, 37 modules, exit 0 (`v034-baseline.txt`).
- Rebuilt bundled sqlite-vec at pinned commit `04d28bd21773981e2d266bbf6aa4efbd011eb4f6`, version `v0.1.10-alpha.4`; loaded native library in SQLite 3.46.1 and verified cosine self-distance 0.0. Native build receipt in `v034-native.json`.
- Original 37 test files byte-for-byte unchanged. Original upstream archives, root launchers, hardware and profiling modules unchanged. Shared agent and knowledge modules were deliberately extended; earlier read-transaction, streaming, durability and integrity contracts remain.
- Python 3.13.5, SQLite 3.46.1, Linux x86_64, 5 reported logical CPUs. No physical GTX 1650, RTX 3060, Windows PowerShell, native inference model, real FastEmbed assets, live ZCode or MCP client qualification. No model weights downloaded.

## Engineering issue register

| ID | Severity / kind | Finding and root cause | Applied correction and invariant | Evidence / residual risk |
|---|---|---|---|---|
| P4-01 | P1 efficiency | Every archived message received a SHA-256 identity before relevance ranking; full term sets retained unrelated words | Match query terms only, preserve stable rank/size filtering, hash surviving IDs; fixed-width placeholder for exact JSON size; all original archive/event hashes still checked | Hash-count witnesses, Unicode/exact ID/tool payload/oversized record tests, paired output digests. Full transcript remains scanned; worst-case time still linear in archive content. |
| P4-02 | P1 efficiency | Resolving selected historical references hashed every message even after all were found | Stop individual message hashing only after all required originals located; continue validating every archive/event and provenance byte budget | Early-selection witness and late archive corruption test; best-case individual hash count 1, worst case all. |
| P4-03 | P1 capability | No read-only comparison of selected historical evidence and resulting request | `context-preview` uses existing request builder, same state revision and dependency gate; report exact bytes/hash, no state mutation or native token estimate | Preview hash equals later assembled body; governed constraints intact. No actual token savings claimed. |
| P4-04 | P1 capability | Operator-selected literal preservation required constructing a proposal manually or using the model proposal | `compact-extractive`: validate labelled literal excerpts, list omissions, check provenance and byte reduction, require separate review/application | Zero model calls, stale/invented excerpt rejected, original archive and governed constraints preserved; not semantic-equivalent summarization. |
| P4-05 | P1 capability | Semantic opt-in routed natural queries directly to hybrid even when full lexical evidence sufficient | New optional `lexical_first` with strict distinct result/byte/query-word coverage gate; unchanged default and fallback behavior | Real SQLite/vec with deterministic worker fixture; explicit semantic authorization, budget test and evaluation counts. Real quality/latency not qualified; 0/4 negative abstention on fixture in both paths. |
| P4-06 | P1 efficiency | Repeated identical passages in new batch could generate duplicate vectors | Group exact text only within same source/model batch, one input per text; preserve each chunk ID and transactional validation; request-local source validation reuse for stored vectors | Exact stored BLOB digest parity, invalid vector rollback, native vec fixture. No cross-workspace/model reuse. Real FastEmbed numeric parity pending. |
| P4-07 | P2 efficiency | Growing research report serialized after each append | Compute original JSON size once and exact per-item size/comma increment; same whole-record budget and final reason reserve | Multibyte size/overflow, outbound authorization and existing SSRF/redirect/quota tests; unchanged report digest except random research ID excluded. |
| P4-08 | P2 efficiency | Agent advance loaded target twice and serialized unrelated transcripts for overview | One consistent read snapshot, verify target revision first, validate all remaining checkpoints/dependency references, return target suggestion without unrelated public context projections | Output hash parity for 16/64 agents; stale target rejected early, unrelated corruption still rejected; dispatch/compaction/tool approvals unchanged. |
| P4-09 | P3 efficiency | Inference intent hashed same canonical body twice | Calculate request hash once and reuse in operation and journal | Existing agent intent/replay and digest tests; native admission unchanged. |

## Measured paired results

Each comparison uses the identical external benchmark script, the verified original source, the final revised source, same interpreter and sqlite-vec extension, five repetitions plus a warm-up; allocation sampling performed separately by tracemalloc. Runs were sequential without the test suite running. The Linux environment is a shared host; timing is indicative and deterministic counters/output hashes are stronger evidence. SQLite archive fixture uses real archive/event validation with a fixed checkpoint; embedding compute is a deterministic stand-in, not actual neural computation. Research uses bounded local responses, no outbound network. Agent advice uses real SQLite databases and no model call. Raw data: `v034-bench-before.json`, `v034-bench-after.json`.

| Workload | v0.3.3 median ms | v0.3.4 median ms | Speedup | Traced peak KiB before → after | Output digest |
|---|---:|---:|---:|---:|---|
| Recall 100 | 4.592 | 2.653 | 1.73× | 185.78 → 185.72 | Match |
| Resolve early ref, 100 | 1.369 | 0.632 | 2.16× | 185.11 → 184.78 | Match |
| Recall 1,000 | 54.501 | 30.252 | 1.80× | 279.58 → 280.37 | Match |
| Resolve early ref, 1,000 | 19.824 | 5.750 | 3.45× | 273.49 → 273.43 | Match |
| Recall 10,000 | 528.912 | 293.687 | 1.80× | 334.51 → 343.50 | Match |
| Resolve early ref, 10,000 | 173.584 | 65.241 | 2.66× | 330.16 → 326.89 | Match |
| Research packing | 1.283 | 0.566 | 2.27× | 87.35 → 60.00 | Match |
| Advance 16 agents | 3.896 | 2.249 | 1.73× | 57.55 → 50.29 | Match |
| Advance 64 agents | 12.980 | 6.180 | 2.10× | 103.40 → 73.69 | Match |
| Duplicate embedding fixture | 16.010 | 17.648 | 0.91× | Not sampled | Match |

### Deterministic operation counts and complexity

- Top-8 recall of 10,000 historical messages: 10,000 → 8 individual ID hashes (99.92% fewer). Archive integrity hashes are **not** removed. Ranking still scans the content; old individual ID hashing O(n), new O(k) with bounded k≤8. Archive verification remains O(total archive bytes). Query matching retains O(query unique terms) rather than a set of all message words; case-folded string remains an O(message bytes) transient. Largest traced peak rose 2.69%; do not claim a RAM reduction for recall.
- Resolve a selected message in the first archived position: 10,000 → 1 individual ID hashes (99.99% fewer). Worst-case resolution still needs O(n) hashes and all archive bytes remain verified; O(selected provenance references) retained records.
- Research: 10 → 1 complete report serializations, 123,856 → 24,976 encoded bytes (79.83% reduction); traced peak 89,449 → 61,435 B (31.32% lower). Previous repeated cumulative serialization cost O(sum of prefix sizes), worst-case quadratic in equal-size appended items; new O(total accepted/attempted record bytes) and same bounded report. No change to actual search/fetch counts.
- Advance 64 agents: 65 → 64 full checkpoint validations; avoid unrelated transcript serialization and second target snapshot. Time remains O(V+E+checkpoint bytes) and retains O(V+E) small metadata plus one target checkpoint, not projected unrelated contexts. Traced peak 105,885 → 75,460 B (28.73% lower).
- Repeated-passage embedding fixture: 113 → 2 worker inputs (98.23% reduction); every stored chunk vector still published and full BLOB hash matched. Expected dictionary grouping O(n) average time, O(u) grouping for u distinct texts plus existing per-chunk mapping; actual publication O(n×d). Median index path 16.010 → 17.648 ms: 10.23% slower with nearly free mock compute. Do not infer neural-model time or memory savings from this timing. Actual inference savings require repeated passage inputs and verified real-adapter parity.

### Extractive proposal and context assembly evidence

The real disposable SQLite agent workflow contained 8,106 canonical archived-message bytes. A labelled literal proposal produced a 409-byte replacement (94.95% smaller by bytes), made zero model calls, left the checkpoint unchanged until explicitly applied, preserved operator-governed constraints and retained original history in the archive. Only one selected literal was retained in active summary; the reduction is intentionally lossy, not a comparable semantic summary or token measure. New context preview hashes match subsequent request assembly for the same reviewed evidence, with exact output reserve and mandatory native gateway admission. No claim of reduced native input tokens, task correctness, VRAM allocation or prompt-processing throughput.

### Retrieval quality and route cost (limited fixture)

Frozen 12-query labels (four exact-topic queries, four deliberately mapped paraphrases, four absent queries), 12 indexed documents, deterministic one-hot mock embeddings and actual sqlite-vec distance. At k=3:

| Mode | Embedding inputs | Recall / precision / MRR / nDCG (8 positives) | Negative abstention (4) | Median query ms |
|---|---:|---|---:|---:|
| v0.3.3 semantic requested | 12 | 1.0 / 1.0 / 1.0 / 1.0 | 0/4 | 3.473 |
| v0.3.4 default semantic requested | 12 | 1.0 / 1.0 / 1.0 / 1.0 | 0/4 | 3.820 |
| v0.3.4 opt-in lexical-first | 8 | 1.0 / 1.0 / 1.0 / 1.0 | 0/4 | 5.279 |

Labels digest identical. All ordered returned locators identical across the tested policies. Lexical-first skipped four embedding calls (33.33% fewer); lexical probe adds overhead on fallback, slower for the cheap worker fixture. Both policies returned candidates for every absent query, exposing the inherited dense-retrieval no-evidence limitation. This is not broad semantic accuracy and must not justify an arbitrary real-model distance threshold. Keep new policy opt-in. Evaluate actual reviewed FastEmbed vectors and representative labels including hard negatives before using as default. No new resident reranker or embedding model, no unsafe cross-query generated-answer cache.

## Hostile review and acceptance

| Requirement | Status | Evidence / outstanding limitation |
|---|---|---|
| 4.1 Selective historical memory recall, provenance and lifecycle | Implemented / regression verified | Stable ranking and IDs, all archive checks; no automatic semantic consolidation or complete indexed provenance engine |
| 4.2 Native-token and context efficiency | Partial | Exact byte preview and reviewed zero-model extractive path; native count remains mandatory; native token reduction and verified prefix cache reuse pending |
| 4.3 Adaptive RAG and citations | Implemented opt-in / fixture verified | Real SQLite/vec, frozen toy labels; negative abstention fails; general quality and live model parity pending |
| 4.4 Embedding/reranker efficiency | Partial | Exact same-batch dedup and existing CPU adapter and lineage reuse; no real model substitution or real embedding compute measurement |
| 4.5 Research efficiency | Implemented / fixture verified | Exact whole-record packing; existing network authorization, SSRF/redirect/parser and quota unchanged; broader semantic synthesis not evaluated |
| 4.6 Agent orchestration | Partial | Single-snapshot advance and zero-model operator extraction; actual autonomous task completion, escalation and model-call savings not measured |
| 4.7 Inference request efficiency | Partial | Duplicate intent hashing removed; native tokenizer, single-generation gate, cancellation and uncertain replay unchanged; native prefix reuse/batching not activated |
| Prior Phase 1 / 2 | Preserved checkpoints | No profiler, hardware, native model, context tier, WDDM, resource admission or root launcher changes |
| Prior Phase 3 | Preserved contracts | Shared agent/knowledge modules intentionally extended; existing transaction, streaming, index integrity, resource lock and schema checks remain |
| Phase 5 | Not started | Revalidate actual workload performance and physical qualification in subsequent dedicated phase |

Freeze only the verified Phase 4 implementation. Remaining work must be evidence-driven: actual native token counts and task-quality comparisons on physical hardware, representative memory/retrieval relevance including no-evidence cases, actual embedding compute and parity, safe native prefix accounting, live ZCode/MCP and complete autonomous engineering workloads. No new paid APIs, mandatory dependencies, inference engines, databases or services. No physical hardware/Windows claims or full program acceptance.

## Final regression and release evidence

Fresh isolated integrated execution of the final code: **769 passed, zero failures, 1 platform-specific skip, 38 modules, exit 0** (`v034-final-regression.txt`). All 18 new cases passed; the same tests against the prior source exposed 11 failing defect/missing-capability witnesses and seven already-passing invariants. The first integrated run also passed; since two refinements landed during that run, the entire suite was repeated from module one on the final code. See `v034-initial-integrated.txt`, `v034-focused.txt`, `v034-witness-before.txt` and `v034-source-preservation.json`. No original tests modified.
