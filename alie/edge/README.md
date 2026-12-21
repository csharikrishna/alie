# `alie/edge/` — ALIE Edge Gateway

Zero-extra-VRAM, OpenAI-compatible FastAPI gateway sitting between **OpenCode Web v1** (`127.0.0.1:4096`) and an external **Ollama** or single-slot **`llama.cpp`** server (`127.0.0.1:11434/v1`).

## Quick Entrypoints
- `alie-edge --help` (or `python -m alie.edge.cli --help`) — unified lifecycle CLI (`install`, `doctor`, `setup`, `start`, `stop`, `restart`, `status`, `health`, `logs`, `test`, `update`).
- `python -m alie.edge --config <edge.yaml>` — direct Uvicorn gateway startup.
- `python -m alie.edge.setup --help` — generate isolated Edge YAML + OpenCode v1 profile.

## Architecture Boundary
- `app.py` is a thin factory wiring `http_helpers.py`, `metrics.py`, `routes_chat.py`, `routes_research.py`, `routes_memory.py`, and `dashboard.py`.
- Dependency direction is strictly one-way: `alie/edge/` reuses only 5 core modules (`common`, `hardware`, `knowledge_repository`, `knowledge_web`, `zcode_compat`). Core never imports `alie/edge/`.

For the complete module-by-module map, see [docs/alie_edge/MODULE_GUIDE.md](../../docs/alie_edge/MODULE_GUIDE.md).
