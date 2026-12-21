"""Unit tests for Hugging Face GGUF inspection and Ollama model-slot routes."""
from __future__ import annotations

import asyncio
import json

from fastapi.testclient import TestClient
import httpx
import pytest

from alie.edge.app import create_edge_app
from alie.edge.config import EdgeConfig
from alie.edge.hf_models import (
    classify_vram_fit,
    clean_hf_search_query,
    extract_quant,
    format_hf_search_evidence,
    inspect_hf_ggufs,
    is_hf_query,
    parse_hf_ref,
    resolve_followup_query,
    search_hf_models,
)


def test_parse_hf_ref_accepts_urls_and_short_refs() -> None:
    ref1 = parse_hf_ref("https://huggingface.co/bartowski/Qwen2.5-3B-Instruct-GGUF")
    assert ref1.org == "bartowski"
    assert ref1.repo == "Qwen2.5-3B-Instruct-GGUF"
    assert ref1.ollama_tag("Q4_K_M") == "hf.co/bartowski/Qwen2.5-3B-Instruct-GGUF:Q4_K_M"

    ref2 = parse_hf_ref("https://huggingface.co/org/model-gguf/blob/main/model-Q4_K_M.gguf")
    assert ref2.filename == "model-Q4_K_M.gguf"
    assert ref2.quant == "Q4_K_M"
    assert ref2.ollama_tag() == "hf.co/org/model-gguf:Q4_K_M"

    ref3 = parse_hf_ref("hf.co/unsloth/Qwen3.5-4B-GGUF:Q4_K_M")
    assert ref3.repo_id == "unsloth/Qwen3.5-4B-GGUF"
    assert ref3.quant == "Q4_K_M"


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "http://huggingface.co/org/repo",
        "https://evil.example/org/repo",
        "https://127.0.0.1:8000/org/repo",
        "https://user:pass@huggingface.co/org/repo",
        "https://huggingface.co/org/../etc",
        "hf.co/onlyone",
    ],
)
def test_parse_hf_ref_rejects_unsafe_inputs(bad: str) -> None:
    with pytest.raises(ValueError):
        parse_hf_ref(bad)


def test_extract_quant_and_vram_fit() -> None:
    assert extract_quant("Qwen3.5-4B-Salieri-Q4_K_M.gguf") == "Q4_K_M"
    assert extract_quant("model.iq4_xs.gguf") == "IQ4_XS"
    assert classify_vram_fit(2 * 1024**3, 4096.0) == "fits_gpu"
    assert classify_vram_fit(3 * 1024**3, 4096.0) == "tight"
    assert classify_vram_fit(5 * 1024**3, 4096.0) == "cpu_spill"
    assert classify_vram_fit(12 * 1024**3, 4096.0) == "too_large"
    assert classify_vram_fit(2 * 1024**3, None) == "unknown"


def test_inspect_hf_ggufs_filters_mmproj_and_recommends_q4km() -> None:
    fake_tree = [
        {"type": "file", "path": "README.md", "size": 1200},
        {"type": "file", "path": "mmproj-model-f16.gguf", "size": 800 * 1024**2},
        {"type": "file", "path": "model-Q8_0.gguf", "size": int(4.1 * 1024**3)},
        {"type": "file", "path": "model-Q4_K_M.gguf", "size": int(2.4 * 1024**3)},
        {"type": "file", "path": "model-Q2_K.gguf", "size": int(1.6 * 1024**3)},
    ]

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=fake_tree)

    async def _run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await inspect_hf_ggufs(
                "https://huggingface.co/test/demo-gguf",
                total_vram_mib=4096.0,
                client=client,
            )

    result = asyncio.run(_run())
    assert result["count"] == 3
    assert [v["quant"] for v in result["variants"]] == ["Q2_K", "Q4_K_M", "Q8_0"]
    assert result["recommended"]["quant"] == "Q4_K_M"
    assert result["recommended"]["ollama_tag"] == "hf.co/test/demo-gguf:Q4_K_M"


def test_model_routes_block_offline_and_stream_pull(monkeypatch: pytest.MonkeyPatch) -> None:
    offline_app = create_edge_app(EdgeConfig(offline_mode=True))
    with TestClient(offline_app) as client:
        assert client.post("/v1/models/hf/inspect", json={"url": "hf.co/a/b"}).status_code == 403
        assert client.post("/v1/models/hf/pull", json={"url": "hf.co/a/b:Q4_K_M"}).status_code == 403

    async def fake_stream(_root: str, tag: str):
        yield {"status": "pulling manifest", "model": tag}
        yield {"status": "downloading", "model": tag, "completed": 50, "total": 100, "percent": 50.0}
        yield {"status": "success", "model": tag}

    monkeypatch.setattr("alie.edge.routes_models.stream_ollama_pull", fake_stream)
    online_app = create_edge_app(EdgeConfig(offline_mode=False))
    with TestClient(online_app) as client:
        resp = client.post("/v1/models/hf/pull", json={"url": "https://huggingface.co/test/demo-gguf", "quant": "Q4_K_M"})
        assert resp.status_code == 200
        events = [json.loads(line) for line in resp.text.splitlines() if line.strip()]
        assert len(events) == 3
        assert events[-1]["status"] == "success"
        assert events[0]["model"] == "hf.co/test/demo-gguf:Q4_K_M"


def test_followup_resolution_and_hf_query_detection() -> None:
    assert is_hf_query("how many hf version do we have of that model ?") is True
    assert is_hf_query("fix the bug in calculator.py") is False
    assert clean_hf_search_query("muse 30B how many hf version do we have of that model ?") == "muse 30B"

    msgs = [
        {"role": "user", "content": "what is that new muse 30B model ?"},
        {"role": "assistant", "content": "Muse Glimmer 1.5 is a 30B model."},
        {"role": "user", "content": "how many hf version do we have of that model ?"},
    ]
    resolved = resolve_followup_query("how many hf version do we have of that model ?", msgs)
    assert "muse" in resolved.lower()
    assert "30b" in resolved.lower()


def test_search_hf_models_formats_verified_evidence() -> None:
    fake_rows = [
        {"id": "facebook/Muse-Glimmer-1.5-30B", "downloads": 12500, "likes": 420, "library_name": "transformers"},
        {"id": "bartowski/Muse-Glimmer-1.5-30B-GGUF", "downloads": 8900, "likes": 190, "library_name": "gguf"},
    ]

    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=fake_rows)

    async def _run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await search_hf_models("muse 30B how many hf versions", limit=5, client=client)

    res = asyncio.run(_run())
    assert res["count"] == 2
    assert res["results"][0]["url"] == "https://huggingface.co/facebook/Muse-Glimmer-1.5-30B"
    formatted = format_hf_search_evidence(res)
    assert "facebook/Muse-Glimmer-1.5-30B" in formatted
    assert "bartowski/Muse-Glimmer-1.5-30B-GGUF" in formatted
