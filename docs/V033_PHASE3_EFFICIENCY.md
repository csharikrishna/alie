# ALIE v0.3.3 — Phase 3 backend efficiency

This is a controlled software checkpoint, not physical or production acceptance. Keep v0.3.2 separately; use a fresh installation directory when testing the previous hardware guide. No changes to model selection, memory budgets, inference runtime, GPU builds, qualification policy or Windows launcher flags are introduced in this increment. See `V032_PHASE2_HARDWARE.md` for existing GTX 1650 startup requirements and `V031_PHASE1_PROFILING.md` for measurement commands.

## Reproduce measurements

From the extracted, reviewed source root with the existing pinned Python test dependencies installed, use a new output path outside the source tree. The benchmark creates disposable SQLite databases and Git working trees. Git is required for the repository case. On Windows the existing cooperating resource lock and memory checks apply; stop actual inference first. No downloads, real model, user data, or network services are required (the gateway benchmark uses loopback fixtures only).

```powershell
python -B -m alie.phase3_bench --out D:\Evidence\phase3.json --repeats 5
python -B -m alie.phase3_bench --out D:\Evidence\vectors.json --repeats 7 --vector-only
python -B -m alie.phase3_gateway_bench --out D:\Evidence\gateway.json --count 30
python -B -m alie.cli profile-software --out D:\Evidence\profile.json
python -B -m alie.cli disk-usage --path D:\ALIE-030-light
```

For a baseline comparison, copy the reviewed `alie/phase3_bench.py` and `alie/phase3_gateway_bench.py` scripts to an external directory (not into the clean baseline). Change to the independently verified v0.3.2 extracted root, set `PYTHONPATH` to that root, and invoke each external script using the same interpreter and input options. Unset `PYTHONPATH` afterward. Run both releases sequentially under equivalent CPU/load conditions; do not use timings as hard CI gates. The vector-only benchmark hashes the full BLOB for each returned vector; SQLite change counts and `PRAGMA data_version` are checked separately from the timed runs. The process I/O delta is OS accounting, not a disk-hardware write measurement. The gateway benchmark includes test-harness dependencies; no native model is involved.

## Behavior and resource ownership

- Existing `AgentStore` mutation methods still use `BEGIN IMMEDIATE`, FULL synchronous durability and the existing revision CAS. `read()` opens `mode=ro`, `query_only=ON`, and one consistent transaction. Reads may coexist with a reserved writer, but cannot promise no lock contention during an exclusive commit. Read-only CLI actions now require an existing DB and never initialize a new checkpoint store; `create` remains the initializer. No live schema migration was added.
- Workflow overview verifies each full checkpoint exactly once in the same transaction, retaining status and bounded response/dependency projections only. No cross-request cache or permission change. A missing or corrupt dependency still fails.
- Native Windows `coordinated_memory()` acquires the existing OS resource lock, checks RAM and commit reserves, and releases the lock on all exits. Standalone ingestion, embedding publication and explicit logical index audit use it. Repository sync already owns that lock; its internal transaction does not acquire it again. Child parser/embedding/research workers keep their existing ownership; the parent only locks its standalone DB work after the worker exits. A busy gate fails closed; do not automatically replay a managed tool call with uncertain effects. This remains a cooperating Windows lock, not a system-wide scheduler or sandbox. Linux uses the existing uncoordinated development contract unless fixture-injected locks are used.
- Tool-schema validation is lazy: text-only operation does not load `jsonschema`, but first tool validation pays import latency and the library normally remains resident. All schema/argument checks remain; tool-first workloads may see little memory reduction. No extra background warmup.
- `add_vectors()` validates each vector and streams normalized BLOBs through a single transaction. Exact BLOB equality plus dimension equality is the only write-skip condition; a late invalid vector rolls back previous writes in the batch. No approximate vector comparison, no persistent cache, no index identity substitution.
- Repository sync retains the bounded new input snapshot, but the old active inventory contains metadata only. Unchanged sources still compare exact stored raw/extracted bytes, identity/hash and chunk/lexical inventory. An extra per-source old-body query is the trade-off for releasing old payloads. This does not optimize the whole FTS access pattern.

## Existing index migration (optional, operator reviewed)

The existing migration from schema 0 to 1 adds `agent_revision_unique` on `(workflow,agent,revision)`. Actual `EXPLAIN QUERY PLAN` confirms this can eliminate the temporary revision sort. No automatic migration or activation is performed by v0.3.3. Back up and quiesce writers first. Example with separate output path:

```powershell
python -B -m alie.cli migrate-copy --source D:\ALIE\state\agent.db --destination D:\Evidence\agent-v1.db --domain agent --offline-reviewed
```

Review the migration receipt and verify the detached copy before any manual activation. Existing schema 0 stays supported. The migration command does not mutate the source.

## Remaining scope

The detailed audit records what is measured and not measured. Phase 3's implemented contracts are stable in software; complete target-platform lock and memory behavior, sustained real native inference, all-query SQLite optimization, installed-storage retention policies, comprehensive cache hit-rate accounting, and whole-platform scheduling remain outstanding. No physical VRAM, RAM or throughput claim is made from this release. Phase 4 work on retrieval routing, native-token context and inference-call efficiency is not started here.
