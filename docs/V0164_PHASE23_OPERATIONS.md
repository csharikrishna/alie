# v0.16.0-dev4: deployment and offline recovery

Development checkpoint; **not production-qualified**. All existing qualification, resource and authorization gates remain authoritative. Only use a private operator-owned installation directory. PowerShell/Windows and actual CUDA inference were not executed for this increment.

## Phase 2: recovery-safe installation

Native publication records a host/catalog/runtime-bound `runtime_intent` or `swap_intent` before moving a verified binary directory into the installation. After publication it writes the corresponding checkpoint. On retry, the installer verifies the complete inventory and may promote an intact intent to a checkpoint without recompiling. A missing completed artifact, mismatched intent, or untracked binary directory fails closed; preserve it for operator recovery. A verified prior build can be resumed after an interruption before publication. Legacy checkpoint-only receipts remain supported. `setup-plan` now checks reusable components against the reviewed catalog and target identity and adjusts required compilers and the provisional reserve; it does not initialize the work directory. Existing build-cache-only attempts may still require manual review.

```powershell
python -m alie.cli setup-plan --repo . --work D:\ALIE --offline
```

### Reviewed native bundle transfer

Export from an independently reviewed completed installation, with all writers stopped:

```powershell
python -m alie.cli export-native-bundle --repo . --work D:\ALIE --destination D:\ALIE-native --offline-reviewed
```

Obtain the printed manifest digest independently of the bundle. On a compatible host with an existing reviewed Python environment and verified local weights:

```powershell
python -m alie.cli setup-plan --repo . --work D:\ALIE-new --offline --native-bundle D:\ALIE-native --native-bundle-digest DIGEST
python -m alie.cli setup --repo . --work D:\ALIE-new --offline --reviewed-upstream --native-bundle D:\ALIE-native --native-bundle-digest DIGEST
```

The root Windows installer also accepts `-NativeBundle` and `-NativeBundleDigest`. Replace `DIGEST` with the independently trusted 64-character lowercase hexadecimal digest. The bundle includes only the two pinned native runtime groups, not model weights or source archives. It is bound to the existing hardware fingerprint and source catalog, not a general portable publisher distribution. Every input and installed file is hash-checked, and native prechecks still run. It is not a signature or proof of independently authenticated publisher provenance. No Windows binary bundle is distributed in this source ZIP. Offline mode requires an existing prepared environment. The complete clean-machine hash-locked Python wheelhouse, automatic safe calibration budget discovery and install-to-calibration orchestration remain open.

## Phase 3: versioned offline copy-forward migrations

```powershell
python -m alie.cli migrate-copy --source D:\state\agent.db --destination D:\recovery\agent-v1.db --domain agent --offline-reviewed
python -m alie.cli migrate-copy --source D:\state\knowledge.db --destination D:\recovery\knowledge-v1.db --domain knowledge --offline-reviewed
```

Stop all writers and preserve the original database. The migration uses the existing SQLite verified snapshot machinery, executes compiled-in schema changes inside a transaction, verifies the result, and publishes only to a new path. Agent schema 1 adds a unique workflow/agent/revision index; knowledge schema 1 adds a model/dimension/chunk embedding index. Legacy schema 0 remains supported and is the default for new stores in this increment. The source is never migrated in place. Unsupported future versions and missing v1 indexes reject. Failed migration does not publish a destination. No inference ledger migration or restore is provided. Do not use older application versions to write new-version databases; they do not implement the new checks. Activation of migrated state requires explicit independent configuration/review.

## Phase 3: installation recovery evidence

Create a JSON entries file using the existing database-set input contract, for example:

```json
[{"name":"agents","domain":"agent","source":"D:/ALIE/state/agents.db"},{"name":"knowledge","domain":"knowledge","source":"D:/ALIE/state/knowledge.db"}]
```

With all relevant writers quiescent:

```powershell
python -m alie.cli backup-installation --work D:\ALIE --entries entries.json --destination D:\recovery\install-backup --offline-reviewed
python -m alie.cli verify-installation-backup --source D:\recovery\install-backup --expected DIGEST
python -m alie.cli restore-installation --source D:\recovery\install-backup --destination D:\recovery\detached --expected DIGEST --offline-reviewed
```

The installation recovery bundle contains the install receipt, worker/optional architect manifests, stopped controller record if present, and explicitly selected agent/knowledge snapshots. It is not a full-system image: no secrets, weights, virtual environment, runtime binaries, arbitrary config, release-selection database, calibration reports or live inference leases are copied. Saved receipts contain original paths and are evidence only. The restore directory deliberately does not have a live `install.json` at its root. It is not automatically activated. Cross-database atomicity is not asserted; external writers must be quiesced. Protect backups as private data. Retention scheduling, full installation recovery and transactional installed-runtime upgrade/rollback remain open.

## Phase 3: recovery of a failed managed runtime

```powershell
python -m alie.cli status --work D:\ALIE
python -m alie.cli reconcile-runtime --work D:\ALIE --run-id EXACT_32_HEX_ID --containment-reviewed
```

Use only after independently verifying containment, stopping relevant vendor processes and confirming quiescence. Reconciliation requires the exact prior run ID, holds the setup lock and Windows shared resource gate where available, rejects live matching controller identities and observed listeners on 8090/8091/8101, preserves the old record, and marks the controller stopped. It sends no process signals, does not recover a ledger or clear uncertain tool operations, and does not authorize restart. A listener check is not proof of GPU eviction or complete OS isolation. A later start must pass all existing gates. Automatic detached supervision, bounded service restart policy and live upgrade are not provided.

## Acceptance boundaries

No hardware measurement, Windows execution, native executable distribution, production approval or real model benchmark is claimed. Phase 2 and Phase 3 remain partially accepted, not permanently frozen. Phase 1 retains reviewed resource ceilings and pending WDDM budget integration. Phase 4/5 outstanding security, intelligence, CI and qualification requirements remain open. See the current audit for evidence and continuation priorities.
