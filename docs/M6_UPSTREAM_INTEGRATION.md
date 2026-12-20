# M6 source-backed integration runbook

Use the supplied lightweight archive for **source inspection only**. It is not build-complete. The exact archive and snapshots are locked in `config/upstream-snapshots.json`.

```powershell
python -m alie.cli m6-import --archive .\ALIE_Upstreams_20261213_133408_lightweight.zip --destination .\source-review --snapshot llama.cpp-pinned --snapshot llama-swap-pinned --snapshot llama.cpp-current --report .\state\m6-source-review.json
python -m alie.cli m6-check --root .\source-review --snapshot llama.cpp-pinned --snapshot llama-swap-pinned
```

Expected result: content verified, known missing build sources reported; `build_verified=false`. Do not build this incomplete archive. The `m6-import` catalog is for the exact existing upload, not an arbitrary replacement archive. To submit build-complete source for subsequent review, run `scripts/Collect-ALIE-Core-Full.ps1` with Git/Windows tar installed. Preserve all tracked directories (including `src/models` and `tools/mtmd/models`). The collector is a new Windows script, not executed here.

For **actual native build**, after reviewing the code and installing correct dependencies, use the original verified Git acquisition path (full checkout required). Baseline:

```powershell
python -m alie.cli acquire --fetch --root upstream --lock config/upstream.lock.json --report state/baseline-source.json
.\scripts\build-reviewed.ps1 -ReviewedUpstream -RuntimeCandidate baseline
```

Current native challenger (separate exact commit, separate build directory):

```powershell
python -m alie.cli acquire --fetch --root upstream-challenger --lock config/upstream-challenger.lock.json --report state/current-source.json
.\scripts\build-reviewed.ps1 -ReviewedUpstream -RuntimeCandidate current
```

Go 1.27.3 or newer required for the selected llama-swap source. Inspect native tests and build artifacts before serving. Do not expose native or swap ports to LAN clients. Existing Windows launch requires explicit isolated-lab and reviewed-upstream opt-in. No actual build passed in this environment.

The trial manifest's runtime commit identifies baseline `1579b02545274244eb159d204218d8dfab37baf0` or challenger `e985837fb173deda811150be0f003d585c950504`; swap remains pinned. Model/runtime file hashes must be verified. Regenerate the profile with `lab-profile` after upgrade; M6 recipe hash changes. In M3 architect settings `io=auto` uses native defaults. With current commit only and a nonzero expert cache, `io=mmap` disables its direct IO path and `io=direct` requests that path. These are controlled experiments for unpinned mapped experts, not speed guarantees. Keep candidate artifacts/configuration isolated; no fallback or automatic selection.

Do baseline single-model qualification first. Existing M1–M5 runbooks remain the controlling physical acceptance requirements. The legacy `render-lab` direct diagnostic is not the supervised client API; use `serve-lab`/`serve-dual-lab` for actual gateway trials. Never share private keys with ZCode. Stage source versions offline; do not launch or modify a selected release directory in place (exact inventory verification rejects extra bytecode/binary files).
