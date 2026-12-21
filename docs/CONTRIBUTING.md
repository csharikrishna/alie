# Contributing to ALIE

Follow [AGENTS.md](../AGENTS.md) and the latest engineering audits before modifying interfaces. Work in a feature branch; never modify an active user installation, `audit/` evidence, or historical `docs/V0*.md` / `docs/M*.md` files.

---

## 1. Environment Setup

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -c config/python-constraints.txt -e ".[test,windows]"
```

---

## 2. Verification Commands

```powershell
# Edge unit & mocked integration tests (fast, no GPU or network required)
.\.venv\Scripts\python.exe -m pytest tests/test_edge_*.py -q

# Internal markdown link checker
.\.venv\Scripts\python.exe -m pytest tests/test_docs_links.py -q

# Full isolated regression suite (use -j 1 on low-RAM Windows laptops)
.\.venv\Scripts\python.exe -m alie.test_runner -j 1

# Syntax & whitespace checks
.\.venv\Scripts\python.exe -m compileall -q alie tests
git diff --check
```

Supply an independently reviewed native vector extension via `ALIE_TEST_VEC_EXTENSION` only to exercise that optional legacy capability. A skipped test does not establish a pass.

---

## 3. Modular Conventions & Safety Rules

- **Dependency direction:** `alie/edge/` may reuse only the minimal core helpers (`common`, `hardware`, `knowledge_repository`, `knowledge_web`, `zcode_compat`). Core modules never import `alie/edge/`.
- **Single responsibility:** Keep `alie/edge/app.py` as a thin factory wiring routers (`routes_chat.py`, `routes_research.py`, `routes_memory.py`), `http_helpers.py`, and `metrics.py`.
- **No silent mutations or weakened reserves:** Do not lower VRAM/RAM/thermal safety reserves, overwrite existing user configs/Modelfiles, kill processes by port/name, or add model downloads to automated tests.
- **No secrets or caches:** Never commit API keys, DPAPI files, model weights, private databases, or build artifacts.
- **Evidence integrity:** Preserve `audit/**` and distinguish mocked/CPU-only evidence from physical GPU qualification. Note that `upstream-core.zip` is absent from this Git checkout, so `release.manifest.json` is not resealed in Edge-only PRs.

---

## 4. Documentation Checks
Whenever adding, moving, or renaming Markdown docs:
1. Update [docs/INDEX.md](./INDEX.md) if the doc is a primary entry point.
2. Run `pytest tests/test_docs_links.py -q` to verify zero broken internal relative links.
3. Keep root `README.md` concise and record release notes in [docs/CHANGELOG.md](./CHANGELOG.md).
