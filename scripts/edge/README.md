# `scripts/edge/` — ALIE Edge Windows Scripts

PowerShell launchers, health probes, and context-sweep utilities for ALIE Edge on Windows.

## Recommended Entrypoint
Use the unified wrapper [`alie.ps1`](./alie.ps1), which dispatches to `.venv\Scripts\python.exe -m alie.edge.cli` (and keeps a pure-PowerShell `start client` path delegating to `Start-OpenCode-Laptop.ps1` so thin laptops need no Python):

```powershell
.\scripts\edge\alie.ps1 doctor --mode single
.\scripts\edge\alie.ps1 setup --mode single --workspace "C:\path\to\workspace"
.\scripts\edge\alie.ps1 start single --config "$HOME\.alie\edge\edge.yaml"
.\scripts\edge\alie.ps1 status
.\scripts\edge\alie.ps1 stop
```

## Script Inventory

| Script | Purpose |
|---|---|
| `_Common.ps1` | Shared helpers: DPAPI `-KeyFile` loader, `.venv` Python resolver, `/api/tags` URL normalizer |
| `alie.ps1` | Unified CLI wrapper (`install`, `doctor`, `setup`, `start`, `stop`, `restart`, `status`, `logs`, `test`, `update`) |
| `Start-ALIE-Edge.ps1` | Local Edge launcher (background by default; writes PID + metadata + logs) |
| `Stop-ALIE-Edge.ps1` | Identity-verified stop (checks PID cmdline matches `alie.edge`, never kills by port/name) |
| `Test-ALIE-EdgeHealth.ps1` | Probes `/health`, `/ready`, `/v1/models`, passive `/api/tags`, GPU/RAM (supports `-KeyFile`/`-ProjectId`, exits non-zero on failure) |
| `Switch-OpenCodeProfile.ps1` | Copies static legacy Profiles A/B/C/D into a workspace's `opencode.json` |
| `Start-ALIE-Host.ps1` | Foreground private-network RTX host launcher (DPAPI `-KeyFile`, loopback-only Ollama check) |
| `Start-OpenCode-Laptop.ps1` | Pure-PowerShell thin-laptop launcher (no Python required) |
| `Start-Aider-ALIE.ps1` | Launch Aider's browser GUI (`--browser`) wired to ALIE Edge (`--edit-format diff`, `--map-tokens 512`, `--no-auto-commits`) |
| `Setup-ALIE-Sandbox.ps1` | Create/remove restricted non-admin Windows user (`alie-sandbox`) + `C:\ALIE_Sandbox` (requires Admin PowerShell) |
| `Start-ALIE-Rehearsal.ps1` | Wrapper for `python -m alie.edge.rehearsal` |
| `sweep_context.py` | Direct Ollama context/input/output benchmark sweep (stop Edge first) |

See [docs/TROUBLESHOOTING.md](../../docs/TROUBLESHOOTING.md) and [docs/API_REFERENCE.md](../../docs/API_REFERENCE.md) for diagnostics and flags.
