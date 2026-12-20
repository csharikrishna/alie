# ALIE v0.5 — M1–M3 live integration lab

**New:** runnable supervised lab API, native token count and completion wiring, authenticated loopback boundary, independent NVML/global-memory watchdog, Windows job wrapper, revision-pinned artifact downloads, pinned build workflow and real protocol benchmark collection. No upstream inference binary or model weights are included. This is not a production release. See [complete v0.5 runbook and remaining gates](docs/M1_M2_M3_LIVE_LAB.md) before any execution. Prior README below is retained as historical context; statements about the absence of a listening lab path apply to v0.4 only.

---

# ALIE v0.4.0 — M2 hardening + M3 architect qualification

Third implementation tranche of the v1.2/v1.3 contracts. The original M1 lab workflow is retained below. This is a working **qualification toolkit**, not a production inference service. It does not spawn, swap or terminate model processes: stock llama-swap remains the intended sole lifecycle owner. No custom proxy or agent framework has been added before proving a gap. Original specifications in `docs/` remain unchanged.

## New in v0.4

- M2: atomic `PREPARING` claim before runtime work, cancellation/restart coverage during preparation, consistent profile identity at every policy boundary, finite clock validation, and noncritical busy-pressure drain behavior. All existing tests rerun; the stricter ledger transition is reflected in updated tests.
- M3: three reviewed candidate artifact sets with full byte sizes and SHA-256 values; staged one-axis tuning plans; resource trace validation, paired architect-vs-worker challenge evaluation, controlled runtime/quantization ranking, and evidence-bundle content verification. No executable inference path has been enabled.
- See [M3 lab runbook](docs/M3_ARCHITECT_QUALIFICATION.md) and [M2/M3 audit](audit/M2_M3_REVIEW.md). M0 and physical M1/M2 gates remain mandatory.

## M3 commands (offline only)

```powershell
python -m alie.cli m3-catalog
python -m alie.cli m3-plan --candidate qwen4-iq4xs --stage baseline
python -m alie.cli m3-verify --candidate qwen4-iq4xs --root C:/ALIE/models/Qwen4
python -m alie.cli m3-assess --profile PROFILE.json --run RUN.json --suite SUITE.json
python -m alie.cli m3-compare --worker-profile W.json --worker-run WR.json --architect-profile A.json --architect-run AR.json --suite SUITE.json
python -m alie.cli m3-rank --pairs PAIRS.json --suite SUITE.json --axis runtime
```

For quantization rank use `--axis quantization --registry state/registry`. See `--help` for profile and bundle verification. Assessment is advisory; file hashes do not establish that a physical benchmark was genuinely performed. No model is automatically downloaded, activated or silently substituted. The full M3 lab benchmark remains outstanding.

## Retained v0.3 foundation

The M2 control plane is an **offline policy and simulated integration foundation**. It is not connected to a real runtime and has no listening production endpoint. It does not spawn or kill a model. The authoritative lifecycle seam is still gated on M0/M1 qualification.

- `registry.py`: content-addressed model, runtime, execution-profile and evidence records, artifact hash checks and reference validation.
- `profiles.py`: distinct phase budgets, exact host/model/runtime/config hashes, context caps, evidence gate assessment and comparable-profile ranking. Submitted evidence is an operator assertion, not independently authenticated benchmark data. Even a passing assessment does not approve production.
- `calibration.py`: offline staged trial plan; no model downloads or inference. Physical measurement collection remains pending.
- `requests.py`: closed text-only request allowlist, bounded tools and history, strict output limits; no external JSON schema references.
- `governor.py`: cold/warm checks and busy-pressure decisions on supplied telemetry, independent RAM/VRAM/commit/WDDM budgets. Missing WDDM fails closed. Not an active hardware monitor.
- `ledger.py`: SQLite WAL prototype for a single shared state domain, FIFO, bounded queue metadata, lease, configuration epoch, activation intent, cancellation and quarantine. Does not store prompts. A shared database is **not** a host-wide Windows singleton. No live rollback, process proof, retention or migrations are claimed.
- `controller.py`: simulated adapter flow, with pre-prepare checks, warm checks, native-count contract, dispatch, pressure poll and reconciliation. Refuses adapters labeled physical. Its adapter is a test seam, not a verified llama-swap integration. Real monitoring/cancellation cannot depend on a cooperative fake callback.

M1 fixes: portable Git hook isolation, Windows reserved paths, conflicting shard totals, measurement age, malformed stream shapes, bounded probe reads and strict worker artifact identity. The pinned source/model manifests remain unchanged.

### M2 CLI (local records only)

```
python -m alie.cli register --registry state/registry --kind models --record MODEL.json --artifacts C:/ALIE/artifacts
python -m alie.cli register --registry state/registry --kind runtimes --record RUNTIME.json --artifacts C:/ALIE/artifacts
python -m alie.cli register --registry state/registry --kind profiles --record PROFILE.json
python -m alie.cli register --registry state/registry --kind evidence --record EVIDENCE.json
python -m alie.cli assess --profile PROFILE.json --evidence EVIDENCE.json
python -m alie.cli rank --pairs PAIRS.json
python -m alie.cli calibration-plan --profiles PROFILES.json --baseline PROFILE_HASH
```

Schemas and safe examples are described in `docs/M2_CONTROL_PLANE.md`; use only real, audited evidence for real profiles. `rank` requires identical model/host/context/output/fixtures and coverage; quantization changes require a separate same-lineage comparison protocol. No command activates a runtime or grants a production lease. `ledger-status` reads a previously created test ledger (not a production state database).

## What works now

- Candidate release commit lock and repeatable checkout acquisition/verification, with source-file hashes, dirty-tree refusal and evidence report.
- Artifact integrity validation (SHA-256, size, GGUF magic, shard completeness and root containment).
- Windows hardware doctor and conservative global headroom preflight (RAM, commit, GPU UUID/free VRAM). WDDM process budget and live enforcement are **not** implemented; preflight never grants production admission.
- Single-worker lab configuration renderer using tagged llama-swap config format; separate hashed client/admin keys, capture disabled, one slot and no native tool execution. Native direct runtime is loopback-only but unauthenticated in this stock swap lab configuration; do not expose to WSL/LAN, untrusted local processes, or IDE clients. Stock grants also allow a broader inference surface than v1.3. Production network separation remains blocked.
- Bounded JSON/SSE validation, incremental UTF-8, complete tool-call/schema checks, finish marker verification, no tool execution. Mock HTTP end-to-end client probe; direct native token parity probe for an isolated, already-running baseline.

## Windows preparation (no coding required)

Requires Python 3.11+, Git and internet for acquisition. Run from extracted project root in a PowerShell terminal. `scripts/prepare.ps1` installs Python dependencies in a venv, runs tests, reports host hardware and attempts the pinned source checkouts. It does **not** download model weights, run builds, or start inference. Review script and use your normal PowerShell execution policy.

```powershell
.\scripts\prepare.ps1
```

Or use `.venv\Scripts\python.exe -m alie.cli --help`. The acquisition report is `state/source-report.json`. A clean checkout does not imply that its build is qualified. Network failure produces a nonzero exit. Do not bypass the lock to fetch latest.

## M1 lab procedure (after M0 source/build review)

1. Review `audit/UPSTREAM.md`. Acquire both locked upstream sources. Complete license, route, Windows containment and build audit. Use reviewed upstream release/build procedures; do not run unknown executables. Verify source-to-binary provenance and hash all runtime files, including DLLs. The lock is a candidate, not a production approval.
2. Acquire the official worker GGUF at the revision in `config/worker.manifest.example.json` using trusted Hugging Face tooling. Verify its pinned pointer and SHA-256; reserve at least the file's actual space plus staging overhead. The exact published bytes/hash are included. Complete a copy of the manifest with trusted runtime artifact size/hash entries. No self-generated digest should be mistaken for publisher authentication.
3. With the isolated Windows lab host (no IDE attached, other GPU jobs stopped), run `doctor` and `preflight` with measured or conservatively reviewed *incremental* cold-load estimates. These checks are not a substitute for continuous monitoring. Use the 8K profile first. If budget evidence is absent, do not start.
4. Render the stock config:

```powershell
.\.venv\Scripts\python.exe -m alie.cli render-lab --root C:\ALIE\artifacts --manifest C:\ALIE\worker.json --state C:\ALIE\lab1 --context 8192
```

The renderer prints new random credentials once. Save them securely, keep the admin key separate, restrict file ACLs and never commit output. Config paths must be simple local paths. No startup or preload occurs. The manifest example intentionally refuses rendering until real runtime hashes are supplied. Render to a new state directory for each trial.

5. After independently reviewing containment, verifying available resources, clean ports 8091/8101 and the rendered configuration, start the **verified stock** llama-swap executable in a foreground lab terminal: `llama-swap.exe -config C:\ALIE\lab1\swap.yaml -listen 127.0.0.1:8091` (verify actual `--help` against the pinned binary). Do not connect ZCode yet; no production listener at 8090. Do not start an additional native server on the same GPU concurrently. Manually observe resource use and stop on pressure. The generated config is for an isolated lab only; it does not implement host-wide admission, Job Object proof, cancellation or safe switching.
6. Run `python -m alie.cli probe` inside the venv for the read-only catalog/auth probes. `--allow-generation` explicitly enables three sequential synthetic generation probes; only in an isolated lab with verified memory headroom, no concurrent clients, and supervision. Failures stop the sequence; reconcile runtime/process state before any further probe. No automatic retry. `state/probe.json` contains metadata, not prompts. A pass is protocol evidence only, not production safety.
7. Separately run native llama-server baseline with one verified worker, an API key, identical settings, already loaded and idle; stock swap must be stopped first. Use `token-parity --isolated-lab` to compare native count vs actual prompt usage with and without tool schemas. Supply the native key when prompted. This path is a lab comparison, not a production direct-inference bypass. Even a reported idle slot is not proof of process ownership. Confirm cleanup and resource release before switching configurations.

## Gates

- M0: checkout/build/containment/route audit **blocked in current environment**.
- M1: baseline toolkit implemented; actual CUDA, memory, tool compatibility and token parity untested.
- M2: determine whether stock meets all v1.3 invariants. Only then implement minimum required edge and/or lifecycle hook. Mandatory gaps include host-wide lease, continuous budgets, token-count/prepare atomicity, no broad route exposure, cancellation and quiescence, config epoch, verified rollback.
- M3: offline candidate and evidence tooling implemented; physical trials pending. M4/M5: dual-model ZCode workflows, comparative evaluation, 8-hour soak, production installation.

`local-architect` is intentionally absent. No endpoint has been deployed, no API key is currently active, and no code was pushed to a remote repository. No synthetic test result represents model quality or GPU speed.
