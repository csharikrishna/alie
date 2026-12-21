# ALIE — Adaptive Local Inference Engine & ALIE Edge

Local-only, resource-aware agentic AI infrastructure for consumer GPUs.

> **Recommended daily-driver path:** **ALIE Edge** (`alie/edge/`), a lightweight, zero-extra-VRAM OpenAI-compatible gateway between **OpenCode Web (v1)** and **Ollama** (or single-slot `llama.cpp`). The legacy managed-runtime installer requires `upstream-core.zip`, which is not included in this Git checkout; Edge does not require it.

---

## Architecture

```mermaid
flowchart LR
    OC["OpenCode Web v1<br/>(127.0.0.1:4096)"] -->|"OpenAI /v1 + SSE<br/>x-alie-project-id / x-opencode-session-id"| EDGE["ALIE Edge Gateway<br/>(127.0.0.1:8000)"]
    EDGE -->|"Single-flight lease<br/>VRAM / RAM / thermal guard"| OLLAMA["Ollama / single-slot llama.cpp<br/>(127.0.0.1:11434/v1)"]
    EDGE -.->|"Opt-in pinned HTTPS<br/>no redirects"| WEB["AdaptiveWebRAG / Research"]
    EDGE -.->|"Workspace-scoped FTS5"| MEM["Project Memory (SQLite)"]
```

See [Dual-Track Architecture](docs/ARCHITECTURE.md) for how ALIE Edge relates to the legacy managed core (`ZCode -> gateway -> llama-swap -> llama.cpp`).

---

## Quickstart (Clone -> Install -> Setup -> Start)

```powershell
# 1. Clone & create isolated Python environment (Python >= 3.11)
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c config/python-constraints.txt -e ".[test,windows]"

# 2. Verify environment (read-only preflight)
.\scripts\edge\alie.ps1 doctor --mode single

# 3. Start Ollama with the tuned 16k-q8 profile (never use `ollama list` as a probe)
.\qwen35-salieri-bench\start-ollama-salieri.ps1 -Profile 16k-q8

# 4. Generate an isolated Edge + OpenCode profile (never overwrites existing files)
.\scripts\edge\alie.ps1 setup --mode single --workspace "C:\path\to\your\workspace" --model "qwen3.5-4b-salieri:q4_k_m"

# 5. Start Edge (and inspect status / logs / stop cleanly)
.\scripts\edge\alie.ps1 start single --config "$HOME\.alie\edge\edge.yaml"
.\scripts\edge\alie.ps1 status
.\scripts\edge\alie.ps1 logs --lines 100
.\scripts\edge\alie.ps1 stop
```

You can also run the installed entrypoint directly (`alie-edge ...` inside `.venv`) or via `python -m alie.edge.cli ...`. For thin remote laptops without Python, `scripts/edge/alie.ps1 start client` delegates directly to `scripts/edge/Start-OpenCode-Laptop.ps1`.

For direct manual launcher scripts, see [scripts/edge/README.md](scripts/edge/README.md).

---

## Documentation Map

| Guide | Purpose |
|---|---|
| [Agent One-Shot Setup](docs/AGENT_SETUP.md) | Tell `agy` / any agent *"install ALIE"* with an HF model link (single-system, client-server, & mode switching) |
| [Documentation Index](docs/INDEX.md) | Central navigation (Active Edge, Core Guides, Historical Archives) |
| [Module Guide](docs/alie_edge/MODULE_GUIDE.md) | Map of `alie/edge/`, `scripts/edge/`, `config/opencode_profiles/`, and `tests/test_edge_*.py` |
| [Troubleshooting](docs/TROUBLESHOOTING.md) | Cold load, VRAM/RAM pressure, `num_ctx`, `OPENCODE_CONFIG_DIR`, thermal, ports, auth, scoping |
| [API & CLI Reference](docs/API_REFERENCE.md) | Edge HTTP routes, `alie-edge` CLI, and legacy CLIs |
| [Configuration](docs/CONFIGURATION.md) | Config files and `ALIE_*` / `OLLAMA_*` env-var matrix |
| [Contributing](docs/CONTRIBUTING.md) | Test commands, modular conventions, doc-link check, and PR rules |
| [Changelog](docs/CHANGELOG.md) | Full release history (v0.14.0 through Edge, PR #8, and DX/Docs overhaul) |
| [Benchmarks](benchmarks/README.md) | GTX 1650 sweep, Salieri config reference, and synthetic benchmarks |

### Active Edge Operational Guides
[Architecture](docs/alie_edge/ARCHITECTURE.md) · [Deployment & Rollback](docs/alie_edge/DEPLOYMENT.md) · [Workstation](docs/alie_edge/WORKSTATION.md) · [Same-Machine Rehearsal](docs/alie_edge/SAME_MACHINE_REHEARSAL.md) · [Remote Workstation](docs/alie_edge/REMOTE_WORKSTATION.md) · [Live Research](docs/alie_edge/LIVE_RESEARCH.md) · [Performance Runtime](docs/alie_edge/PERFORMANCE_RUNTIME.md) · [Runtime Efficiency](docs/alie_edge/RUNTIME_EFFICIENCY.md) · [Known Limitations](docs/alie_edge/KNOWN_LIMITATIONS.md)

### Historical Releases & Evidence
Legacy milestone documentation ([v0.4.x User Guide](docs/V040_USER_GUIDE.md), [RTX 3060 Migration](docs/RTX3060_MIGRATION.md), `docs/V0*.md`, `docs/M*.md`, `docs/README_v0.{5,6,7}_HISTORY.md`) and `audit/` evidence are preserved unchanged. See [docs/INDEX.md](docs/INDEX.md#3-historical-archives-preserved-unchanged-as-evidence) and [docs/CHANGELOG.md](docs/CHANGELOG.md). **Not production-qualified.**
