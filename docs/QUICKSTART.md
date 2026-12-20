# v0.14.1 controlled desktop quickstart

**Not production-qualified.** Native Windows, GPU, WDDM, full models, MCP and real semantic retrieval still require qualification. Do not install on the secondary laptop or in WSL. Use a private local NTFS SSD directory, not a network share or reparse point; budget roughly 100 GB free for a full preparation, verify actual installer requirements. Review bundled upstream licenses and `INSTALL.md`.

For first installation, use the Minimal profile, a new private work directory, and the original safety gates. Do not upgrade an active installation or reuse newly governed data with older releases. From the extracted repository, in native Windows PowerShell:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install-ALIE.ps1 -Profile Minimal -InstallToolchains -ReviewedUpstream -Work D:\ALIE
```

Profiles: `Minimal` installs the worker only; `Knowledge` additionally installs knowledge/document/semantic dependencies; `Research` additionally prepares web dependencies; `DualPreparation` includes the knowledge and web dependencies and requires explicit architect selection. Example (downloads large architect artifacts but does not activate):

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install-ALIE.ps1 -Profile DualPreparation -Architect qwen4-iq4xs -InstallToolchains -ReviewedUpstream -Work D:\ALIE
```

These are wrappers around the existing installer. Reviewed embedding/reranker revisions and an MCP SDK wheel plus SHA-256 can be provided using `-EmbeddingRevision`, `-RerankerRevision`, `-McpWheel`, `-McpWheelSha256`; see `DEPLOYMENT_V013.md`. Installing optional Python dependencies is not equivalent to configuring usable semantic or research services. SearXNG is separately configured; web tools are off by default. Setup may require vendor prompts or restarts. Resolve the reported error and rerun; never delete an interrupted marker to force success.

```powershell
$py = 'D:\ALIE\venv\Scripts\python.exe'
& $py -m alie.cli version
& $py -m alie.cli doctor --work D:\ALIE --full-hashes
```

Doctor is read-only and does not assert readiness. It checks installation receipt, manifest identity, expected hardware and artifacts; full hashes can be slow. Use `INSTALL.md`, `M6_NATIVE_RUNTIME_V09.md` and `DEPLOYMENT_V013.md` for controlled hardware trials and reviewed resource measurements. Do not populate `config/peaks.template.json` with guesses. After obtaining and reviewing a valid `peaks.json`:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Start-ALIE.ps1 -Work D:\ALIE -Peaks .\peaks.json -ReviewedBudgets
```

From a second PowerShell:

```powershell
& $py -m alie.desktop_acceptance --isolated-lab --smoke --output D:\ALIE\acceptance-smoke
& $py -m alie.desktop_acceptance --isolated-lab --output D:\ALIE\acceptance-worker
```

Keep the worker isolated first. Only after separate successful physical trials and reviewed per-model budgets/settings, use the documented dual startup and acceptance options (`--dual`, `--soak-seconds 28800`). Preserve all evidence and stop on failures. `Ctrl+C` the foreground launcher for normal shutdown; never kill an unrelated process or clear a lease without verified cleanup. For remote use, forward only the authenticated gateway over a separately authorized SSH connection; no automatic firewall or IDE edits. See `OPERATIONS_V0131.md` for recovery and permissions, `MEMORY.md`, `KNOWLEDGE.md`, `RESEARCH.md` for new workflows.
