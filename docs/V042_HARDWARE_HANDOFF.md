# ALIE v0.4.2 — GTX 1650 test handoff

Controlled local lab. Freeze software feature development for the first physical validation. The older working v0.3.5 configuration and reports are evidence from a different release, not approval for this one. Keep them unchanged. All native Windows tests and physical performance remain to be executed on your host.

## 1. Prepare

Extract this ZIP to a separate short, private Windows directory. Check the archive SHA-256 against the delivered checksum. In that source directory, use your previously prepared Python 3.12 x64 interpreter with required ALIE dependencies to run `python -B -m alie.cli verify-release --source . --manifest .\release.manifest.json --expected <independently supplied manifest ID>`. Do not create bytecode/cache files in the clean source before this check. If the older installation is still running, stop it cooperatively through its own lifecycle commands, including the old external ZCode adapter, and confirm native process exit; don't kill unrelated processes. Preserve data, calibration records and source. Do not delete quarantine/locks. Never copy API keys or host-bound installation receipts to a different host.

## 2. Minimal candidate installation

Use a fresh work directory (change the example drive if necessary), with installed toolchains reused. If needed, ask the local IDE agent to copy only the already verified Qwen GGUF into the new `artifacts` directory; verify it against `alie.hardware_profiles.LIGHT_RECORD`. Do not copy runtime binaries/receipts manually or use hardlinks. SM75 native-bundle transfer is not supported by the legacy native-bundle route. A fresh work directory may require rebuilding binaries. Do not reinstall toolchains if they are already compatible.

```powershell
$work = 'D:\ALIE-042-light'
$reports = 'D:\ALIE-042-evidence'
New-Item -ItemType Directory -Path $reports -ErrorAction Stop
nvidia-smi
.\Install-ALIE.ps1 -Profile UltraLight -Work $work -ConfigureZCode -ReviewedUpstream
$py = Join-Path $work 'venv\Scripts\python.exe'
& $py -B -m alie.cli doctor --work $work --full-hashes
& $py -B -m alie.cli telemetry --path $work
```

Use `-InstallToolchains` only with permission if prerequisites are missing. Stop at failed diagnostics. Do not download the 9B worker or architect on GTX 1650. The pinned lightweight model is Qwen2.5-Coder-1.5B-Instruct Q4_K_M (1,117,320,768 bytes). Revalidate existing resource ceilings and worker settings on the same host against the new runtime/model/driver/profile identity. A previously reported 4096 context and 28-layer offload are candidates, not newly measured performance. Default settings without an explicit settings file are conservative. Do not guess peaks or substitute estimated memory for admission evidence.

## 3. Start and test

Only after review of actual 4K-specific budgets and the exact worker settings, run from the new source root (paths are examples):

```powershell
.\Start-ALIE.ps1 -Work $work -Peaks "$reports\peaks.json" -WorkerSettings "$reports\worker-settings.json" -Context 4096 -ReviewedBudgets -ClientCompat zcode
```

If no reviewed 4K evidence exists, use the documented 2048-context conservative configuration with independently reviewed ceilings instead. Alternatively pass `-ReviewedProfile` with the exact matching settings instead of `-Peaks`. Keep the private client key in a private console. Point the actual ZCode configuration at `http://127.0.0.1:8090/v1`, model `local-worker`, with the new private key, and not the old port 8099 adapter. The generated config is a template. First test plain chat, streaming, and a small disposable repository with Read/Edit/Write/Bash under client approvals. Do not remove governing instructions to fit 4K. Oversized context, unsupported generation options and unsupported schemas must be explicitly reported/corrected on the client. Only `metadata` is a recognized ignored request extension. No guarantee the full original 55-tool request fits. Never bypass native token accounting or tool validation. Tool markup is preserved on ordinary no-tool turns; tool-enabled Qwen tag suppression remains a compatibility behavior.

Use a second private console and the manifest ID from the delivered ID file. These collectors prompt for the key or accept `ALIE_LAB_KEY` in the local environment; do not paste keys into logs.

```powershell
& $py -B -m alie.test_runner
& $py -B -m alie.phase5_qualify collect --work $work --out "$reports\smoke" --release-id $releaseId --smoke --interval 6 --process-gpu --isolated-lab
& $py -B -m alie.engineering_eval --report "$reports\reasoning.json" --release-id $releaseId --isolated-lab
```

Run the software suite before starting physical inference if RAM is tight; do not run heavy tests concurrently with GPU calibration. Set `ALIE_TEST_VEC_EXTENSION` to a separately verified Windows vec0.dll when executing native vector tests. Inspect exact Windows skip reasons. After smoke, real ZCode and reasoning evaluation succeed, collect a separate preliminary run, 30-minute soak, controlled restarts and actual eviction/shutdown observations; see docs/V035_PHASE5_QUALIFICATION.md. Run 8h/24h only with explicit approval after stable preliminary tests. A 200 health response alone is not inference or quality qualification.

## 4. RTX 3060 gate

Migrate only after actual text/tool generation, measured RAM/VRAM/CPU/TTFT/token throughput, 30-case accuracy, six-pillar integration, restart/eviction and preliminary stability results have been reviewed. Use independent RTX 3060 installation with the original 9B model, SM86 build and an initial reviewed 8K context. Never reuse GTX 1650 hardware budgets. See docs/RTX3060_MIGRATION.md. The 35B architect and 32K contexts are optional and must be separately qualified; no claim they fit.

## 5. Open implementation gates

CPU-only managed runtime, full automatic calibration and WDDM admission, broader GPU classes, complete Windows OS isolation, real-model retrieval abstention, actual vulnerability scans, publisher signing, live MCP, transactional installed runtime upgrades and complete physical qualification remain open. No claim of production readiness or maximum physical throughput. Fix only reproducible problems from here; do not reopen the whole architecture.
