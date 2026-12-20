# v0.14 supported interface index

Inference: authenticated loopback `GET /health`, `GET /v1/models`, `POST /v1/chat/completions` (see `M1_M2_M3_LIVE_LAB.md`, `ALIE_Interface_and_Dataflow_Audit_v1.3.md`, current safety overrides in `OPERATIONS_V0131.md`). Model aliases local-worker/local-architect, no implicit substitution. No new public network API.

Managed context: `alie.agent_cli` JSON commands in `AGENT_MEMORY.md` and `MEMORY.md`; revision CAS and durable intent unchanged. Commands govern-constraints, recall, promote-memory, select-memory; v0.15.0.dev2 adds memory-inventory, retire-memory and reduce-output-budget. See MEMORY.md for request fields and rollback restrictions. No automatic execution.

Knowledge: `alie.knowledge_cli` and optional `alie.knowledge_mcp` (reviewed v2 SDK only). Existing retrieval, ingestion, source read, explicit synchronization, embedding and evaluation in `KNOWLEDGE.md`. New tool contracts in `CONFIGURATION.md`, research semantics in `RESEARCH.md`; result evidence is untrusted. CLI ingestion is operator-only. `config/knowledge-agent-tools.json` records managed tool schema. New results include `schema:1` where introduced. No blanket wire-version guarantee for every historical API.

Operations: `alie.cli version`, `doctor --work <path> [--full-hashes]`, `backup`, `restore` in `RECOVERY.md`; all existing qualification and release commands remain. For exact flags run `python -m alie.cli --help`, `python -m alie.agent_cli --help`, `python -m alie.knowledge_cli --help`. `alie.desktop_acceptance --help` for the physical collector. No new management HTTP listener. Errors are existing ContractError / structured CLI diagnostics; not a globally migrated error taxonomy.
