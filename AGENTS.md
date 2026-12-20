# ALIE engineering contract (v0.13.1)

Read `README.md`, `docs/OPERATIONS_V0131.md`, `docs/DEPLOYMENT_V013.md`, `docs/SIX_PILLARS.md` and `audit/MASTER_ENGINEERING_AUDIT.md` before changes. Historical architecture and audits are evidence of earlier states, not current approval.

- Preserve upstream execution: llama.cpp owns inference, llama-swap owns model lifecycle, ZCode owns client tools/approvals. ALIE never gains arbitrary shell or browser authority.
- One active generation lease; no implicit model substitution, no unverified cleanup, no fabricated token or hardware evidence. Fault latch/quarantine outranks throughput.
- Native Windows same-user resource gate coordinates inference and heavy knowledge operations. Never remove safety reserves, replace WDDM with global NVML, or claim WSL/external-program isolation.
- Agent operations and revisions are durable; no automatic replay of unknown tools. Only explicit reviewed compaction; immutable instructions and original archives remain authoritative. Never make dependency completion automatic on truncated output.
- Local source paths are operator-approved; no secret ingestion; credential-pattern checks are incomplete defense-in-depth. External data is untrusted. Internet access is opt-in; no private network or inherited credentials. No unrestricted browser.
- Pin upstream identities, model hashes and exact capabilities. Do not add new model downloads to tests; use fixtures, preserve raw evidence and distinguish native CPU from target GPU.
- Test defect witnesses against the old implementation when possible. Run `python -m alie.test_runner` from repository root. Supply an independently reviewed compatible native vector extension via `ALIE_TEST_VEC_EXTENSION` to exercise its optional native test. No skipped test establishes a pass for that capability.
- Keep install receipts, manifests and existing database layouts compatible; reject drift. Never modify a user's active installation or data without review. Do not remove historical evidence. Rebuild `release.manifest.json` from `alie.m5_release.inventory` after all changes. Source-package staging/rollback is not live runtime rollback.
- Production qualification is explicitly blocked pending physical Windows/CUDA/WDDM, real models, ZCode/MCP, research, semantic retrieval and sustained task evidence. Do not promote the lab automatically.

## v0.14
Preserve governed memory and provenance, workspace isolation, explicit outbound approvals, read-only doctor and no-overwrite snapshots. Adaptive retrieval is opt-in and byte budgeting never replaces native token accounting. See docs/ARCHITECTURE.md, docs/SECURITY.md and audit/V014_ENGINEERING_REPORT.md.

## v0.15.0.dev1
Do not silently initialize an existing empty or incomplete ledger, agent or
knowledge database. The worker-only workflow kinds are explicit and must never
substitute a different model in an existing dual workflow. Treat AST-labelled
retrieval smoke evidence as narrow; do not claim semantic, hardware or live
agent qualification. See audit/V015_PHASE_ACCEPTANCE.md.


## v0.15.0.dev2
Preserve complete checkpoint journal and verified archive provenance. Treat exact identifier misses as abstentions and review candidates as unverified hints. Retirement never deletes originals; output-budget reduction is monotonic and operator-reviewed, not a substitute for native token admission. Do not use earlier code with new mutated state. See audit/V0152_PHASE2_REVALIDATION.md.
