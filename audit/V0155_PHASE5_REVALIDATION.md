# ALIE v0.15.0.dev5 — Phase 5 revalidation

Status: unqualified development increment. Original input was
`ALIE_v0.15.0-dev4_Phase4_Revalidation.zip`; all 351 manifest-listed files were
verified before modification. No upstream archive changes, new mandatory
runtime dependencies, persistent services or database schema changes. All 24
existing test files were preserved byte-for-byte. The source archive does not
contain model weights or compiled runtime binaries.

## Reproduction and issue register

The operational witness suite run against the original source produced 16 failed,
1 passed and 1 deselected (the new verify-release command was excluded). The
qualification witness suite produced 3 failed and 2 passed. Of these 19 failures,
17 are defect witnesses and 2 are missing capability witnesses. The corrected
23 cases passed. Severity is a local engineering assessment, not a vulnerability
certification. Each numbered witness corresponds to a named test in
`tests/test_phase5_revalidation.py` or `tests/test_phase5_qualification.py`.

| ID | Priority | Root cause and witness | Correction |
|---|---|---|---|
| O01 | P1 | backup accepted missing one of multiple chunks | Shared complete logical index audit |
| O02 | P1 | backup accepted inconsistent lexical rows | Shared active FTS inventory audit |
| O03 | P1 | backup accepted zero-normalized vector | Shared vector audit |
| O04 | P1 | backup enumerated only existing checkpoints, missing orphan events | Check orphan event/archive ownership |
| O05 | P1 | release-status initialized absent store | Open existing state for non-stage CLI operations |
| O06 | P1 | SQLite connect recreated missing selection DB | Existing-file mode and explicit creation |
| O07 | P1 | missing selection DB with staged content reset state | Refuse orphan release contents |
| O08 | P1 | core archive path accepted symlink | Validate ancestor chain before read |
| O09 | P1 | runtime binary staging accepted linked input | Validate ancestor chain before hashing or copying |
| O10 | P1 | build resume could write through linked build root | Validate build workspace path before mkdir |
| O11 | P1 | size-only doctor accepted empty runtime groups | Require nonempty groups, valid hashes, positive sizes, unique paths |
| O12 | P1 | source import accepted linked archive | Validate archive/destination paths before extraction |
| O13 | P1 | tree inventory accepted linked ancestors | Validate entire path before traversal |
| O14 | P1 | doctor missed extra DLL | Exact expected executable and runtime binary inventory |
| O15 | P1 | doctor accepted receipt claiming approval | Validate schema and both unqualified flags |
| O16 | P1 | stage proceeded after lost release state | Validate selection before staging |
| O17 | P2 | invalid direct collector arguments could create output dir | Validate port, mode and supported duration before side effects |
| C01 | P1 | worker-only profile had no independent release-review schema | Schema 2, explicit worker/dual profile, only irrelevant architect gates excluded |
| C02 | P2 | collector rejected extended 24h duration despite underlying soak support | Accept 86400 seconds |

Additional cases verify that linked destination ancestors are rejected, the new
`verify-release` CLI validates the manifest without creating release state, and
worker-only review cannot omit other gates or accept the wrong model sequence.
The worker acceptance fixture intentionally exercises the record schema using
synthetic evidence, including the physical environment field; it is **not** a
measurement or proof of physical eligibility. The assessor always requires
independent operator review and never grants production or runtime authority.

### Design decisions

- Reuse `knowledge_integrity.verify_index_connection` rather than create another
  validation implementation. It operates on the caller's connection and does
  not open another database. Both source and staged copies are checked. This is
  stricter and may cost more CPU/IO; no general backup speedup is claimed.
- Preserve native SQLite VACUUM INTO, no-overwrite publication, exact hash-bound
  restore and no restoration of active inference leases. A restored snapshot
  may have a different file hash because SQLite produces a new snapshot.
- Existing-release connections use SQLite mode=ro/rw rather than create-on-open.
  Release store initialization is explicit on staging. Selection remains offline
  compare-and-swap; this does not update a running installation.
- Installation doctor remains size-only by default; full-hashes explicitly
  enables full artifact hashing and GGUF verification. Both modes remain
  non-authorizing. Receipt/artifact checks do not authenticate a publisher.
- All new review logic is deterministic; no model inference, automatic remote
  execution, additional paid API, or resident service was added.
- No PowerShell scripts changed: native Windows/PowerShell execution was not
  available. Bootstrap path/ACL checks and cross-entry-point lock coverage
  still need Windows review and testing. The Python static path checks assume
  a private operator-owned directory, not a malicious concurrent local writer.

## Executed verification

- Fresh baseline 24-module isolated run: 497 passed, one Windows-specific skip.
- Native sqlite-vec library from dev3 was verified by SHA-256 and exercised in
  the Linux regression run. It is not redistributed as a Windows binary.
- Initial operational focused suite: 76 passed.
- Final focused suite after worker-profile and 24-hour changes: 51 passed.
- Final complete isolated regression: 520 passed, one Windows-specific skip, 26 modules, exit 0. See `v0155-regression-final.txt`.
- `v0155-operations-smoke.txt`: actual core restoration (4895 llama.cpp and 1162
  llama-swap files), tree-hash verification and repeat verification; actual
  historical dev3/dev4 release staging, compare-and-swap selection, rollback and
  reselection; real CLI backup, hash-checked restoration and retrieval; missing
  installation doctor without creation. An initial staging attempt using a
  previously modified temporary dev3 directory was correctly rejected; rerun
  with a clean extracted archive succeeded. The smoke test runner is saved as
  text and accepts the two clean extracted historical release directories.

These observations establish tested offline operational behavior, not successful
Windows installation, native CUDA performance or full system qualification.

## Phase-by-phase acceptance matrix

| Phase | Revalidated areas | Classification | Outstanding full acceptance |
|---|---|---|---|
| 1 Foundation/security/reliability | ledger, resource admission, request/protocol contracts, path and release boundaries, recovery, fault tests | Linux software regression / controlled fixtures | WDDM/shared memory, full migrations, Windows containment, OS sandbox, supply chain SBOM/vulnerability audit |
| 2 Memory/context/reasoning | existing agent checkpoints, revision history, recall, governance, recovery, worker workflow, backup integrity | SQLite actual / inference fixtures | semantic consolidation/deduplication, contradiction analysis, dynamic native-token assembly, real reasoning and ZCode |
| 3 RAG and repository | existing FTS5, native sqlite-vec with fixture vectors, source versions, syntax, document extraction, integrity and backup | actual components / controlled fixtures | multilingual parsing, branch/sync, semantic models and retrieval quality, OCR, document sandbox, large corpus |
| 4 Research/MCP/action | local HTTP, tool preflight/approval, quota/cache, URL/response policy, concurrent coordination and recovery | actual local HTTP/SQLite, provider and MCP fixtures | live public acquisition, SearXNG/Trafilatura, MCP/ZCode, multi-provider/refinement/synthesis, OS network isolation, autonomous task quality |
| 5 Operations | installer contract fixtures, source restoration, artifacts, read-only doctor, backup/restore, release staging/rollback, qualification schemas | actual offline operations / controlled Windows and qualification fixtures | clean Windows setup, model downloads/CUDA, WDDM/calibration, full lifecycle CLI and actual installed upgrade/rollback, signed provenance, 20 physical restart cycles, 8/24h soak, end-to-end tasks |

No phase has full acceptance. Previous benchmark evidence is retained unchanged;
no new memory, RAG quality or inference-speed benchmark was run for this
operational increment. The cross-phase regression is not a substitute for
semantic or hardware evaluation.

## Remaining high-priority risks / work

P0: target-machine installation, actual worker-model inference, WDDM and measured
resource calibration, Windows containment, live ZCode/MCP and long-running coding
workloads. P1: unified safe service lifecycle, explicit migration framework,
installed upgrade/rollback qualification, bootstrap path/ACL and lock review,
complete dependency provenance and scanning, semantic/multilingual intelligence.
Worker-only qualification can now be evaluated separately; experimental architect
remains optional. The new 24-hour option is not a completed 24-hour run.

See `docs/PHASE5_OPERATIONS.md` for commands and restrictions. The package is a
controlled qualification candidate, not plug-and-play production approval.
