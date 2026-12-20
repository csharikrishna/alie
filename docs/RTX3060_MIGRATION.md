# ALIE v0.4.x — RTX 3060 Migration Guide (Section 7)

This guide covers migrating an existing ALIE lab (from `UltraLight` / GTX 1650) to an **RTX 3060 (12 GB VRAM, SM86)** host running the **9B worker** (`Ornith-1.5-9B-Q6_K.gguf`).

---

## 1. Migration Principles

1. **Zero Hardcoded Machine Paths or Keys:** Never copy `install.json`, `native.key`, `auth.yaml`, `lab.json`, or `recommended.profile.json` from another machine. All paths use `-Work` (e.g. `$env:LOCALAPPDATA\ALIE\v0.40` or a private SSD path), and ZCode configs reference `${ALIE_CLIENT_KEY}`.
2. **Independent Calibration:** Native runtime binaries (`llama-server.exe`), CUDA architecture (`SM86` vs `SM75`), and VRAM/WDDM peaks are **host-bound** (`fingerprint(host, gpu)`). Always run fresh `calibration-profiles` and `calibrate` on the target RTX 3060 machine.
3. **Preserve User Data:** Migrate only your agent and knowledge databases using `backup-set` / `restore-set` or `migrate-copy`.

---

## 2. Step-by-Step Migration

### Step 1: Back Up User Data on the Source Machine

Ensure any running ALIE lab is stopped (`python -m alie.cli stop --work <SOURCE_WORK>`), then create a verified backup set of your agent and knowledge databases:

```powershell
python -m alie.cli backup-set --entries .\backup-entries.json --destination .\alie-user-backup --offline-reviewed
python -m alie.cli verify-backup-set --source .\alie-user-backup --expected <MANIFEST_SHA256>
```

### Step 2: Verify Hardware on the Target RTX 3060 Machine

```powershell
python -m alie.cli hardware-profiles
python -m alie.cli setup-plan --work "$env:LOCALAPPDATA\ALIE\v0.40" --worker-model worker
```

Confirm:
- The original RTX 3060 managed-runtime candidate is eligible; a VRAM tier alone does not authorize a runtime.
- Official NVIDIA display driver is installed (`nvidia-smi` succeeds).

### Step 3: Install on the RTX 3060 Machine

```powershell
# Balanced (9B worker, 8K/16K contexts)
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install-ALIE.ps1 `
  -Profile Balanced -ConfigureZCode -ReviewedUpstream

# Or Performance (9B worker, 8K/16K/32K contexts, optional Knowledge/Architect)
powershell -NoProfile -ExecutionPolicy Bypass -File .\Install-ALIE.ps1 `
  -Profile Performance -Knowledge -ConfigureZCode -ReviewedUpstream
```

- If reusing pre-downloaded `Ornith-1.5-9B-Q6_K.gguf`, place it in `<WORK>\artifacts\` and run `setup-plan` to verify its SHA-256 before running `Install-ALIE.ps1`.
- Pass `-InstallToolchains` only if you want WinGet to install missing `CMake`, `Go`, `VS 2022 Build Tools`, or `CUDA Toolkit`.

### Step 4: Restore User Data

```powershell
python -m alie.cli restore-set --source .\alie-user-backup --destination "$env:LOCALAPPDATA\ALIE\v0.40\restored-data" `
  --expected <MANIFEST_SHA256> --offline-reviewed
```

### Step 5: Independent Calibration (8K / 16K / 32K Contexts)

Generate host-bound profiles for `8192`, `16384`, and `32768` contexts using your reviewed RTX 3060 `peaks.json`, then run sequential calibration:

```powershell
python -m alie.cli calibration-profiles `
  --work "$env:LOCALAPPDATA\ALIE\v0.40" `
  --ceilings .\rtx3060-peaks.json `
  --context 8192 --context 16384 --context 32768 `
  --out .\rtx3060-profiles.json --reviewed-budgets

python -m alie.cli calibrate `
  --work "$env:LOCALAPPDATA\ALIE\v0.40" `
  --profiles .\rtx3060-profiles.json `
  --baseline <8K_BASELINE_PROFILE_ID> `
  --out .\rtx3060-calibration `
  --reviewed-budgets --isolated-lab
```

Inspect `.\rtx3060-calibration\summary.json` and `recommended.profile.json` before starting the lab.

### Step 6: Launch & Connect ZCode

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Start-ALIE.ps1 `
  -Work "$env:LOCALAPPDATA\ALIE\v0.40" `
  -ReviewedProfile .\rtx3060-calibration\recommended.profile.json `
  -ReviewedBudgets -ClientCompat zcode
```

Set `ALIE_CLIENT_KEY` in your shell to the one-time client key returned at startup, and configure ZCode using the loopback endpoint in `<WORK>\zcode-client.json` (`http://127.0.0.1:8090/v1`). The generated file is a template; confirm the actual client configuration. Requests exceeding the native context budget or using unsupported authoritative schemas must be corrected, not silently stripped.

---

## 3. RTX 3060 Readiness Checklist

- [ ] `python -m alie.cli doctor --work <WORK>` reports no blockers or drift.
- [ ] `Ornith-1.5-9B-Q6_K.gguf` SHA-256 verified (`b6f76e74f86245b3caee014b797c10dca931c4dfdaabfb134eab655f81e4154a`).
- [ ] Independent calibration completed on the RTX 3060 host for target contexts (`8192`, `16384`, `32768`).
- [ ] `zcode-client.json` contains loopback URL only and `${ALIE_CLIENT_KEY}` placeholder (zero hardcoded keys/paths).
- [ ] `production_approved` remains `false` until physical 8-hour soak and ZCode/MCP acceptance evidence are recorded.
