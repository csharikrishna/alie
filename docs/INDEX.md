# ALIE Documentation Index

Central navigation for active **ALIE Edge** operations, core topic guides, and historical milestone archives.

> **Daily-driver recommendation:** Start with **ALIE Edge** (`alie/edge/`), which connects OpenCode Web to an external Ollama or single-slot `llama.cpp` server. The legacy managed-runtime installer requires the historical `upstream-core.zip`, which is not included in this Git checkout.

---

## 1. Active: ALIE Edge & Unified CLI

### Onboarding & Operations
- [README](../README.md) — Edge-first quickstart (`Clone -> Install -> Setup -> Start`)
- [Agent One-Shot Setup](./AGENT_SETUP.md) — Agent prompts for single-system, server + HF model, thin client, & switching modes
- [ALIE Edge Architecture](./alie_edge/ARCHITECTURE.md) — Gateway design, leasing, and safety boundaries
- [Module Guide](./alie_edge/MODULE_GUIDE.md) — Map of `alie/edge/`, `scripts/edge/`, `config/opencode_profiles/`, and `tests/test_edge_*.py`
- [Deployment & Rollback](./alie_edge/DEPLOYMENT.md) — Windows deployment and safe rollback procedures
- [Workstation Setup](./alie_edge/WORKSTATION.md) — Adaptive setup, benchmarks, and `/dashboard`
- [Same-Machine Rehearsal](./alie_edge/SAME_MACHINE_REHEARSAL.md) — Isolated authenticated split-workstation lab on one GPU
- [Remote Workstation](./alie_edge/REMOTE_WORKSTATION.md) — Private RTX host + thin laptop setup (DPAPI key auth)
- [Windows Sandbox Setup](./alie_edge/SANDBOX.md) — Zero-RAM restricted Windows user (`alie-sandbox`), Docker & VM options
- [Troubleshooting](./TROUBLESHOOTING.md) — Failure & recovery playbook (cold load, VRAM, `num_ctx`, auth, ports, scoping)

### Research, Runtime & Tuning
- [Live Research](./alie_edge/LIVE_RESEARCH.md) — Fast parallel Web-RAG and OpenCode Web activity panel
- [Performance Runtime](./alie_edge/PERFORMANCE_RUNTIME.md) — Cache/fit planning, single-slot `llama.cpp`, and CPU-only evidence
- [Runtime Efficiency](./alie_edge/RUNTIME_EFFICIENCY.md) — Strict six-tool profile, context checks, and PR #8 validation notes
- [Benchmarks Index](../benchmarks/README.md) — `gtx1650_sweep/`, `qwen35-salieri-bench/`, and `LOCAL_MODEL_BENCHMARK.md`

### Reference & Status
- [Architecture Decisions (ADRs)](./alie_edge/ARCHITECTURE_DECISIONS.md)
- [Dataflow Review](./alie_edge/DATAFLOW_REVIEW.md)
- [Known Limitations](./alie_edge/KNOWN_LIMITATIONS.md)
- [Test Report](./alie_edge/TEST_REPORT.md)
- [Baseline](./alie_edge/BASELINE.md)
- [Reuse Map](./alie_edge/REUSE_MAP.md)

### Planning Artifacts (Historical / Reference)
- [Implementation Plan (Phase 0)](./alie_edge/IMPLEMENTATION_PLAN.md)
- [Next PR Plan](./alie_edge/NEXT_PR_PLAN.md)
- [Progress Log](./alie_edge/PROGRESS.md)

---

## 2. Core Topic Guides

- [Dual-Track Architecture](./ARCHITECTURE.md) — ALIE Edge vs. legacy managed core
- [API & CLI Reference](./API_REFERENCE.md) — Edge HTTP routes and unified `alie-edge` / legacy CLIs
- [Configuration Reference](./CONFIGURATION.md) — Config files and `ALIE_*` / `OLLAMA_*` env-var matrix
- [Contributing](./CONTRIBUTING.md) — Test commands, modular conventions, doc-link check, and PR rules
- [Changelog](./CHANGELOG.md) — Release history from v0.14.0 through Edge and DX/Docs overhaul
- [Security](./SECURITY.md) — Trust boundaries, outbound approvals, and credential hygiene
- [Six Pillars](./SIX_PILLARS.md) — Engineering acceptance matrix
- [Repository Guide (pre-Edge, v0.11)](./REPOSITORY_GUIDE.md)
- [Agent Memory](./AGENT_MEMORY.md) · [Memory](./MEMORY.md) · [Knowledge](./KNOWLEDGE.md) · [Research](./RESEARCH.md)
- [Install](./INSTALL.md) · [Quickstart](./QUICKSTART.md) · [Recovery](./RECOVERY.md)
- [Benchmarks (legacy stub)](./BENCHMARKS.md) · [Hardware Support (legacy stub)](./HARDWARE_SUPPORT.md)

### Package-Level READMEs
- [`alie/edge/README.md`](../alie/edge/README.md)
- [`scripts/edge/README.md`](../scripts/edge/README.md)
- [`config/opencode_profiles/README.md`](../config/opencode_profiles/README.md)

---

## 3. Historical Archives (Preserved Unchanged as Evidence)

> Historical version docs and `audit/` artifacts record earlier states, not current production approval. See [AGENTS.md](../AGENTS.md).

### Archived Root READMEs
- [README v0.5 History](./README_v0.5_HISTORY.md)
- [README v0.6 History](./README_v0.6_HISTORY.md)
- [README v0.7 History](./README_v0.7_HISTORY.md)

### Version & Milestone Snapshots (`docs/`)
- **v0.4.x:** [V042 Hardware Handoff](./V042_HARDWARE_HANDOFF.md) · [V040 User Guide](./V040_USER_GUIDE.md) · [RTX 3060 Migration](./RTX3060_MIGRATION.md)
- **v0.3.x:** [V035](./V035_PHASE5_QUALIFICATION.md) · [V034](./V034_PHASE4_INTELLIGENCE.md) · [V033](./V033_PHASE3_EFFICIENCY.md) · [V032](./V032_PHASE2_HARDWARE.md) · [V031](./V031_PHASE1_PROFILING.md) · [V030](./V030_PERFORMANCE.md)
- **v0.2.0 & v0.16.x:** [V020](./V020_HARDWARE_TESTING.md) · [V0165](./V0165_PHASE34_OPERATIONS.md) · [V0164](./V0164_PHASE23_OPERATIONS.md) · [V0163](./V0163_PHASE12_OPERATIONS.md) · [V0162](./V0162_OPERATIONS.md) · [V016](./V016_OPERATIONS.md)
- **v0.13–v0.15:** [V015 Increment](./V015_DEVELOPMENT_INCREMENT.md) · [Phase 5 Ops](./PHASE5_OPERATIONS.md) · [Operations v0.13.1](./OPERATIONS_V0131.md) · [Deployment v0.13](./DEPLOYMENT_V013.md)
- **M1–M6 & Blueprints:** [M1–M3 Live Lab](./M1_M2_M3_LIVE_LAB.md) · [M2 Control Plane](./M2_CONTROL_PLANE.md) · [M3 Architect](./M3_ARCHITECT_QUALIFICATION.md) · [M4 Multi-Agent](./M4_MULTI_AGENT.md) · [M5 Release](./M5_RELEASE_ACCEPTANCE.md) · [M6 Native Runtime](./M6_NATIVE_RUNTIME_V09.md) · [Wiring Blueprint v1.2](./ALIE_Master_Wiring_Blueprint_v1.2.md) · [Interface Audit v1.3](./ALIE_Interface_and_Dataflow_Audit_v1.3.md)

### Engineering Audits (`audit/`)
- Historical milestone reviews, raw logs, and evidence JSONs remain unchanged under `audit/` (e.g., `audit/MASTER_ENGINEERING_AUDIT.md`, `audit/V041_FINALIZATION.md`, `audit/UPSTREAM.md`).
