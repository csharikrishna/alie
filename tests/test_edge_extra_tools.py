"""Unit tests for GitHub release/README, PyPI/npm, arXiv, and alie_memory tool."""
from __future__ import annotations

import asyncio

import httpx

from alie.edge.arxiv_search import (
    clean_arxiv_query,
    format_arxiv_evidence,
    is_arxiv_query,
    search_arxiv_papers,
)
from alie.edge.config import EdgeConfig
from alie.edge.github_search import (
    extract_github_repo_slug,
    fetch_github_release_and_readme,
    format_github_detail_evidence,
    wants_github_detail,
)
from alie.edge.opencode_memory import render_memory_tool
from alie.edge.registry_search import (
    extract_package_candidate,
    format_registry_evidence,
    is_registry_query,
    lookup_package_from_query,
)
from alie.edge.setup import build_profile


def test_github_release_and_readme_fetcher() -> None:
    assert extract_github_repo_slug("what changed in anomalyco/opencode latest release?") == ("anomalyco", "opencode")
    assert extract_github_repo_slug("edit C:/Users/foo/bar.py") is None
    assert wants_github_detail("what changed in anomalyco/opencode latest release?") is True

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/releases/latest"):
            return httpx.Response(200, json={
                "tag_name": "v1.19.6",
                "name": "v1.19.6",
                "published_at": "2026-12-10T00:00:00Z",
                "html_url": "https://github.com/anomalyco/opencode/releases/tag/v1.19.6",
                "body": "Bug fixes and faster streaming.",
            })
        if req.url.path.endswith("/readme"):
            return httpx.Response(200, text="# OpenCode\nInstall with npm install -g opencode-ai.")
        return httpx.Response(404)

    async def _run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await fetch_github_release_and_readme("anomalyco", "opencode", client=client)

    detail = asyncio.run(_run())
    text = format_github_detail_evidence(detail)
    assert "v1.19.6" in text
    assert "npm install -g opencode-ai" in text


def test_registry_lookup_pypi_and_npm() -> None:
    assert is_registry_query("latest fastapi version") is True
    assert is_registry_query("fix calculator.py") is False
    assert extract_package_candidate("latest fastapi version") == "fastapi"

    def handler(req: httpx.Request) -> httpx.Response:
        if "pypi.org" in str(req.url):
            return httpx.Response(200, json={
                "info": {"name": "fastapi", "version": "0.128.2", "summary": "FastAPI web framework", "package_url": "https://pypi.org/project/fastapi/"}
            })
        if "registry.npmjs.org" in str(req.url):
            return httpx.Response(200, json={"name": "vite", "version": "7.0.1", "description": "Frontend tooling"})
        return httpx.Response(404)

    async def _run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            py = await lookup_package_from_query("latest fastapi version", client=client)
            js = await lookup_package_from_query("latest npm vite version", client=client)
            return py, js

    py, js = asyncio.run(_run())
    assert py and py["registry"] == "pypi" and py["version"] == "0.128.2"
    assert js and js["registry"] == "npm" and js["version"] == "7.0.1"
    assert "0.128.2" in format_registry_evidence(py)


def test_arxiv_paper_search() -> None:
    assert is_arxiv_query("find arxiv papers on hybrid linear attention") is True
    assert is_arxiv_query("run pytest") is False
    assert clean_arxiv_query("find arxiv papers on hybrid linear attention") == "hybrid linear attention"

    xml = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <id>http://arxiv.org/abs/2612.00001v1</id>
        <published>2026-12-01T00:00:00Z</published>
        <title>Hybrid Linear Attention for Edge GPUs</title>
        <summary>Efficient KV cache reduction on 4GB GPUs.</summary>
        <author><name>A. Researcher</name></author>
      </entry>
    </feed>"""

    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text=xml, headers={"Content-Type": "application/atom+xml"})

    async def _run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await search_arxiv_papers("arxiv paper hybrid linear attention", client=client)

    res = asyncio.run(_run())
    assert res["count"] == 1
    ev = format_arxiv_evidence(res)
    assert "Hybrid Linear Attention for Edge GPUs" in ev
    assert "2026-12-01" in ev


def test_memory_tool_render_and_opt_in_profile() -> None:
    js = render_memory_tool("http://127.0.0.1:8000/v1", "proj-mem")
    assert '"http://127.0.0.1:8000"' in js
    assert '"proj-mem"' in js
    assert 'permission: "alie_memory"' in js
    assert "/v1/memory" in js

    cfg = EdgeConfig(offline_mode=False, strict_core_tools=True, enable_memory=True)
    off = build_profile(cfg, "demo", lean_agent=True, memory_tool=False)
    assert "alie_memory" not in off["permission"]
    on = build_profile(cfg, "demo", lean_agent=True, memory_tool=True)
    assert on["permission"]["alie_memory"] == "ask"
    assert "alie_memory" in on["agent"]["build"]["prompt"]
