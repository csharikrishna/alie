# ALIE v0.4.x User Guide

**Status:** Controlled local lab only; **not production-qualified**. Physical Windows/CUDA/WDDM, live ZCode/MCP, and sustained 8-hour soak qualification remain pending hardware execution.

---

## 1. Architecture Overview

ALIE (Adaptive Local Inference Engine) is an upstream-first, local-only inference lab for Windows x64:

- **Inference:** `llama.cpp` (`llama-server.exe`) owns model execution.
- **Lifecycle:** `llama-swap` (`llama-swap.exe`) owns model loading/unloading and exclusive model-slot switching.
- **Client Tools & Approvals:** `ZCode` owns client-side tool execution and user approvals.
- **ALIE Control Plane:** Provides hardware telemetry, resource admission/preflight, single-active-generation lease, fault latch/quarantine, ZCode compatibility normalization, governed agent memory, local knowledge/RAG, and resumable installation, detached backup/restore and source-package rollback.

ALIE never exposes an unauthenticated public endpoint (`127.0.0.1` loopback only) and never gains arbitrary shell or unrestricted browser authority.

---

## 2. Installation & Plug-and-Play Profiles

Use `Install-ALIE.ps1` (thin profile launcher) or `scripts/Setup-ALIE.ps1` on **native Windows x64** (never WSL).

### Supported Installation Profiles

| Profile | Target Hardware | Default Worker | Context Tiers | Architect Allowed |
| :--- | :--- | :--- | :--- | :--- |
| `UltraLight` | Reviewed SM75 Turing GPU, e.g. GTX 1650 | `qwen-coder-1.5b` (Q4_K_M) | 1K, 2K, 4K | No |
| `Balanced` | Original reviewed RTX 3060 path (not generic 8 GB support) | `worker` (Ornith-1.5-9B Q6_K) | 8K, 16K | No |
| `Performance` | Original reviewed RTX 3060 path | `worker` (Ornith-1.5-9B Q6_K) | 8K, 16K, 32K | Optional (`-Architect`) |
| `CPUOnly` | Advisory classification and recipe only; managed deployment unavailable | — | — | No |

### Common Commands

```powershell
# 1. Read-only hardware detection & setup plan (no files modified)
python -m alie.cli hardware-profiles
python -m alie.cli setup-plan --work "$env:LOCALAPPDATA\ALIE\v0.40"

# 2. Balanced install (reuses existing Python 3.12, compilers, and verified artifacts)
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install-ALIE.ps1 -Profile Balanced -ReviewedUpstream

# 3. Performance install with optional Knowledge, Research, Architect, and ZCode config
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install-ALIE.ps1 `
  -Profile Performance -Architect qwen4-iq4xs `
  -Knowledge -Research -ConfigureZCode -ReviewedUpstream

# 4. CPU-only managed installation is not implemented; installer refuses before modifications.

# 5. Offline resumable install from prepared environment
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install-ALIE.ps1 -Profile Balanced -Offline -ReviewedUpstream
```

### Design Guarantees

- **Prerequisite Reuse:** Existing Python 3.12 x64, `venv`, `cmake`, `go`, `nvcc`, Visual Studio Build Tools, and verified GGUF/native artifacts are reused automatically.
- **No Unnecessary Downloads:** Knowledge, Research, Semantic embeddings, and Architect models are strictly opt-in.
- **No Silent Privilege Escalation:** Toolchain installation via WinGet requires explicit `-InstallToolchains`, and CUDA Toolkit warns before vendor elevation prompts.

---

## 3. Hardware Profiles & Resource Budgets

Hardware classifications are advisory; `capability_report`/`select_gpu` determine the actual managed runtime support.

ALIE classifies hardware dynamically (`alie.hardware_profiles.classify_hardware`) across `UltraLight` (4 GB), `Lightweight` (6 GB), `Balanced` (8 GB), `Performance` (12 GB), `Advanced` (16 GB), `Extended` (24+ GB), and `CPUOnly` (8+ GB RAM).

- **Safety Reserves:** Always preserves RAM, Windows commit, and VRAM headroom (`ram_reserve = 2048 MiB`, `vram_reserve = 1024 MiB` in model selection).
- **WDDM Awareness:** Global NVML/DXGI samples are advisory; reviewed positive incremental budgets (`-Peaks` + `-ReviewedBudgets`) are required before launching inference.
- **One Active Generation Lease:** Only one generation runs at a time; disconnects or faults trigger quarantine rather than silent retries.

---

## 4. Model Selection

Built-in pinned catalog (`python -m alie.cli models`):

- **`qwen-coder-1.5b`**: `Qwen2.5-Coder-1.5B-Instruct-GGUF` (`Q4_K_M`, ~1.04 GiB, Apache-2.0) — used by `UltraLight`. CPU-only recipe is experimental, not a managed runtime.
- **`worker`**: `Ornith-1.5-9B-GGUF` (`Q6_K`, ~7.04 GiB, Apache-2.0) — used by `Balanced` and `Performance` (e.g. RTX 3060).
- **Optional Architect Candidates** (`Performance` / `DualPreparation` only): `qwen4-iq4xs`, `qwen4-iq3xxs`, `ornith35-q4km`.

All models are verified by exact SHA-256 digest and byte size before use.

---

## 5. Measured Calibration

Calibration binds reviewed resource ceilings to the **exact host and GPU fingerprint** and runs sequential isolated lab trials:

```powershell
# Generate host-bound calibration profiles from reviewed peaks
python -m alie.cli calibration-profiles --work "$env:LOCALAPPDATA\ALIE\v0.40" `
  --ceilings .\peaks.json --context 8192 --context 16384 --out .\cal-profiles.json --reviewed-budgets

# Execute sequential measured calibration (advisory; never auto-promotes)
python -m alie.cli calibrate --work "$env:LOCALAPPDATA\ALIE\v0.40" `
  --profiles .\cal-profiles.json --baseline <BASELINE_ID> --out .\cal-run --reviewed-budgets --isolated-lab
```

You can also pass `-Calibrate -Peaks .\peaks.json -ReviewedBudgets` directly to `Install-ALIE.ps1`.

---

## 6. ZCode & MCP Integration

- **ZCode Configuration:** Pass `-ConfigureZCode` to `Install-ALIE.ps1` (or call `alie.configure.render_zcode_config`) to write `zcode-client.json` in your work directory.
  - Strictly loopback-only (`http://127.0.0.1:8090/v1`).
  - Uses `${ALIE_CLIENT_KEY}` placeholder—**never** embeds plaintext keys or machine-specific paths.
  - The generated file is a configuration template, not automatically consumed by ZCode or the gateway. Start the worker with `-ClientCompat zcode` (or CLI `--client-compat zcode`). The default is deterministic `auto` selection with a four-tool constrained profile. The gateway validates authoritative schemas before publishing tool calls; the client owns actual execution and approvals.
- **MCP Server:** `alie-knowledge-mcp` (`alie/knowledge_mcp.py`) runs in the isolated `knowledge-lab` venv when `-McpWheel` and `-McpWheelSha256` are supplied, enforcing explicit `PermissionPolicy` and untrusted-output framing.

---

## 7. Memory, RAG, Research & Multi-Agent Coordination

- **Governed Memory (`alie-agent`):** Durable SQLite ledger with provenance tracking, explicit operator-reviewed compaction, and workspace-isolated prefix cache keys (`(workspace_id, iso_key)`).
- **Knowledge & RAG (`alie-knowledge`):** Local lexical search by default; optional `sqlite-vec` semantic retrieval and `fastembed` embeddings. Exact identifier misses abstain rather than hallucinating; `verify_active_results` filters retired/superseded records.
- **Opt-In Research:** Disabled by default (`-Research` / `enable_web`). Enforces SSRF/private-network blocking, credential-redaction checks, and untrusted-content framing.
- **Coordination (`m4_workflow.py`):** Explicit `routine-worker` / `complex-worker` modes on single-model hosts (`UltraLight` / `CPUOnly`); no silent architect substitution.

---

## 8. Security, Backup/Restore & Upgrade/Rollback

- **Security:** Windows Job Objects + restricted subprocess environment/temp directories (fail-closed classification where OS sandbox primitives are unavailable), loopback-only gateway with SHA-256 hashed keys, and SBOM/supply-chain verification (`python -m alie.cli sbom`).
- **Backup & Restore:**
  - `backup-set` / `verify-backup-set` / `restore-set` for agent and knowledge databases.
  - `backup-installation` / `verify-installation-backup` / `restore-installation` for detached staging without duplicating large verified model weights.
- **Upgrade & Rollback:**
  - `m5-stage` / `m5-select` / `m5-rollback` for verified source-package staging.
  - `retire-runtime` / `restore-retired-runtime` for reversible native runtime retirement while preserving user data.

---

## 9. Troubleshooting, Benchmarks & Known Limitations

- **Doctor Check:** Run `python -m alie.cli doctor --work <WORK_DIR>` for read-only diagnostics.
- **Quarantine Recovery:** Never delete lock/quarantine state blindly; inspect the trial directory and run `reconcile-runtime --containment-reviewed` after reviewing containment.
- **Benchmarks:** Software hot-path benchmarks and synthetic fixture tests are recorded under `audit/`; physical GPU/WDDM/8-hour soak benchmarks require execution on target hardware.
- **Known Limitations:**
  - Production qualification is **blocked** pending physical Windows/CUDA/WDDM, real 9B/35B model, live ZCode/MCP, and 8-hour soak evidence.
  - Windows Job Objects alone do not provide complete filesystem/network sandboxing; private operator-owned directories are required.
