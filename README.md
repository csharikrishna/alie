<p align="center">
  <img src="docs/assets/alie-banner.svg" alt="ALIE Edge — Local-First Agentic AI Infrastructure for Consumer GPUs" width="100%" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+" />
  <img src="https://img.shields.io/badge/Windows-11%20x64-0078D6?logo=windows&logoColor=white" alt="Windows 11" />
  <img src="https://img.shields.io/badge/OpenCode-v1%20Web-0F172A" alt="OpenCode v1" />
  <img src="https://img.shields.io/badge/Runtime-Ollama%20%7C%20llama.cpp-38BDF8" alt="Ollama / llama.cpp" />
  <img src="https://img.shields.io/badge/Regression-61%2F61%20Passing-22C55E" alt="61/61 Passing" />
</p>

# ALIE — Adaptive Local Inference Engine & ALIE Edge

**Local-only, resource-aware agentic AI infrastructure for consumer GPUs.**  
Run **OpenCode Web (v1)** on top of **Ollama** or single-slot **`llama.cpp`** — either on **one machine** or split across a **GPU server + thin laptop** — with **zero extra GPU VRAM**, strict context & tool-schema compaction, scoped SQLite memory, automatic opt-in Web-RAG, and built-in resource/thermal safety guards.

---

## Using an Agent? Just say *"install this repo"*

This repository is designed to be **agent-native**. Hand the link to **agy** (or any coding agent) and say:

> **"Install this repo"**

The agent reads [AGENTS.md](AGENTS.md) and [docs/AGENT_SETUP.md](docs/AGENT_SETUP.md), asks **3 short questions** (role, model/Hugging Face link, workspace folder), guides you through every step in plain English, and leaves you running in either:

- **Single-system mode** — Ollama + ALIE Edge + OpenCode Web all on one PC (`127.0.0.1`).
- **Client-server mode** — GPU server hosts Ollama (`127.0.0.1:11434`, never exposed) + ALIE Edge (`<private-ip>:8000`, Bearer auth); thin laptop runs **only** OpenCode Web (`127.0.0.1:4096`) with **no Python, Ollama, or GPU needed**.

Switching between modes takes one `stop` + one `start` — separate state dirs keep your configs and project memory safe.

---

## Architecture

```mermaid
flowchart LR
    OC["OpenCode Web v1<br/>(127.0.0.1:4096)"] -->|"OpenAI /v1 + SSE<br/>Bearer + project/session headers"| EDGE["ALIE Edge Gateway<br/>(:8000 · zero extra VRAM)"]
    EDGE -->|"Single-flight lease<br/>VRAM / RAM / thermal guard"| OLLAMA["Ollama / single-slot llama.cpp<br/>(127.0.0.1:11434/v1)"]
    EDGE -.->|"Opt-in pinned HTTPS<br/>no redirects"| WEB["AdaptiveWebRAG / Research"]
    EDGE -.->|"Workspace-scoped FTS5"| MEM["Project Memory (SQLite)"]
```

See [Dual-Track Architecture](docs/ARCHITECTURE.md) for how ALIE Edge relates to the legacy managed core (`ZCode -> gateway -> llama-swap -> llama.cpp`).

### Why ALIE Edge vs Direct Ollama? (Verified GTX 1650, `qwen3.5-4b-salieri:q4_k_m`, `16k-q8`)

| Capability | Direct Ollama (`:11434`) | ALIE Edge + Ollama |
| :--- | :--- | :--- |
| Warm TTFT overhead (`20` prompt tokens) | `85–111 ms` | `91–93 ms` (noise floor) |
| Decode speed (`16k-q8`) | `36–39 t/s` | `35.8–39.8 t/s` |
| Fresh OpenCode tool prompt (strict 6 + compact) | Full uncompacted harness | **`1,828` native** (`2,032` est. saved) |
| Multi-turn KV cache hit | Supported natively | **90.7%–96.3%** |
| Auto Web-RAG + Thinking trace + cache | None | Built-in (`1,417 ms` cold / **`0.3 ms`** cached, session-isolated) |
| Reasoning-only empty final recovery | Blank reply | **Recovered automatically** |
| Auth, model/output pin, memory isolation, governor | None | **Enforced** (safe for remote host + laptop) |

---

## Manual Quickstart (`Clone -> Install -> Setup -> Start`)

```powershell
# 1. Clone & install isolated Python environment (Python >= 3.11)
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c config/python-constraints.txt -e ".[test,windows]"

# 2. Verify environment (read-only preflight)
.\scripts\edge\alie.ps1 doctor --mode single

# 3. Start Ollama (loopback-only; use /api/tags instead of `ollama list` as a probe)
.\qwen35-salieri-bench\start-ollama-salieri.ps1 -Profile 16k-q8

# 4. Generate an isolated Edge + OpenCode profile (never overwrites existing files)
.\scripts\edge\alie.ps1 setup --mode single --workspace "C:\path\to\your\workspace" --model "qwen3.5-4b-salieri:q4_k_m"

# 5. Start, check status, view logs, or stop cleanly
.\scripts\edge\alie.ps1 start single --config "$HOME\.alie\edge\edge.yaml"
.\scripts\edge\alie.ps1 status
.\scripts\edge\alie.ps1 logs --lines 100
.\scripts\edge\alie.ps1 stop
```

You can also run `alie-edge ...` inside `.venv` or `python -m alie.edge.cli ...`. For thin laptops without Python, `scripts/edge/alie.ps1 start client` delegates directly to [scripts/edge/Start-OpenCode-Laptop.ps1](scripts/edge/Start-OpenCode-Laptop.ps1).

---

## Documentation Map

| Guide | Purpose |
| :--- | :--- |
| [Agent One-Shot Setup](docs/AGENT_SETUP.md) | Interactive agent playbook for single-system, server + HF model, thin client & mode switching |
| [Documentation Index](docs/INDEX.md) | Central navigation (Active Edge, Core Guides, Historical Archives) |
| [Module Guide](docs/alie_edge/MODULE_GUIDE.md) | Complete map of `alie/edge/`, `scripts/edge/`, `config/opencode_profiles/`, and `tests/test_edge_*.py` |
| [Troubleshooting](docs/TROUBLESHOOTING.md) | Cold load, VRAM/RAM pressure, `num_ctx`, `OPENCODE_CONFIG_DIR`, thermal, ports, auth, scoping |
| [API & CLI Reference](docs/API_REFERENCE.md) | Edge HTTP routes, `alie-edge` CLI, and legacy CLIs |
| [Configuration](docs/CONFIGURATION.md) | Config files and `ALIE_*` / `OLLAMA_*` env-var matrix |
| [Contributing](docs/CONTRIBUTING.md) | Test commands, modular conventions, doc-link check, and PR rules |
| [Changelog](docs/CHANGELOG.md) | Full release history (v0.14.0 through Edge, PR #8/#9, and DX/Docs overhaul) |
| [Benchmarks](benchmarks/README.md) | GTX 1650 sweep, Salieri config reference, and synthetic benchmarks |

### Active Edge Operational Guides
[Architecture](docs/alie_edge/ARCHITECTURE.md) · [Deployment & Rollback](docs/alie_edge/DEPLOYMENT.md) · [Workstation](docs/alie_edge/WORKSTATION.md) · [Same-Machine Rehearsal](docs/alie_edge/SAME_MACHINE_REHEARSAL.md) · [Remote Workstation](docs/alie_edge/REMOTE_WORKSTATION.md) · [Live Research](docs/alie_edge/LIVE_RESEARCH.md) · [Performance Runtime](docs/alie_edge/PERFORMANCE_RUNTIME.md) · [Runtime Efficiency](docs/alie_edge/RUNTIME_EFFICIENCY.md) · [Known Limitations](docs/alie_edge/KNOWN_LIMITATIONS.md)

### Historical Releases & Evidence
Legacy milestone documentation ([v0.4.x User Guide](docs/V040_USER_GUIDE.md), [RTX 3060 Migration](docs/RTX3060_MIGRATION.md), `docs/V0*.md`, `docs/M*.md`, `docs/README_v0.{5,6,7}_HISTORY.md`) and `audit/` evidence are preserved unchanged. See [docs/INDEX.md](docs/INDEX.md#3-historical-archives-preserved-unchanged-as-evidence) and [docs/CHANGELOG.md](docs/CHANGELOG.md). **Not production-qualified.**
