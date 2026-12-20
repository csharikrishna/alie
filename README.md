# ALIE — Adaptive Local Inference Engine & ALIE Edge

Local-only, resource-aware agentic AI infrastructure for consumer GPUs.

## ALIE Edge (GTX 1650 / OpenCode Web + Ollama)

**Recommended daily-driver path:** use the external Ollama gateway, not the legacy managed-runtime installer. This Git checkout does not include the pinned `upstream-core.zip`; managed runtime installation/release verification requires the complete historical package. Edge does not require it.

**Live research:** [fast parallel Web-RAG and OpenCode Web activity panel](docs/alie_edge/LIVE_RESEARCH.md).

**First local acceptance:** [same-machine split-workstation rehearsal](docs/alie_edge/SAME_MACHINE_REHEARSAL.md) runs a separate, authenticated Edge + OpenCode Web lab on the existing GPU without overwriting your daily profile.

**New workstation quickstart:** [adaptive workstation setup, benchmarks and evaluation](docs/alie_edge/WORKSTATION.md). The setup CLI supports configured Ollama and verified single-slot llama.cpp runtimes and generates an isolated profile without overwriting your existing workspace. Use `python -m alie.edge.setup --help`, `python -m alie.edge.benchmark --help` and the read-only `/dashboard`.

**ALIE Edge** (`alie/edge/`) is a lightweight, zero-extra-VRAM OpenAI-compatible gateway designed to sit between **OpenCode Web** (`127.0.0.1:4096`) and **Ollama** (`127.0.0.1:11434/v1`, `qwen3.5-4b-salieri:q4_k_m`, `16k-q8` profile) on Windows 11 GTX 1650 (4 GB VRAM).

- **Start here:** [Architecture](docs/alie_edge/ARCHITECTURE.md) | [Deployment & Rollback](docs/alie_edge/DEPLOYMENT.md) | [Private RTX Host + Thin Laptop](docs/alie_edge/REMOTE_WORKSTATION.md) | [ADRs](docs/alie_edge/ARCHITECTURE_DECISIONS.md) | [Reuse Map](docs/alie_edge/REUSE_MAP.md) | [Test Report](docs/alie_edge/TEST_REPORT.md) | [Known Limitations](docs/alie_edge/KNOWN_LIMITATIONS.md)
- **Key components:**
  - `alie/edge/` — external inference gateway (`config.py`, `proxy.py`, `app.py`, `governor.py`, `router.py`, `webrag.py`, `memory.py`, `__main__.py`).
  - `alie/edge/rehearsal.py` + `rehearsal_checks.py` — isolated local client/server acceptance and native metrics.
  - `config/alie_edge.example.yaml` & `config/opencode_profiles/` — OpenCode V1 Profiles A/B/C/D (direct online/offline, Edge online/offline).
  - `scripts/edge/` — native Windows scripts (`Start-ALIE-Edge.ps1`, `Stop-ALIE-Edge.ps1`, `Test-ALIE-EdgeHealth.ps1`, `Switch-OpenCodeProfile.ps1`).
  - `tests/test_edge_*.py` — mocked unit & integration tests, including new request-dataflow regression witnesses. See the [current review](docs/alie_edge/DATAFLOW_REVIEW.md).
- **Quick commands (PowerShell):**
  ```powershell
  # If using a fresh checkout, prepare a dedicated Python environment first
  python -m venv .venv
  .\.venv\Scripts\python.exe -m pip install -c config\python-constraints.txt -e ".[test,windows]"

  # 1. Start Ollama with the verified 16k-q8 profile
  .\qwen35-salieri-bench\start-ollama-salieri.ps1 -Profile 16k-q8

  # 2. Start ALIE Edge (offline or online)
  .\scripts\edge\Start-ALIE-Edge.ps1 -Profile offline -Port 8000 -PythonExe ".\.venv\Scripts\python.exe"

  # 3. Verify health & stop cleanly
  .\scripts\edge\Test-ALIE-EdgeHealth.ps1
  .\scripts\edge\Stop-ALIE-Edge.ps1
  ```

---

# ALIE v0.4.2 — Final pre-hardware testing checkpoint

**Controlled local lab only; not production-qualified.** Start with [the GTX 1650 handoff](docs/V042_HARDWARE_HANDOFF.md), [the v0.4.x user guide](docs/V040_USER_GUIDE.md), [RTX 3060 migration](docs/RTX3060_MIGRATION.md) and [finalization audit](audit/V041_FINALIZATION.md).

- Reviewed managed GPU paths: UltraLight (SM75 / GTX 1650 class, pinned 1.5B worker) and original RTX 3060 (SM86, pinned 9B worker). Other capability tiers and CPU-only recipes are advisory, not managed-runtime support.
- ZCode compatibility is integrated into the single authenticated loopback gateway. Select `-ClientCompat zcode` at worker startup. Client tool execution and approval remain external. Oversized requests fail explicitly by default; unsupported authoritative schema constructs are refused rather than silently weakened.
- Installation and calibration reuse verified artifacts, require reviewed budgets, and do not authorize hardware automatically. Backups and source-package rollback are not transactional installed-runtime upgrade.
- The source regression suite is green in the Linux review environment. Revalidate Windows installation, physical inference, live client interaction and sustained resource usage on the target hardware.

Historical release documentation follows below.

# ALIE v0.3.5 — Phase 5 software performance qualification checkpoint

Start with [the consolidated qualification guide](docs/V035_PHASE5_QUALIFICATION.md) and [the engineering acceptance report](audit/V035_PHASE5_REVALIDATION.md). This checkpoint freezes the verified software-side performance changes from v0.3.1–v0.3.4. It adds independently reviewed paired software comparisons and managed-runtime resource evidence alongside the existing desktop collector. One measured short-message ranking hot path is refined without changing memory relevance, provenance, hardware admission, model or retrieval policy. The GTX 1650 path is experimental; physical Windows and GPU qualification, full original program acceptance and production approval remain pending. Historical documentation follows.

# ALIE v0.3.4 — Phase 4 intelligence efficiency checkpoint

See [Phase 4 intelligence guide](docs/V034_PHASE4_INTELLIGENCE.md) and [engineering revalidation](audit/V034_PHASE4_REVALIDATION.md). Deferred archived-message hashing, exact context previews, operator-selected zero-model extraction, opt-in lexical-first retrieval, same-batch embedding reuse and incremental research packing. Existing native context admission, security and hardware qualification gates remain mandatory. No physical inference or full Phase 4 acceptance is claimed. Historical documentation follows.

# ALIE v0.3.3 — Phase 3 backend efficiency checkpoint

See [Phase 3 efficiency guide](docs/V033_PHASE3_EFFICIENCY.md) and [engineering revalidation](audit/V033_PHASE3_REVALIDATION.md). Read snapshots, dependency projection, lazy tool-schema imports, streaming index and vector verification, and coordinated standalone indexing. Hardware and qualification gates remain unchanged.

# ALIE v0.3.2 — Phase 2 hardware/VRAM checkpoint

See [Phase 2 hardware guide](docs/V032_PHASE2_HARDWARE.md) and [engineering revalidation](audit/V032_PHASE2_REVALIDATION.md). Experimental SM75 GTX 1650 worker path, corrected short-context defaults, optional tensor inventory, reviewed context advisor, bounded iterative tuning and pressure-triggered verified eviction. Previous Phase 1 diagnostic interfaces and original RTX 3060 path remain. Physical GPU execution, CPU-only ALIE deployment, automatic safe-ceiling discovery, WDDM admission and complete automatic residency/context reallocation remain unqualified or unimplemented as described in the report. This is a software checkpoint, not production qualification. Historical documentation follows.

# ALIE v0.3.1 — Phase 1 computational profiling checkpoint

See [the Phase 1 profiling guide](docs/V031_PHASE1_PROFILING.md) and [engineering revalidation](audit/V031_PHASE1_REVALIDATION.md). Diagnostic-only improvements: managed-controller profiling, separate process/global GPU statistics, bounded Windows GPU counter batches, system commit diagnostics, offline native allocation report import, reproducible software call profiles. No changes to inference policy or model configurations. Full Phase 1 physical and instrumentation acceptance is pending; no Phase 2 implementation in this release. Historical documentation follows.

# ALIE v0.3.0 — experimental low-VRAM and software performance checkpoint

Start with [the GTX 1650 and performance guide](docs/V030_PERFORMANCE.md) and [measured software evidence and limitations](audit/V030_PERFORMANCE_CHECKPOINT.md). Explicit UltraLight SM75 support, diagnostic resource sampling, GGUF KV estimates, and measured software hot-path improvements. RTX 3060 defaults and fail-closed lab gates remain. No actual GTX 1650 or RTX 3060 run, full five-phase acceptance, or production qualification is claimed. Historical release documentation follows.

# ALIE v0.2.0 — hardware qualification source handoff

**Controlled local lab only; not production-qualified.** This is the requested version label after the v0.16 checkpoints, not an in-place upgrade/downgrade instruction. Start with [the first physical qualification runbook](docs/V020_HARDWARE_TESTING.md) and [software evidence / remaining gates](audit/V020_FINAL_HANDOFF.md). The package preserves the existing five-phase architecture and adds strict qualification evidence sealing, native-accounting checks, a frozen reasoning benchmark and bounded worker restart qualification. All earlier safety gates remain authoritative. Historical documentation follows.

# ALIE v0.16.0-dev5 — Phase 3/4 operational resilience and security

See [current operational and security guide](docs/V0165_PHASE34_OPERATIONS.md) and [engineering evidence](audit/V0165_PHASE34_REVALIDATION.md). This development checkpoint adds controlled detached lab startup/restart, reversible runtime retirement, reviewed-profile recovery, strict clean-release verification and Linux parser syscall restrictions. No hardware or production qualification is implied. Historical documentation follows.

# ALIE v0.16.0-dev4 — Phase 2/3 deployment and recovery engineering

See [current deployment and recovery guide](docs/V0164_PHASE23_OPERATIONS.md) and [engineering evidence](audit/V0164_PHASE23_REVALIDATION.md). This remains a development checkpoint: software-tested installation publication recovery, reviewed native bundle transfer and offline migrations/recovery, not a fully qualified plug-and-play release. For the previous calibration and startup guide see [dev3 operations](docs/V0163_PHASE12_OPERATIONS.md). No hardware or security qualification gates are waived. Historical documentation follows.

# ALIE v0.16.0-dev2 — Worker Tuning & Operational Revalidation

See [current operations](docs/V0162_OPERATIONS.md) and [engineering evidence](audit/V0162_ENGINEERING_REVALIDATION.md). This is a partial development checkpoint, not a completed five-phase or physically qualified release. The previous development documentation follows.

# ALIE v0.16.0-dev1 development checkpoint

New calibration, lifecycle, offline setup, telemetry and supply-chain interfaces: [operations guide](docs/V016_OPERATIONS.md). See [engineering checkpoint](audit/V016_ENGINEERING_CHECKPOINT.md) for evidence and pending requirements. This release is not physically qualified. Historical documentation follows.

# Development increment: v0.15.0.dev5

Phase 5 operational revalidation: stronger backup integrity, fail-closed release selection, safe source and build path handling, stricter installation diagnostics, read-only release verification and independent worker-only review eligibility. See [Phase 5 audit](audit/V0155_PHASE5_REVALIDATION.md) and [operations guide](docs/PHASE5_OPERATIONS.md). This is an unqualified development build; back up private databases before upgrading. No hardware, sandbox or production gates are waived.

# Development increment: v0.15.0.dev4

Phase 4 research and agent integration revalidation: stricter outbound/worker boundaries, fail-closed MCP and managed-tool startup, durable permission preflight and bounded deduplicated evidence. See [Phase 4 audit](audit/V0154_PHASE4_REVALIDATION.md) and [research guide](docs/RESEARCH.md). This is an unqualified development build; back up private databases before upgrading.

# Development increment: v0.15.0.dev3

Phase 3 knowledge and retrieval revalidation: source/index integrity, exact syntax spans, bounded evidence assembly, exact-identifier ranking, wider text ingestion and historical embedding reuse. See [Phase 3 report](audit/V0153_PHASE3_REVALIDATION.md) and [knowledge guide](docs/KNOWLEDGE.md). Back up the workspace databases before updating. This remains an unqualified development build; no hardware or security gates have been bypassed.

# Development increment: v0.15.0.dev2

Phase 2 memory and context reliability revalidation. Read [the new engineering report](audit/V0152_PHASE2_REVALIDATION.md) and [managed memory commands](docs/MEMORY.md#v0150dev2-phase-2-revalidation). This is an unqualified development build; all previous hardware and operational safety gates remain active. Back up the complete agent database before upgrading; do not open newly mutated state with older code.

# Development increment: v0.15.0.dev1

This is an **unqualified development build**, not a completed five-phase release. See [the increment guide](docs/V015_DEVELOPMENT_INCREMENT.md) and [the acceptance matrix](audit/V015_PHASE_ACCEPTANCE.md). Original v0.14.1 release history and operational guidance follow below.

# ALIE v0.14.1 — Reliability refinement

Adaptive Local Inference Engine: an upstream-first, local-only RTX 3060 inference lab. Native llama.cpp owns computation; llama-swap owns normal model lifecycle; ZCode owns tools. ALIE adds resource admission, protocol safety, qualification and deployment. **Not production-qualified.**

For this patch, read [v0.14.1 revalidation and acceptance gates](audit/V0141_REVALIDATION.md). The original v0.14 reports remain historical evidence.

Start with [v0.14 quickstart](docs/QUICKSTART.md), [new API and configuration reference](docs/API_REFERENCE.md), [v0.14 audit and acceptance matrix](audit/V014_ENGINEERING_REPORT.md), and the [v0.13.1 operating and security contract](docs/OPERATIONS_V0131.md) and the [master audit and acceptance matrix](audit/MASTER_ENGINEERING_AUDIT.md). The [v0.13 consolidated deployment guide](docs/DEPLOYMENT_V013.md) remains the detailed installer and knowledge guide. The v0.14 guides take precedence for changed interfaces; existing safety gates remain authoritative. The v0.13.1 operating contract takes precedence over older documents. Historical documents retain their original findings.

See [Six-pillar acceptance and ownership](docs/SIX_PILLARS.md) for the current readiness matrix and cross-pillar execution evidence.

## Quick start

Extract the complete setup ZIP on the Windows RTX 3060 desktop (not the laptop or WSL). It includes the two reviewed core source snapshots in `upstream-core.zip`. Review the source/licenses and [installation guide](docs/INSTALL.md). In PowerShell in this directory:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Setup-ALIE.ps1 -InstallToolchains -ReviewedUpstream
```

Installs missing supported toolchains (vendor prompts/restarts possible), local Python packages, runs tests, verifies/restores sources, builds native CUDA and llama-swap, downloads the exact 9B worker and validates binary/device/configuration checks. Default Work is `%LOCALAPPDATA%\ALIE\v0.10`; use `-Work D:\ALIE` for a short private SSD path. The `-Architect qwen4-iq4xs` option downloads the 35B candidate too without enabling it. The bundled core is part of the verified release manifest. Existing v0.10 work directories are retained for reuse; do not overwrite your prior extracted source directory.

Setup is **not automatic production startup**. See [first physical lab](docs/INSTALL.md#4-first-physical-worker-lab--deliberately-separate-safety-gate) for reviewed resource budgets and `Start-ALIE.ps1`. No unqualified model is launched by default. Setup may stop on missing driver, toolchain, disk, dependency, hash, tests or native device/configuration failures. Re-run after fixing the specific blocker; verified completed artifacts are reused.

## Documentation and evidence

- [Complete setup, launch, troubleshooting and qualification guide](docs/INSTALL.md)
- [Repository module map and architecture](docs/REPOSITORY_GUIDE.md)
- [Adversarial quality audit and fault evidence](audit/V0101_QUALITY_REVIEW.md)
- [Prior installation audit](audit/V010_INSTALL_REVIEW.md)
- [Native build and physical qualification runbook](docs/M6_NATIVE_RUNTIME_V09.md)
- [M4 multi-agent design](docs/M4_MULTI_AGENT.md) and [M5 acceptance](docs/M5_RELEASE_ACCEPTANCE.md)
- Historical architecture and evidence are retained under `docs/` and `audit/`.

The pinned llama.cpp native CPU server was compiled and exercised in v0.9 with small random-weight Llama and Qwen4 test fixtures. No actual Windows CUDA runtime, full model, live llama-swap, WDDM, ZCode or eight-hour physical run has yet been qualified. Source archive labels are not independently authenticated Git commits. Do not use a software regression count as a claim of model quality or performance superiority. No paid inference provider is required, and no runtime is exposed publicly by the installer.

## Resilience and recovery

Read [the v0.10.2 fault audit](audit/V0102_RESILIENCE_REVIEW.md) and [installation guide](docs/INSTALL.md) before use. The native engines and lifecycle authority are unchanged. The queue now uses bounded model affinity. Do not bypass an interrupted setup marker or a quarantined runtime.

## Managed agent memory (v0.11)

See [the full managed-agent guide](docs/AGENT_MEMORY.md) for single-agent or multi-agent JSON commands, persistent memory, reviewable compression, dependency gates, operation recovery, cache observations and isolated two-slot trials. The normal ZCode API remains stateless. Optional dual startup uses installed manifests and requires reviewed per-model budgets and separate single-model trials.

## Research and RAG (v0.12)

See [Knowledge lab guide](docs/KNOWLEDGE.md). Local lexical retrieval, source history, Python symbols, optional native vectors and opt-in research are separate from inference. The optional adapters and physical qualification are not complete.

## v0.14 operational guides

[Architecture](docs/ARCHITECTURE.md) · [Memory](docs/MEMORY.md) · [Configuration](docs/CONFIGURATION.md) · [Research](docs/RESEARCH.md) · [Security](docs/SECURITY.md) · [Recovery](docs/RECOVERY.md) · [Benchmarks](docs/BENCHMARKS.md) · [Hardware](docs/HARDWARE_SUPPORT.md) · [Contribution](docs/CONTRIBUTING.md) · [Changelog](docs/CHANGELOG.md).

For cache/fit planning, the opt-in single-slot llama.cpp runtime and RTX hardware acceptance, see [Performance runtime and cache profile](docs/alie_edge/PERFORMANCE_RUNTIME.md).
