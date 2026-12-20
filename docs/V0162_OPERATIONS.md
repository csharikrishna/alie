# v0.16.0-dev2 operational refinement

Development checkpoint only. No Windows/GPU qualification, runtime authorization or
production approval is conferred. Keep prior archives and back up private state.

All commands below use `python -m alie.cli` followed by the indicated arguments.
The existing installation and launch scripts are not replaced.

## Phase 1: measured calibration and worker tuning

`worker-tuning-candidates --logical-cpus 12 --axis gpu_layers` produces recipe
IDs and allowlisted settings. Other axes: `threads`, `batch`, `ubatch`, `kv`,
`flash`. Generate a JSON object keyed by **every recipe ID** from the actual
host's candidate inventory; each value is a reviewed peak map with `cold`,
`warm`, `decode`, each containing integer bytes for `ram`, `vram`, `commit`,
`wddm`. Never substitute an arbitrary or estimated budget for a reviewed one.

`worker-tuning-plan --work WORK --axis gpu_layers --ceilings CEILINGS.json
--out PLAN.json --reviewed-budgets` binds the recipes to installed worker,
reviewed baseline runtime and current hardware identity. The emitted baseline
ID is in the JSON plan. All trials use 8K context, one generation, fixed model
and runtime, and a single changed parameter. This is not a combinatorial
optimizer. Context-only plans remain supported through `calibration-profiles`.

`calibrate --work WORK --profiles PLAN.json --baseline BASELINE_ID
--out NEW_DIRECTORY --reviewed-budgets --isolated-lab --deadline-seconds 1800`
executes the plan on supported Windows hardware. Old list-form profiles also
remain accepted. Results include prompt/completion counts, cold and median
end-to-end request rates, sampled global RAM/VRAM/commit decline, minimum
available memory, sample count and maximum sample gap. Actual resource data
is mandatory for the Windows adapter. A sampled reserve breach or observed
decline greater than the maximum reviewed ceiling rejects the trial. Global
decline includes other applications and may miss peaks; it must never be
used to infer process-specific WDDM budgets or reduce reviewed ceilings.

Success can produce recommended profile, peaks and worker-settings JSON.
These files remain advisory. The ordinary launch path still requires
reviewed budgets and does not automatically activate tuned parameters. The
benchmark uses three short prompts; it is not proof of full-context or coding
quality. Deadline is checked before and after trials; native startup, hashing
and cleanup may run beyond the nominal deadline. Physical trials were not run.

## Phase 2: installation planning

`setup-plan --work WORK --offline` reports local verified/missing/invalid
worker artifacts, expected missing bytes, provisional build reserve, disk
capacity, toolchain presence and platform blockers without creating the
installation directory, starting the backend or acquiring anything. Optional
`--architect` selects an additional reviewed model. Hashing existing large
artifacts may take time. The plan does not qualify hardware or native runtime.
Existing setup now validates local artifacts before expensive builds. A full
resumable installer and automatically measured ceilings remain unfinished.

## Phase 3: offline recovery sets and lifecycle

Quiesce all relevant writers first; an operator review is required. Prepare a
private JSON list such as:

    [{"name":"agents","domain":"agent","source":"D:/ALIE/private/agents.db"},
     {"name":"knowledge","domain":"knowledge","source":"D:/ALIE/private/knowledge.db"}]

`backup-set --entries ENTRIES.json --destination NEW_BACKUP --offline-reviewed`
uses existing SQLite snapshot/integrity checks, builds a complete set privately,
then publishes it. Record the returned `manifest_sha256` through a trusted
channel. `verify-backup-set --source BACKUP --expected SHA256` verifies the
inventory, hashes and logical database integrity. `restore-set --source BACKUP
--destination NEW_RESTORE --expected SHA256 --offline-reviewed` restores an
independent set without changing live state. Restore does not activate a
runtime or reconcile uncertain tool operations. These bundles cover selected
agent and knowledge databases only: they exclude credentials, models,
configuration, release selection, ledger and calibration records. Independent
SQLite snapshots are not a cross-database atomic transaction. No online backup
consistency is asserted. Treat the bundle as sensitive private data.

Managed foreground start publishes running only after gateway startup is
observed. Controller presence is not proof of model health. Invalid state
transitions, unsafe paths and aliases fail closed. Detached supervisor,
automatic restart, whole-installation backup, database migrations and installed
upgrades remain open.

## Phase 4: optional vulnerability scanner

`vulnerability-scan --out NEW_REPORT.json --allow-network --timeout 120`
requires an independently installed `pip-audit` in the selected Python
environment. It invokes the scanner with bounded timeout and a reduced
environment, without automatic dependency installation. The scanner may send
installed package identities to its vulnerability service. Findings, skipped
packages and no-findings reports are distinguished; incomplete or finding
reports return nonzero. The adapter does not claim native binary coverage or
vulnerability-free software. The live scanner was unavailable in this session.
Native runtime subprocesses now use an environment allowlist rather than
inheriting arbitrary application credentials. This is not OS sandboxing.

## Phase 5: verification

Run `python -m alie.test_runner` in the source directory; native-vector testing
uses `ALIE_TEST_VEC_EXTENSION` with a separately built reviewed extension.
See `audit/V0162_ENGINEERING_REVALIDATION.md` and accompanying logs for executed
baseline, targeted witnesses and final results. CI configuration remains the
existing prepared workflow, not a claim of hosted CI success.
