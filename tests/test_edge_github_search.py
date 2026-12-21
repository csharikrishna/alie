"""Unit tests for the read-only GitHub repository search helper."""
from __future__ import annotations

import asyncio

import httpx

from alie.edge.github_search import (
    clean_github_search_query,
    format_github_search_evidence,
    is_github_query,
    search_github_repos,
)


def test_github_query_detection_and_cleaning() -> None:
    assert is_github_query("find the github repo for opencode") is True
    assert is_github_query("best open source local llm repos") is True
    assert is_github_query("fix the bug in calculator.py") is False
    assert clean_github_search_query("find the github repo for opencode") == "opencode"


def test_search_github_repos_formats_verified_evidence() -> None:
    fake_payload = {
        "items": [
            {
                "full_name": "anomalyco/opencode",
                "html_url": "https://github.com/anomalyco/opencode",
                "stargazers_count": 42000,
                "language": "TypeScript",
                "description": "The AI coding agent built for the terminal.",
            }
        ]
    }

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=fake_payload)

    async def _run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await search_github_repos("find github repo opencode", limit=5, client=client)

    res = asyncio.run(_run())
    assert res["count"] == 1
    assert res["results"][0]["full_name"] == "anomalyco/opencode"
    formatted = format_github_search_evidence(res)
    assert "anomalyco/opencode" in formatted
    assert "42000 stars" in formatted
