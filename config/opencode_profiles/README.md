# OpenCode Profiles (`config/opencode_profiles/`)

Static OpenCode v1 profile templates for switching between direct Ollama, ALIE Edge, and remote thin-laptop setups.

> **Recommended for new setups:** Generate an isolated profile with `alie-edge setup` (or `python -m alie.edge.setup`) instead of copying static files directly. Generated profiles lock `project_id`, configure `x-alie-project-id` / `x-opencode-session-id`, and isolate `OPENCODE_CONFIG_DIR`.

## Profile Matrix

| File | Provider ID | Auth | Mode | Purpose |
|---|---|---|---|---|
| `opencode.laptop-remote.json` | `alie` | Bearer (`ALIE_EDGE_API_KEY`) | Edge remote | Thin-laptop client schema matching `alie.edge.setup` (recommended reference) |
| `opencode.profile-a-direct-online.json` | `ollama` | None | Direct + Search MCP | Legacy baseline bypassing Edge (instant rollback) |
| `opencode.profile-b-direct-offline.json` | `ollama` | None | Direct offline | Legacy offline baseline bypassing Edge |
| `opencode.profile-c-edge-online.json` | `ollama` | None | Edge + Search MCP | Legacy Profile C template (hardcodes `qwen3.5-4b-salieri:q4_k_m`) |
| `opencode.profile-d-edge-offline.json` | `ollama` | None | Edge offline | Legacy Profile D low-VRAM template |

## Switching Legacy Profiles
```powershell
.\scripts\edge\Switch-OpenCodeProfile.ps1 -Profile B -Workspace "C:\path\to\your\workspace"
```

Note: Profiles A–D use the legacy `ollama` provider ID with `mcp: ["search"]` and hardcoded `qwen3.5-4b-salieri:q4_k_m`. For strict six-tool profiles, backend `AdaptiveWebRAG` (`mcp: {}`), and authenticated scoping, use `alie-edge setup`. See [docs/CONFIGURATION.md](../../docs/CONFIGURATION.md) and [docs/alie_edge/RUNTIME_EFFICIENCY.md](../../docs/alie_edge/RUNTIME_EFFICIENCY.md).
