# Private RTX host + thin OpenCode laptop

**First qualify this dataflow on one machine:** follow [SAME_MACHINE_REHEARSAL.md](SAME_MACHINE_REHEARSAL.md) on the GTX 1650 before exposing even a private-network listener. Both modes share the same strict workstation settings and pin the exact model/output budget.

Run inference and retrieval on a Windows desktop with an NVIDIA GPU; keep the editor, files, Git, approvals and shell tools on the laptop. No Python, Ollama, ALIE, Docker or GPU model is needed on the laptop.

```text
Laptop (local files + OpenCode Web on 127.0.0.1:4096)
  -> authenticated HTTP/SSE inside private LAN or Tailscale
RTX host (ALIE Edge on the chosen private IP:8000)
  -> governor / strict tool schema budget / scoped FTS5 memory
  -> automatic Web-RAG + optional anonymous Parallel MCP, compact evidence
  -> Ollama on 127.0.0.1:11434 -> GPU
```

Prefer **Tailscale**; its [WireGuard transport is encrypted](https://tailscale.com/docs/concepts/tailscale-encryption). Plain LAN HTTP is **not encrypted**: use it only on a trusted, isolated LAN. Never forward either port on a router, create a public tunnel, enable Tailscale Funnel or expose Ollama. This is a trusted single-user workstation, not a multi-tenant internet service. The bearer key protects Edge; it is not a replacement for network isolation. External search is explicitly opt-in and sends filtered public search queries to external providers, not a guarantee that all requests stay offline.

## 1. Host prerequisites (once)

Install Python 3.11+, Ollama and current NVIDIA drivers on the desktop. Clone ALIE there, create a venv, and from the repo root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[windows]'
```

In a separate terminal, quit Ollama Desktop first if present and start its server with explicit settings:

```powershell
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_NO_CLOUD = '1'
$env:OLLAMA_NUM_PARALLEL = '1'
$env:OLLAMA_FLASH_ATTENTION = '1'
$env:OLLAMA_KV_CACHE_TYPE = 'q8_0'
ollama serve
```

Use an already installed local model with native tool calls and an explicit Modelfile `num_ctx` at least as large as the chosen context. Start with 16,384 tokens and 1,024 output on an untested model, then tune. See `ollama list`, `ollama show --modelfile <model>` and the sweep below. Setup and launch passively check `/api/tags` and `/api/show`; they do not load a model, download it or mutate it. If an explicit context is missing, rerun setup with `--fix-ollama-ctx` only if you want a separate local alias; it never overwrites the original.

## 2. Network and persistent key (once)

Use a stable Tailscale IPv4 for the desktop (run `tailscale ip -4` on both devices), or a stable RFC1918 LAN address. Allow only the intended laptop to connect using tailnet access controls and Windows Firewall. Confirm the local address and adapter, e.g. `Get-NetIPAddress -AddressFamily IPv4`, `Get-NetConnectionProfile`, `Get-NetAdapter`. From an elevated PowerShell on the host, enter the verified addresses; for trusted LAN:

```powershell
$hostIP = Read-Host 'Host private IPv4'
$laptopIP = Read-Host 'Laptop private IPv4'
New-NetFirewallRule -DisplayName 'ALIE Edge private peer' -Direction Inbound `
  -Action Allow -Protocol TCP -LocalPort 8000 -LocalAddress $hostIP `
  -RemoteAddress $laptopIP -Profile Private
```

For Tailscale only, use the exact Tailscale adapter alias and profile reported by the commands above, additionally restricting `-InterfaceAlias`, `-LocalAddress` and `-RemoteAddress` to those two tailnet IPs. If Windows classifies that adapter as Public, scope the rule to **that adapter and those IPs only**, never a general Public-profile allow rule. Review existing inbound rules for accidental broad allows; no inbound rule for 11434. See [Microsoft firewall cmdlet](https://learn.microsoft.com/powershell/module/netsecurity/new-netfirewallrule). These scripts do not create or modify firewall rules.

Generate a high-entropy URL-safe key (at least 32 random bytes) in a password manager; enter the same key separately on both machines. For one-command subsequent launches, store a **Windows DPAPI-encrypted** copy locally under your own Windows account:

```powershell
$keyFile = Join-Path $HOME '.alie\edge-key.dpapi'
New-Item -ItemType Directory -Force (Split-Path $keyFile) | Out-Null
$secret = Read-Host 'ALIE bearer key (from password manager)' -AsSecureString
$secret | ConvertFrom-SecureString | Set-Content -LiteralPath $keyFile
$secret.Dispose()
```

Run this on each machine independently; DPAPI files are machine/user-specific, not portable. Do not copy DPAPI files, place keys in Git, use `setx`, or pass plaintext keys through command arguments. The launchers can also use an existing process-only `ALIE_EDGE_API_KEY`. OpenCode and its local child processes may inherit this environment variable, so review shell approvals and use only trusted workspaces. Rotate the key by replacing both local encrypted files and restarting both processes.

## 3. Generate the paired config on the host (once per project/profile)

On the desktop, create an existing, dedicated folder as a stable project identity (it need not contain the laptop's code). With `$hostIP` set to the actual private IPv4 and `$keyFile` as above:

```powershell
$project = Join-Path $HOME '.alie\remote-project'
New-Item -ItemType Directory -Force $project | Out-Null
$model = Read-Host 'Exact installed Ollama model tag'
$secret = (Get-Content -LiteralPath $keyFile -Raw).Trim() | ConvertTo-SecureString
try {
    $env:ALIE_EDGE_API_KEY = [System.Net.NetworkCredential]::new('', $secret).Password
    .\.venv\Scripts\python.exe -m alie.edge.setup --workspace $project --model $model `
      --bind-host $hostIP --auth --online --parallel-search --context 16384 --output 1024 `
      --state-dir "$HOME\.alie\remote-v1"
} finally {
    Remove-Item Env:ALIE_EDGE_API_KEY -ErrorAction SilentlyContinue
    $secret.Dispose()
}
```

The command prints a pair of paths: `edge.yaml` and `opencode.laptop-remote.json`. It refuses overwrite and keeps both files free of plaintext credentials. It automatically enables strict six core tools, compact recognized tool descriptions, automatic Web-RAG, scoped SQLite memory, no-thinking factual research, reasoning-only final recovery and the lean coding agent. Parallel search is an explicit opt-in, with existing deadlines and fallback providers; no paid API is required. The project ID is a stable opaque label for the host memory store; no code files are synchronized. OpenCode's native session header scopes conversations; no static shared session is created. Use separate projects/configs if you need distinct memory scopes.

The bind is an explicit private IPv4 by default. If you really need all-interface listening, setup allows `--bind-host 0.0.0.0 --advertise-host <private-ip>` and the host launcher requires `-AllowWildcard`. Prefer specific-IP binding; the wildcard is unsafe without exact firewall/interface restrictions. Public addresses, hostnames and IPv6 are deliberately not accepted by this workflow. The remote gateway also requires a key at configuration validation, with auth on readiness, status, dashboard, inference and memory; remote API docs are disabled. Browser CORS is not opened: the laptop OpenCode **server** connects to Edge, not a cross-origin browser fetch.

## 4. Start the host (one command)

Ollama must already be running, configured as above. Use the exact generated YAML path printed by setup (profile is found beside it):

```powershell
.\scripts\edge\Start-ALIE-Host.ps1 -Config '<generated-edge.yaml>' -KeyFile $keyFile
```

The launcher rejects externally listening Ollama, missing keys, mismatched profiles and unverified model context. It prints the endpoint and starts Edge in the foreground. Uvicorn readiness verifies Ollama reachability, while actual prompts still go through existing size/context guards, resource reserves, bounded single-generation queue, SSE keepalive and disconnect cleanup. No reserve has been reduced. Ctrl+C stops Edge without stopping Ollama.

## 5. Start the laptop (one command)

Install [OpenCode](https://opencode.ai/docs/) only (the generated profile targets the v1 Web client). Copy only the generated laptop JSON and `scripts/edge/Start-OpenCode-Laptop.ps1` to a directory on the laptop, and create its independent DPAPI key as above. Stop any old laptop Ollama/Edge processes if you want no local inference GPU allocation.

```powershell
.\Start-OpenCode-Laptop.ps1 -Profile .\opencode.laptop-remote.json `
  -Workspace 'C:\path\to\your\code' -KeyFile "$HOME\.alie\edge-key.dpapi"
```

The wrapper checks a private literal endpoint, project ID and env-key reference, runs the authenticated readiness probe without proxy or redirect handling, loads `OPENCODE_CONFIG_CONTENT` only for the child process, and starts `opencode web --hostname 127.0.0.1 --port 4096`. Open http://127.0.0.1:4096. All coding tools still run locally on the laptop with read/glob/grep allowed, edits/write/bash approval-gated, and external-directory access denied. Web retrieval is server-side; the synthetic Thinking trace shows research stages and evidence where supported by OpenCode (the optional local Python research tool and browser panel are not installed). This is not a claim that the display/browser uses zero GPU: **model inference** runs exclusively on the host.

Verify from the laptop: `Test-NetConnection $hostIP -Port 8000` should succeed; `Test-NetConnection $hostIP -Port 11434` should fail. GET `/ready` without a key should return 401, and with the correct bearer and project should return 200 when ready. Use a simple coding turn with an approved edit, then a current-fact question, then cancel a long generation and submit another. Check authenticated Edge `/status` and `/metrics` from a trusted client on the host; compare actual native usage and time to first token with direct Ollama on the host. Resource pressure can skip optional retrieval or reject inference rather than risking an OOM.

## 6. Tune the RTX 3060 (12 GiB VRAM)

There is no measured RTX 3060 speed claim here. First use the verified 4B family as a baseline, then test a local tool-capable 9B–14B Q4 model that actually fits with its KV cache, reserve, and Windows desktop overhead. Quantization/model architecture and context change the fit; 64K may spill or be unsuitable. Use Q8 KV and single parallel generation initially. Keep RAM/VRAM and thermal thresholds intact.

Stop Edge and other inference clients during the sweep; it calls Ollama directly and changes the loaded context temporarily, not the Modelfile. Observe temperatures continuously during long requests (the script probes before and after rows, not in-flight); stop if pressure or thermal limits are reached. Start with the smaller rows, only try 64K once smaller rows are stable:

```powershell
.\.venv\Scripts\python.exe scripts/edge/sweep_context.py --model $model `
  --matrix '16384:4096:512,16384:12288:1024,32768:8192:1024,32768:24576:2048,65536:16384:1024,65536:49152:2048' `
  --restore-ctx 16384 --out-dir benchmarks/rtx3060_sweep   # created on run; not pre-checked-in
```

The checked-in [GTX 1650 sweep](../../benchmarks/gtx1650_sweep/sweep_results.md) revealed ~28 tokens per repeated filler line and ~63 header/template tokens; the new defaults use 28 and 65 respectively. Actual native `prompt_eval_count` is authoritative. Calibrate any different tokenizer/template using two short safe rows: estimate per-line cost from the difference in measured prompt counts divided by the difference in generated line counts, then estimate overhead as measured count minus line count times that cost. Pass `--tokens-per-line` and `--prompt-overhead-tokens`. Rows deviating by more than max(64 tokens, 5%) or reporting an unexpected loaded context are marked `target_mismatch` and must not be treated as matched benchmarks. Requested output is a cap, not a guarantee of generated length. Cache reuse affects measured prefill. Compare cold and warm runs separately and pick the smallest context that fits real OpenCode payloads and output, ideally 100% GPU, with stable VRAM/RAM and temperature. Re-generate in a fresh state directory and verify the selected model's explicit `num_ctx` before launch.

## 7. Roll back

Ctrl+C both launchers. The laptop restores its previous process configuration on exit; keep the old local profile and run it with the existing local profile switcher or local setup. No local profile or workspace is overwritten. The host keeps its model and memory; remove the dedicated firewall rule if no longer used: `Remove-NetFirewallRule -DisplayName 'ALIE Edge private peer'`. Do not expose Ollama as part of rollback.
