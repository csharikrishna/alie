# Changes

## Unreleased — DX, Architecture & Documentation Overhaul
- **Unified Edge CLI (`alie-edge` / `scripts/edge/alie.ps1`):** Added `alie/edge/cli.py` with `install`, `doctor`, `setup`, `start`, `stop`, `restart`, `status`/`health`, `logs`, `test`, and `update` subcommands (preserving pure-PowerShell `start client` for thin laptops).
- **Edge modularization:** Split oversized `alie/edge/app.py` into cohesive single-responsibility modules (`metrics.py`, `http_helpers.py`, `routes_chat.py`, `routes_research.py`, `routes_memory.py`) with zero behavior changes.
- **Core & script hygiene:** Added public `extract_clean_user_query` alias in `alie/zcode_compat.py`; aligned root `Start-ALIE.ps1` parameter forwarding; added `scripts/edge/_Common.ps1` and auth/exit-code support to `Test-ALIE-EdgeHealth.ps1`; removed hardcoded user/machine defaults from Edge PowerShell scripts.
- **Documentation overhaul:** Added `docs/INDEX.md`, `docs/TROUBLESHOOTING.md`, `docs/alie_edge/MODULE_GUIDE.md`, `benchmarks/README.md`, package-level READMEs, and `tests/test_docs_links.py`; expanded `README.md`, `docs/ARCHITECTURE.md`, `docs/API_REFERENCE.md`, `docs/CONFIGURATION.md`, and `docs/CONTRIBUTING.md`; fixed 18 broken relative links in archived v0.5–v0.7 READMEs.

## ALIE Edge — Runtime Efficiency & Performance (PR #8)
- Added strict six-tool profile (`strict_core_tools`) and opt-in tool description compaction (`compact_tool_descriptions`) with `last_context` token-cost reporting in `/status` and `/metrics`.
- Added read-only Ollama `num_ctx` verification (`--check-ollama-ctx`) and explicit opt-in alias creation (`--fix-ollama-ctx`).
- Added Wikipedia MediaWiki plaintext extract fallback, Google News `redirect_blocked` breaker handling, and `performance.py` / `research_benchmark.py` synthetic benchmarks. See [docs/alie_edge/RUNTIME_EFFICIENCY.md](./alie_edge/RUNTIME_EFFICIENCY.md) and [docs/alie_edge/PERFORMANCE_RUNTIME.md](./alie_edge/PERFORMANCE_RUNTIME.md).

## ALIE Edge — Workstation, Rehearsal, Remote & Live Research
- Introduced `alie/edge/` zero-extra-VRAM OpenAI-compatible gateway for OpenCode Web v1 + external Ollama / single-slot `llama.cpp` on GTX 1650 (4 GB VRAM) and RTX 3060 (12 GB VRAM).
- Added single-flight `ResourceGovernor`, scoped SQLite FTS5 `ProjectMemoryStore`, opt-in pinned-HTTPS `AdaptiveWebRAG` / `ParallelResearch`, `/dashboard`, `alie.edge.setup`, `alie.edge.rehearsal`, and private RTX host + thin laptop DPAPI launchers. See [docs/INDEX.md](./INDEX.md).

## v0.4.2 — Final Pre-Hardware Testing Checkpoint
- Integrated ZCode compatibility (`-ClientCompat zcode`) into the single authenticated loopback gateway, reviewed UltraLight (SM75) and RTX 3060 (SM86) managed GPU paths, and explicit oversized-request rejection. See [docs/V042_HARDWARE_HANDOFF.md](./V042_HARDWARE_HANDOFF.md) and `audit/V041_FINALIZATION.md`.

## v0.3.5 — Phase 5 Software Performance Qualification
- Frozen software performance changes from v0.3.1–v0.3.4, paired software comparisons, and managed-runtime resource evidence. See [docs/V035_PHASE5_QUALIFICATION.md](./V035_PHASE5_QUALIFICATION.md).

## v0.3.4 — Phase 4 Intelligence Efficiency
- Deferred archived-message hashing, exact context previews, operator-selected zero-model extraction, opt-in lexical-first retrieval, same-batch embedding reuse, and incremental research packing. See [docs/V034_PHASE4_INTELLIGENCE.md](./V034_PHASE4_INTELLIGENCE.md).

## v0.3.3 — Phase 3 Backend Efficiency
- Read snapshots, dependency projection, lazy tool-schema imports, streaming index/vector verification, and coordinated standalone indexing. See [docs/V033_PHASE3_EFFICIENCY.md](./V033_PHASE3_EFFICIENCY.md).

## v0.3.2 — Phase 2 Hardware / VRAM Checkpoint
- Experimental SM75 GTX 1650 worker path, short-context defaults, optional tensor inventory, reviewed context advisor, bounded tuning, and pressure-triggered eviction. See [docs/V032_PHASE2_HARDWARE.md](./V032_PHASE2_HARDWARE.md).

## v0.3.1 — Phase 1 Computational Profiling
- Diagnostic-only managed-controller profiling, process/global GPU stats separation, bounded Windows counter batches, and commit diagnostics. See [docs/V031_PHASE1_PROFILING.md](./V031_PHASE1_PROFILING.md).

## v0.3.0 — Experimental Low-VRAM & Performance Checkpoint
- Explicit UltraLight SM75 support, diagnostic resource sampling, GGUF KV estimates, and measured software hot-path improvements. See [docs/V030_PERFORMANCE.md](./V030_PERFORMANCE.md).

## v0.2.0 — Hardware Qualification Source Handoff
- Strict qualification evidence sealing, native-accounting checks, frozen reasoning benchmark, and bounded worker restart qualification. See [docs/V020_HARDWARE_TESTING.md](./V020_HARDWARE_TESTING.md).

## v0.16.0.dev5 — Phase 3/4 Operational Resilience & Security
- Controlled detached lab startup/restart, reversible runtime retirement, reviewed-profile recovery, strict clean-release verification, and Linux parser syscall restrictions. See [docs/V0165_PHASE34_OPERATIONS.md](./V0165_PHASE34_OPERATIONS.md).

## v0.16.0.dev4 — Phase 2/3 Deployment & Recovery
- Software-tested installation publication recovery, reviewed native bundle transfer, and offline migrations/recovery. See [docs/V0164_PHASE23_OPERATIONS.md](./V0164_PHASE23_OPERATIONS.md).

## v0.16.0.dev3
Phase 1/2 refinement: per-native-component installation checkpoints, fail-closed receipt recovery, verified artifact reuse, staged model acquisition, prepared offline Windows launcher, separate optional setup, reviewed tuning-profile startup, bounded serialized calibration observations. No new mandatory dependencies or database migrations. See `audit/V0163_PHASE12_REVALIDATION.md`. Windows bootstrap and GPU execution are unqualified.

## v0.15.0.dev4
Phase 4 revalidation: nested URL credential checks, raw redirect and media validation, parent worker response validation, canonical discovery trust/deduplication, structured research failures, preflight before managed web intent, existing-DB requirements and safe export paths. No new dependencies or schema changes. See `audit/V0154_PHASE4_REVALIDATION.md`.

## v0.15.0.dev3
Phase 3 revalidation: fail-closed source and lexical index checks, exact AST spans, evidence array budget and deduplication, consistent active-version assembly, strict identifier retrieval, multi-version embedding reuse, conservative configuration ingestion, document content checks and explicit read-only index audit. No mandatory dependencies or database schema changes. See `audit/V0153_PHASE3_REVALIDATION.md`.

## v0.15.0.dev2
Phase 2 revalidation: checkpoint continuity and orphan-history checks, archive validation before compaction, full output reservation enforcement, stale/missing-usage compaction rejection, command-path validation, exact identifier abstention, single-pass provenance resolution, budget-fit recall hints, reviewed retirement, lifecycle inventory and explicit output-budget reduction. No mandatory dependencies, services or model changes. Real-model semantic memory and hardware qualification remain open. See `audit/V0152_PHASE2_REVALIDATION.md`.

## v0.14.1
Release-state database isolation and static path checks; reject missing selection state rather than recreate it; recall ranks actual message payload rather than protocol keys; symbol lookup no longer counts overlapping slices as separate definitions; full serialized research report cap and credential-bearing URL rejection before discovery/cache; installed manifest and setup marker path checks, malformed receipt diagnostics. No mandatory dependency or new model. Native Windows qualification remains open. See `audit/V0141_REVALIDATION.md`.

## v0.14.0
Six reproduced security/integrity fixes, native SQLite snapshot/restore, reviewed private memory categories and governed constraints, archived selective recall, adaptive retrieval and bounded Python syntax relations, optional live Git evidence validation, exact embedding reuse, bounded local-first research/cache, read-only installation doctor and thin Windows profile wrappers. No physical qualification promotion. See `audit/V014_ENGINEERING_REPORT.md` for scope and limitations. Earlier release evidence is retained under `audit/` and `docs/`.
