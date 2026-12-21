# ALIE Dual-Track Architecture

ALIE contains two cleanly separated tracks sharing a small set of core safety/hardware utilities (one-way dependency: `alie/edge/` -> 5 modules in `alie/`, zero core -> edge imports).

```mermaid
flowchart TB
    subgraph EDGE["Track A: ALIE Edge (Active Daily Driver)"]
        direction LR
        OC["OpenCode Web v1<br/>(127.0.0.1:4096)"] --> EAPP["alie/edge/app.py<br/>(FastAPI Factory + Routers)"]
        EAPP --> EGOV["governor.py<br/>(Single-flight + VRAM/RAM/Temp)"]
        EAPP --> ERTR["router.py + webrag.py + research.py<br/>(Opt-in pinned HTTPS)"]
        EAPP --> EMEM["memory.py<br/>(Scoped SQLite FTS5)"]
        EAPP --> EPRX["proxy.py<br/>(Ollama / single-slot llama.cpp)"]
        EPRX --> EXT["External Ollama / llama.cpp<br/>(127.0.0.1:11434/v1)"]
    end

    subgraph CORE["Track B: Legacy Managed Core (v0.10–v0.4.2)"]
        direction LR
        ZC["ZCode Client"] --> GW["Gateway / lab_service.py<br/>(Auth + Admission + Ledger)"]
        GW --> SWAP["llama-swap<br/>(Lifecycle Owner)"]
        SWAP --> LLAMA["Managed llama.cpp<br/>(CUDA Native Server)"]
        ZC -.-> KCLI["knowledge_cli / knowledge_mcp<br/>agent_cli (Managed Context)"]
    end

    EDGE -->|"reuses only:<br/>common, hardware, knowledge_repository,<br/>knowledge_web, zcode_compat"| CORE
```

---

## Track A: ALIE Edge (Active)

- **Purpose:** Zero-extra-VRAM OpenAI-compatible gateway for OpenCode Web v1 talking to an already-installed Ollama (or verified single-slot `llama.cpp`) server.
- **Modular layout:** See [docs/alie_edge/MODULE_GUIDE.md](./alie_edge/MODULE_GUIDE.md) and [`alie/edge/README.md`](../alie/edge/README.md).
- **Deep dive:** [docs/alie_edge/ARCHITECTURE.md](./alie_edge/ARCHITECTURE.md) and [ADRs](./alie_edge/ARCHITECTURE_DECISIONS.md).
- **Safety boundaries:**
  - Loopback-only by default (`127.0.0.1`); `allow_non_loopback: true` requires `gateway_api_key` (`ALIE_EDGE_API_KEY`).
  - Single-flight generation lease (`max_concurrent: 1`), resident-model-aware VRAM/RAM/thermal thresholds (`soft_temp_c=82`, `critical_temp_c=90`).
  - Opt-in Web-RAG only; pinned public HTTPS with no redirects; no secret ingestion.
  - Project memory and research cache require explicit `x-alie-project-id` + session scoping.

## Track B: Legacy Managed Core (v0.10–v0.4.2)

- **Flow:** operator/client -> authenticated inference gateway -> resource admission/ledger -> `llama-swap` -> `llama.cpp`; managed context (`AgentStore`) and workspace knowledge (`KnowledgeStore`) are optional stdio CLI/MCP tools.
- **Key modules:** `zcode_compat.py`, `agent_store.py`, `knowledge_store.py`, `controller.py`, `lab_service.py`, `calibration.py`, `hardware_profiles.py`, `cli.py`.
- **Reused by Edge (5 modules only):** `alie.common`, `alie.hardware`, `alie.knowledge_repository`, `alie.knowledge_web`, and `alie.zcode_compat`.
- **Historical status:** Requires `upstream-core.zip` (absent from this Git checkout) for full managed-runtime installation and manifest resealing.
- **Related docs:** [REPOSITORY_GUIDE.md](./REPOSITORY_GUIDE.md) (v0.11 map), [SIX_PILLARS.md](./SIX_PILLARS.md), [OPERATIONS_V0131.md](./OPERATIONS_V0131.md), [SECURITY.md](./SECURITY.md).
