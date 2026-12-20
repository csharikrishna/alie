# v0.16-dev5: operational resilience and security

This is a development checkpoint. It does not authorize a production configuration. All paths and receipts are operator-owned. Physical Windows, CUDA, live ZCode, MCP and public acquisition qualification remain outside this run. Do not execute a package merely because it contains its own checksum.

## Managed detached lab and explicit restart

Use an installed, reviewed worker profile or measured `peaks` record, as for the existing foreground lab. In a prepared environment:

```powershell
python -m alie.cli start --work D:\ALIE --profile recommended.profile.json --worker-settings recommended.worker-settings.json --reviewed-budgets --detached --wait-seconds 90
python -m alie.cli status --work D:\ALIE
python -m alie.cli stop --work D:\ALIE --wait-seconds 30
python -m alie.cli restart --work D:\ALIE --run-id <observed-run-id> --profile recommended.profile.json --worker-settings recommended.worker-settings.json --reviewed-budgets --wait-seconds 90
```

The detached controller owns the same installation lock and native runtime safety gates as foreground startup. The one-time client API key is transferred via stdin, not argv or inherited environment, and returned to the requesting CLI only after its own controller records startup. Keep stdout private; do not redirect the response to a shared log. Controller presence is not a complete health check. The child uses the existing native runtime, not a new daemon or separate model engine. No automatic restart/replay, PID-based termination or recovery of uncertain side effects is permitted. An unconfirmed startup requires `status` and cooperative `stop` or the existing reviewed `reconcile-runtime` operation. Restart checks the exact prior run, validates the new input shape, waits for confirmed cooperative shutdown and the old process to exit, then launches a fresh reviewed lab. Actual runtime/host compatibility is rechecked by startup; a syntactically valid but incompatible profile can still fail startup. Native Windows detached execution is not qualified; real subprocess protocol tests use controlled workers. A returned key is not a production credential. Direct source execution requires a trusted local Python environment.

## Reversible runtime retirement (not full uninstall)

```powershell
python -m alie.cli retirement-plan --work D:\ALIE
python -m alie.cli retire-runtime --work D:\ALIE --expected <plan-sha256> --offline-reviewed
python -m alie.cli restore-retired-runtime --work D:\ALIE --expected <plan-sha256> --offline-reviewed
```

Stop all relevant writers and native lab processes before proceeding. The read-only plan verifies both executable groups and binds the request to the install receipt. Retirement writes intent before moving verified `runtime` and `swap` directories to `retired-native/<plan-digest>/`. It does not delete anything, reclaim storage, remove dependencies, clear user configuration or touch models, agent/knowledge databases, repositories or backups. Setup, ordinary start and calibration refuse an unresolved retirement. If interrupted, obtain the current plan again and resume retirement or explicitly restore it. Both paths reverify native byte inventories; unexpected or missing files fail closed. Restoration publishes evidence before removing the blocking marker. The filesystem rename and journal behavior are tested with injected interruption, not sudden power-loss qualification. No automatic runtime activation.

## Installation recovery of a reviewed worker configuration

```powershell
python -m alie.cli backup-installation --work D:\ALIE --entries db-entries.json --destination D:\Recovery\installation-1 --profile recommended.profile.json --worker-settings recommended.worker-settings.json --offline-reviewed
python -m alie.cli verify-installation-backup --source D:\Recovery\installation-1 --expected <manifest-sha256>
python -m alie.cli restore-installation --source D:\Recovery\installation-1 --destination D:\Recovery\restored-1 --expected <manifest-sha256> --offline-reviewed
```

Use the existing explicit database entries format. The optional profile/settings are validated, canonicalized and bound to the saved worker manifest, host hash, recipe and positive reviewed budgets. They are stored as `metadata/reviewed.worker.profile.json` and, if selected, `metadata/reviewed.worker.settings.json`. A mismatch rejects backup before publication. Restoration is detached evidence only. No secrets, active leases, arbitrary configuration, weights or binaries are included. Saved native manifests are verified against the current reviewed catalog and receipt. This release does not implement arbitrary historical-catalog or recipe migrations; retain the matching release and independently reviewed artifact identities for older backups.

## Clean release verification

Run a trusted verifier from a separately trusted checkout or installation, not from an untrusted target tree. For example:

```powershell
python -B -m alie.cli verify-release --source D:\Review\extracted --manifest D:\Review\extracted\release.manifest.json --expected <independently-trusted-digest>
```

The clean-tree verifier rejects extra files outside the source whitelist, including hidden bytecode and native modules. `release.manifest.json` may be included only if it matches the verified manifest. Detached public key and signature inputs should be outside the target tree. Ed25519 verification still requires an independently trusted key digest and uses the existing cryptographic library. No owner signature was created. The filtered `inventory()` function remains useful for developer checkouts; it is not the clean release trust boundary. Use `-B` when inspecting a clean trusted source tree to avoid creating unlisted bytecode. Staging copies only whitelisted verified source; selection verifies its exact staged inventory. Do not confuse offline source selection with an installed-runtime upgrade.

## Knowledge worker and parser boundaries

- The worker starts with Python isolated mode (`-I -B`), a private working directory, explicit trusted ALIE source root and minimal environment. Application API keys, proxy settings and caller `PYTHONPATH` are not inherited. Private HOME/cache/temp locations reduce incidental access to per-user settings. Windows LOCALAPPDATA is retained solely for the existing shared resource-gate location and is not a filesystem isolation boundary. The caller supplies its pre-spawn PID and creation time; the worker checks that exact parent and monitors abandonment. Linux child file output has a hard 16 MiB + 4 KiB RLIMIT_FSIZE, in addition to the existing 16 MiB application output limit. This cap applies to files written by the child, not a total disk quota. Native Windows memory admission is preserved.
- Binary document parsing on Linux additionally requires `libseccomp.so.2`. The existing parser address-space cap is hard-limited, and the syscall filter synchronizes threads and denies selected socket, process creation/exec, ptrace and io_uring operations. Unsupported or failed enforcement refuses binary parsing instead of silently dropping the restriction. The actual Linux tests verify `EPERM` for socket creation, subprocess launch and fork, and exercise actual PDF, DOCX, XLSX and PPTX parsing. This is **not** a full sandbox: arbitrary filesystem reads/writes under the existing user, other syscalls, privileged attackers and malicious native libraries are not comprehensively constrained. On Windows the existing Job Object restricts parser memory and child count; OS network/filesystem restriction is not yet implemented. Search/fetch workers require controlled network access and do not receive the binary parser's socket-denial filter. No browser automation enabled.
- Local source, repository tracked files, JSON controls and retrieval assets reject hard links as well as previous symlink/reparse checks. This is static verification of operator-owned paths, not protection against concurrent hostile filesystem mutation. Office special archive members are rejected. Low-level UTF-8 decoder exceptions retain compatibility; bounded input file reads report invalid encoding as a contract failure.
- Vulnerability scanner summaries reject duplicate normalized dependency names and invalid skipped rows. `pip-audit` remains optional; scanner results are not fabricated and do not cover native binary vulnerabilities.

References for the adopted native mechanisms: Python isolated mode (https://docs.python.org/3.13/using/cmdline.html), libseccomp initialization (https://man7.org/linux/man-pages/man3/seccomp_init.3.html), rule creation (https://man7.org/linux/man-pages/man3/seccomp_rule_add.3.html), and kernel filter loading (https://man7.org/linux/man-pages/man3/seccomp_load.3.html).

## Remaining scope

Phase 3 is not frozen: automatic supervised restart policies, full installation-slot upgrade/rollback, broader migrations, recovery of arbitrary configuration/release state, full repair/uninstall and retention scheduling remain open. Phase 4 still needs Windows filesystem/network isolation, actual vulnerability and native dependency scans, publisher signing identity, multilingual syntax, advanced semantic memory/research, and live ZCode/MCP. Prior Phase 1 and 2 automatic calibration/installation gaps remain. No physical qualification or production approval is inferred from software tests.
