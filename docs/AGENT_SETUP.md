# Agent-Assisted One-Shot Setup (Single-System & Client-Server)

**Built for 2027 workflows:** users shouldn't have to memorize flags or read ten docs. They can simply give this repo to any coding agent (**agy**, Claude Code, Codex, Cursor, etc.) and say:

> *"Install this repo"*

The agent reads `AGENTS.md` + this guide, asks **3 short questions**, installs and verifies everything automatically, explains each step in plain English, and leaves you with a working OpenCode Web chat.

---

## Step 0 — Ask the User (3 Questions, Plain English)

Before running commands, ask:

1. **What role is this machine?**
   - **Single-system** — Ollama + ALIE Edge + OpenCode Web all run on **this PC** (`127.0.0.1`).
   - **Server (GPU host)** — this PC hosts the GPU model (Ollama on `127.0.0.1:11434`, never exposed) and ALIE Edge (`<private-ip>:8000`, Bearer auth).
   - **Client (thin laptop)** — runs **only** OpenCode Web (`127.0.0.1:4096`) streaming over Tailscale or private LAN to your server. No Python, Ollama, or GPU needed.
2. **Which model do you want? *(Skip for Client)***
   - Paste a **Hugging Face GGUF link** or an **Ollama tag** (e.g., `qwen3.5-4b-salieri:q4_k_m` for 4 GB VRAM GPUs).
3. **Which workspace folder should OpenCode open?**
   - e.g. `C:\Users\<you>\Projects\my-app` (or current folder).

> **Explain switching clearly:** Single-system and Server use separate state directories (`$HOME\.alie\single` vs `$HOME\.alie\server`), so switching later is just one `stop` + one `start` — no reinstall needed.

---

## 1. Server or Single-System Setup

### Steps the agent performs (explaining each briefly)

1. **Clone & install ALIE Edge**
   ```powershell
   git clone https://github.com/csharikrishna/alie.git
   cd alie
   .\scripts\edge\alie.ps1 install --extras test,windows
   ```
   Verify prerequisites (Python ≥ 3.11, Git, Ollama, OpenCode v1 for single-system):
   ```powershell
   .\scripts\edge\alie.ps1 doctor --mode single   # or --mode server
   ```
   Install missing system tools only with user confirmation (`winget install Ollama.Ollama` / OpenCode v1).

2. **Start Ollama (loopback-only, tuned for local GPU)**
   Quit Ollama Desktop if running, then start the server with:
   ```powershell
   $env:OLLAMA_HOST = '127.0.0.1:11434'
   $env:OLLAMA_NO_CLOUD = '1'
   $env:OLLAMA_NUM_PARALLEL = '1'
   $env:OLLAMA_FLASH_ATTENTION = '1'
   $env:OLLAMA_KV_CACHE_TYPE = 'q8_0'
   ollama serve
   ```
   > **Safety:** Never bind Ollama to `0.0.0.0`. Use `GET http://127.0.0.1:11434/api/tags` to inspect models passively.

3. **Pull or configure the requested Hugging Face model**
   - **If given an Ollama tag** (e.g. `qwen3.5-4b-salieri:q4_k_m`): confirm via `/api/tags`, or pull with `ollama pull <tag>`.
   - **If given a Hugging Face GGUF repo/file**:
     - For Ollama direct HF pull (when supported): `ollama pull hf.co/<org>/<repo>:<quant>`
     - Or download the `.gguf` locally and create a model with an explicit `num_ctx`:
       ```powershell
       @"
       FROM C:\path\to\model.gguf
       PARAMETER num_ctx 16384
       "@ | Set-Content -Encoding utf8 Modelfile
       ollama create <model-name>:q4_k_m -f Modelfile
       ```
   - Verify explicit `num_ctx` (read-only; never silently mutates an existing model):
     ```powershell
     .\.venv\Scripts\python.exe -m alie.edge.ollama_context --model <model-name> --context 16384
     ```
     Pass `--fix-ollama-ctx` during `setup` only if you want a separate alias with explicit `num_ctx`.

4. **Generate configuration for the chosen mode**

   **Option A — Single-system mode (`$HOME\.alie\single`)**
   ```powershell
   .\scripts\edge\alie.ps1 setup --mode single `
     --workspace "C:\path\to\your\workspace" `
     --model "<model-name>" `
     --context 16384 --output 1024 `
     --online --parallel-search `
     --state-dir "$HOME\.alie\single"
   ```
   Start & verify:
   ```powershell
   .\scripts\edge\alie.ps1 start single --config "$HOME\.alie\single\edge.yaml"
   .\scripts\edge\alie.ps1 status --config "$HOME\.alie\single\edge.yaml"
   ```
   Launch OpenCode Web using the printed `opencode.alie.json` path (loads on `http://127.0.0.1:4096`).

   **Option B — Client-server mode (`$HOME\.alie\server`)**
   - Pick a private IPv4 (`tailscale ip -4` recommended, or RFC1918 LAN IP).
   - Create a **DPAPI-encrypted** bearer key (never commit or put plaintext in YAML/JSON):
     ```powershell
     $keyFile = Join-Path $HOME '.alie\edge-key.dpapi'
     New-Item -ItemType Directory -Force (Split-Path $keyFile) | Out-Null
     $rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
     $bytes = New-Object byte[] 32; $rng.GetBytes($bytes)
     $plain = [Convert]::ToBase64String($bytes).TrimEnd('=').Replace('+','-').Replace('/','_')
     (ConvertTo-SecureString $plain -AsPlainText -Force) | ConvertFrom-SecureString | Set-Content -LiteralPath $keyFile
     ```
   - Generate paired server + laptop configs (keeps credentials out of generated files):
     ```powershell
     $secret = (Get-Content -LiteralPath $keyFile -Raw).Trim() | ConvertTo-SecureString
     try {
       $env:ALIE_EDGE_API_KEY = [System.Net.NetworkCredential]::new('', $secret).Password
       .\scripts\edge\alie.ps1 setup --mode server `
         --workspace "$HOME\.alie\remote-project" `
         --model "<model-name>" `
         --bind-host <SERVER_PRIVATE_IP> `
         --context 16384 --output 1024 `
         --auth --online --parallel-search `
         --state-dir "$HOME\.alie\server"
     } finally {
       Remove-Item Env:ALIE_EDGE_API_KEY -ErrorAction SilentlyContinue
       $secret.Dispose()
     }
     ```
   - Allow **only** the client IP on TCP `8000` (never `11434`):
     ```powershell
     New-NetFirewallRule -DisplayName 'ALIE Edge private peer' -Direction Inbound `
       -Action Allow -Protocol TCP -LocalPort 8000 -LocalAddress <SERVER_PRIVATE_IP> `
       -RemoteAddress <CLIENT_PRIVATE_IP> -Profile Private
     ```
   - Start & verify:
     ```powershell
     .\scripts\edge\alie.ps1 start server --config "$HOME\.alie\server\edge.yaml" --key-file "$HOME\.alie\edge-key.dpapi"
     .\scripts\edge\alie.ps1 status --config "$HOME\.alie\server\edge.yaml" --key-file "$HOME\.alie\edge-key.dpapi"
     ```

5. **Print the Connection Card for the user**
   Give the user these exact values (and tell them to transfer the API key securely, e.g. password manager — never commit to Git):
   - **Mode:** `single-system` or `client-server`
   - **Server URL:** `http://<SERVER_PRIVATE_IP>:8000/v1` (or `http://127.0.0.1:8000/v1`)
   - **Model ID:** `<exact model tag>`
   - **Project ID:** `<x-alie-project-id from generated opencode JSON>`
   - **API Key:** `<generated bearer key — store on client with DPAPI, do not commit>`
   - **Client files to copy** (client-server only): `opencode.laptop-remote.json` + `scripts/edge/Start-OpenCode-Laptop.ps1`

---

## 2. Client Laptop Setup (No Python, No Ollama, No GPU)

### Copy-paste prompt for your agent (Laptop)
> Set up this laptop as an **ALIE Edge client** using OpenCode Web.
> Follow section 2 of `docs/AGENT_SETUP.md`.
> Server URL: `http://<SERVER_PRIVATE_IP>:8000/v1`, Model ID: `<model-name>`, Project ID: `<project-id>`.
> Ask me for the API key securely (save it with Windows DPAPI), verify `/ready`, and launch OpenCode Web on `http://127.0.0.1:4096`.

### Steps the agent performs

1. Ensure **OpenCode v1** is installed (`opencode --version` shows `1.x.x`).
2. Copy `opencode.laptop-remote.json` and `scripts/edge/Start-OpenCode-Laptop.ps1` (or clone the repo and use `scripts/edge/alie.ps1 start client`).
3. Store the server's bearer key locally with Windows DPAPI:
   ```powershell
   $keyFile = Join-Path $HOME '.alie\edge-key.dpapi'
   New-Item -ItemType Directory -Force (Split-Path $keyFile) | Out-Null
   $secret = Read-Host 'Paste ALIE bearer key from server' -AsSecureString
   $secret | ConvertFrom-SecureString | Set-Content -LiteralPath $keyFile
   $secret.Dispose()
   ```
4. Launch (automatically checks `/ready` with no proxy/redirect and opens OpenCode Web on `http://127.0.0.1:4096`):
   ```powershell
   .\scripts\edge\alie.ps1 start client `
     -Profile .\opencode.laptop-remote.json `
     -Workspace "C:\path\to\your\code" `
     -KeyFile "$HOME\.alie\edge-key.dpapi"
   ```

---

## 3. Switching Between Single-System & Client-Server Modes

Because each mode keeps its own isolated state directory (`$HOME\.alie\single` vs `$HOME\.alie\server`), switching takes **one stop + one start** without overwriting configs or losing project memory:

```powershell
# Switch from single-system -> client-server host
.\scripts\edge\alie.ps1 stop --state-dir "$HOME\.alie\single"
.\scripts\edge\alie.ps1 start server --config "$HOME\.alie\server\edge.yaml" --key-file "$HOME\.alie\edge-key.dpapi"

# Switch from client-server host -> single-system
.\scripts\edge\alie.ps1 stop --state-dir "$HOME\.alie\server"
.\scripts\edge\alie.ps1 start single --config "$HOME\.alie\single\edge.yaml"
```

---

## Quick Reference

- Health / status: `.\scripts\edge\alie.ps1 status`
- Logs: `.\scripts\edge\alie.ps1 logs --lines 100`
- Troubleshooting: [TROUBLESHOOTING.md](./TROUBLESHOOTING.md)
- Detailed remote security & firewall notes: [REMOTE_WORKSTATION.md](./alie_edge/REMOTE_WORKSTATION.md)
- Same-machine split rehearsal: [SAME_MACHINE_REHEARSAL.md](./alie_edge/SAME_MACHINE_REHEARSAL.md)
