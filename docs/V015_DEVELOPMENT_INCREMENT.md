# v0.15.0.dev1 development increment (not a production release)

The original v0.14.1 package remains the rollback source. This increment
extends the existing Python/SQLite architecture, with no new mandatory runtime
dependency, no resident service, and no change to native model lifecycle or
physical admission requirements.

## State recovery
Existing ledger, agent and knowledge databases must contain their complete
expected storage domain. A missing control row or knowledge identity is a
failure, not a request to construct new state. The new database path must be
nonexistent; an interrupted initialization may leave an empty file requiring
operator review. Older/incomplete schemas are refused rather than guessed.
A complete versioned migration framework is not implemented here.

Never delete or overwrite a damaged state file to get past this check.
Stop all processes, preserve the database and its sidecars, inspect the
failure, and restore to a separate reviewed path using the existing documented
snapshot procedure. An inference ledger is not restorable as an agent/knowledge
snapshot. See `RECOVERY.md` where present and `OPERATIONS_V0131.md`.

## Explicit worker-only workflow
The existing routine and complex dual-capable contracts are unchanged.
`routine-worker` and `complex-worker` are explicitly selected alternatives;
they never dispatch the architect, including for bounded diagnosis.
Generate reviewed worker-only ZCode agent files with the existing
`m4-export-agents` command, passing a bindings JSON containing only
`local-worker` with the exact observed provider binding. For example, the
binding string must come from the actual installed client, not this guide.
Pass `--kind complex-worker` to `alie m4-next` along with `--history`
pointing to the JSON handoff array. Do not pass `--architect-available` for
worker-only qualification. Handoff validation checks the chosen workflow's
model contract. A dual workflow still stops when a required architect is absent.
Worker planning/review is not proof of reasoning parity or autonomous execution.
Live ZCode/MCP operation remains unqualified.

## Retrieval evaluation
`alie.knowledge_eval.evaluate` accepts up to 256 labelled cases. An explicitly
empty `relevant_locators` list denotes a negative case with no evidence; ranking
metrics exclude negative cases, and `abstention_accuracy` is computed separately.
No positive cases produces null ranking metrics, not an invented perfect score.
The included fixture is an AST-derived exact-identifier and synthetic absence
smoke benchmark, not a representative multilingual or semantic evaluation.

## Installation and qualification
Existing `Install-ALIE.ps1`, `Start-ALIE.ps1` and desktop acceptance collectors
remain authoritative. `alie doctor --work <path>` now emits a structured blocked
hardware check on a supported probe exception; this is not an automatic
calibration workflow. Review the existing `INSTALL.md` before installing and
retain all hardware and security gates. Actual RTX 3060 measurements, Windows
installation, ZCode, live MCP, semantic embeddings and soak runs remain open.
