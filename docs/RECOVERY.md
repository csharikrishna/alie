# v0.14 snapshots and recovery

Use SQLite-consistent snapshots of agent or knowledge databases; the source may use WAL. Prefer a quiescent operator-controlled workspace and protect the snapshot as private data. No multi-database atomic snapshot, no inference ledger restore, no in-place overwrite. Local NTFS hardlink support is required for publication on Windows; physical Windows behavior is unverified. The snapshot verifies SQLite integrity and domain ownership, plus agent checkpoint/archive digests or knowledge source and citation hashes. Size cap 1 GiB, 90-second SQLite progress deadline; not an OS sandbox. It uses native SQLite VACUUM INTO, not copying live database files.

```powershell
& $py -m alie.cli backup --domain agent --source D:\ALIE\state\agents.db --destination D:\ALIE\backups\agents-01.db
& $py -m alie.cli restore --domain agent --source D:\ALIE\backups\agents-01.db --destination D:\ALIE\state\agents-recovered.db --expected-sha256 <recorded-hash> --offline-reviewed
```

Use the actual database paths and recorded hash. Restore creates a separately verified database, never switches a live process to it. Reconcile all IN_FLIGHT, TOOL_IN_FLIGHT and uncertain operations against actual external effects before using it. Do not replay them. Same process for `--domain knowledge`. No new automatic retention/deletion. Protect backup ACLs, record hashes out of band. A privileged attacker can rewrite data and hashes; these are integrity checks, not signed attestation. Use prior `OPERATIONS_V0131.md` for quarantine, interrupted setup and release staging. Do not downgrade new memory databases in place.
