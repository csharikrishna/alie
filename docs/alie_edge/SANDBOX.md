# Running OpenCode Web in a Sandbox (Windows 11)

ALIE Edge + OpenCode already apply **app-level guardrails** (`external_directory: "deny"`, and `edit`, `write`, `bash` all set to `"ask"`). Those stop mistakes before approval, **but once you click Approve on a `bash` command, PowerShell runs as your Windows user**.

For real OS-level protection on Windows 11, choose the option that matches your RAM budget.

---

## Sandbox Options Compared

| Option | Isolation Strength | Extra RAM | Best For |
| :--- | :--- | :--- | :--- |
| **Dedicated folder + Git** | Soft (workspace rollback only) | `0 MB` | Normal daily coding when you read every approval |
| **Restricted Windows user (`alie-sandbox`)** | **Strong** (blocks your personal files, cookies, SSH keys) | `~0 MB` | **Recommended on 16 GB laptops (GTX 1650)** |
| **Docker / DevContainer** | **Very strong** (only one mounted project folder exists inside container) | `~1–2 GB` | Great once inference moves to an **RTX 3060 host** |
| **Windows Sandbox / VM** | **Maximum** (disposable OS wiped on close) | `~2–4 GB` | Running untrusted repos or risky scripts |

---

## Recommended: Restricted Local Windows User (`alie-sandbox`)

Uses zero extra RAM/VRAM while giving real Windows NTFS permission isolation:

```text
Main Windows User (Admin/Owner)          Restricted User (alie-sandbox)
  ├── Ollama      127.0.0.1:11434          ├── OpenCode Web  127.0.0.1:4096
  ├── ALIE Edge   127.0.0.1:8000  ◄──────  ├── Workspace     C:\ALIE_Sandbox
  └── Personal files (BLOCKED)             └── Cannot read C:\Users\<you>
```

### 1. Set up once (Administrator PowerShell)

Run the helper script from the repository root:

```powershell
.\scripts\edge\Setup-ALIE-Sandbox.ps1 `
  -OpenCodeProfile "$HOME\.alie\research-v2\ws-3c0ba3b4fb265a3c564cff47\opencode.alie.json"
```

What it does:
- Prompts interactively for a password (never hardcoded, never logged).
- Creates standard local user `alie-sandbox` (member of `Users` only — **never** `Administrators`; aborts if already in `Administrators`).
- Creates `C:\ALIE_Sandbox` and grants Modify access to `alie-sandbox` via `icacls`.
- Copies your **non-secret** OpenCode profile into `C:\ALIE_Sandbox\opencode.json` (never overwrites an existing file).

### 2. Daily launch

1. Keep **Ollama** (`127.0.0.1:11434`) and **ALIE Edge** (`127.0.0.1:8000`) running on your normal account as usual. Loopback TCP works across local Windows users.
2. From a normal PowerShell window, open a shell as `alie-sandbox`:
   ```powershell
   runas /user:alie-sandbox "powershell.exe"
   ```
3. Inside the `alie-sandbox` PowerShell window:
   ```powershell
   Set-Location "C:\ALIE_Sandbox"
   opencode web --hostname 127.0.0.1 --port 4096
   ```
   *(If ALIE Edge Bearer auth is enabled, set `$env:ALIE_EDGE_API_KEY` only inside that session — never save plaintext keys in `C:\ALIE_Sandbox`.)*

### 3. Verify isolation

Inside the `alie-sandbox` PowerShell window, run:

```powershell
Get-ChildItem "C:\Users\<your-windows-username>\Documents"
```

Expected result: **`Access to the path ... is denied.`**

### 4. Remove / Roll back

From an **Administrator PowerShell** window:

```powershell
.\scripts\edge\Setup-ALIE-Sandbox.ps1 -Remove
```

This removes the `alie-sandbox` local user while preserving `C:\ALIE_Sandbox` so you never lose files unexpectedly.

---

## Security Limits (Be Honest)

- A restricted Windows user protects your personal profile (`C:\Users\<you>`) and prevents admin changes, **not** public-network egress or damage inside `C:\ALIE_Sandbox`.
- World-writable folders outside `C:\Users` may still be readable by standard Windows users.
- Keep `edit`, `write`, and `bash` set to `"ask"` in OpenCode even inside the sandbox.
- Never copy secrets, SSH keys, browser profiles, or `.env` files into `C:\ALIE_Sandbox`.
- On thin laptops connected to a remote RTX 3060 host, consider **Docker** (mounting only one project folder) or **Windows Sandbox** since the laptop is no longer spending RAM/VRAM on inference.

---

## Related Docs

- [Agent One-Shot Setup](../AGENT_SETUP.md)
- [Troubleshooting](../TROUBLESHOOTING.md)
- [Security Contract](../SECURITY.md)
- [Documentation Index](../INDEX.md)
