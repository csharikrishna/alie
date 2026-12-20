"""Runtime/fit/cache contracts, entirely deterministic and off GPU."""
import asyncio
import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from alie.edge.app import create_edge_app
from alie.edge.config import EdgeConfig
from alie.edge.governor import ResourceGovernor
from alie.edge.performance import plan_fit
from alie.edge.proxy import LlamaCppProvider, OllamaProvider
from alie.edge.research import ParallelResearch
from alie.edge.setup import build_profile
from alie.edge.webrag import AdaptiveWebRAG
from alie.edge.workstation import CompletionObserver


def cfg(**kwargs):
    return EdgeConfig(upstream_kind="llamacpp", runtime_model="qwen-test",
                      upstream_base_url="http://127.0.0.1:8080/v1", **kwargs)


def provider(config, handler, cls=LlamaCppProvider):
    p = cls(config)
    asyncio.run(p.aclose())
    p._client = httpx.AsyncClient(transport=httpx.MockTransport(handler), trust_env=False)
    return p


def governor(temp=65):
    return ResourceGovernor(probe_fn=lambda: {"ram_free_mib": 6000,
                             "vram_free_mib": 1500, "gpu_temp_c": temp})


def test_native_context_verified_and_model_pinned():
    calls = []
    ctx = {"default_generation_settings": {"n_ctx": 16384}, "total_slots": 1}
    def handle(req):
        calls.append(req.url.path)
        data = {"/health": {"status": "ok"}, "/v1/models": {"data":[{"id":"qwen-test"}]},
                "/props": ctx, "/v1/chat/completions": {"choices":[{"message":{"content":"ok"}}]}}
        return httpx.Response(200, json=data[req.url.path])
    c = cfg()
    with TestClient(create_edge_app(c, provider(c, handle), governor())) as client:
        assert client.get("/ready").json()["upstream"]["context_source"] == "native"
        assert client.post("/v1/chat/completions", json={"model":"wrong", "messages":[]}).status_code == 400
        payload = {"model":"qwen-test", "messages":[{"role":"user","content":"hello"}]}
        assert client.post("/v1/chat/completions", json=payload).status_code == 200
        assert calls.count("/props") == 1
        ctx["total_slots"] = 2
        assert client.get("/ready").status_code == 503
        assert client.post("/v1/chat/completions", json=payload).status_code == 503
        assert calls.count("/v1/chat/completions") == 1
    assert not any(path.startswith("/api/") for path in calls)


def test_qwen4_variants_and_fit():
    c = cfg(reasoning_profile="qwen4")
    assert c.normalize_reasoning("none") == "off"
    assert set(build_profile(c, "qwen-test")["provider"]["alie"]["models"]["qwen-test"]["variants"]) == {"off","low","high","xhigh"}
    with pytest.raises(ValueError):
        c.normalize_reasoning("medium")
    with pytest.raises(ValueError):
        EdgeConfig(upstream_kind="llamacpp")
    assert plan_fit(weights_mib=8000, available_vram_mib=11000, available_ram_mib=10000,
                    kv_mib=512, context=16384)["resident_fit_candidate"]
    assert not plan_fit(weights_mib=14000, ple_mib=11000, available_vram_mib=11000,
                        available_ram_mib=10000, kv_mib=512, context=16384)["resident_fit_candidate"]


def test_cache_only_scope_and_expiry(monkeypatch):
    calls = []
    rag = AdaptiveWebRAG(fetcher=lambda q: calls.append(q) or [{"url":"https://example.com/python",
                           "title":"Python release", "snippet":"Python release information."}],
                         ttl_s=300, fresh_ttl_s=10)
    scope = {"project_id":"a", "session_id":"one"}
    assert not rag.retrieve("latest Python version", cache_only=True, **scope)
    assert rag.retrieve("latest Python version", **scope)
    assert rag.retrieve("latest Python version", cache_only=True, **scope)
    assert not rag.retrieve("latest Python version", cache_only=True, project_id="b", session_id="one")
    assert not rag.retrieve("latest Python version", cache_only=True, project_id="a")
    assert len(calls) == 1
    from alie.edge import webrag
    now = time.monotonic()
    monkeypatch.setattr(webrag.time, "monotonic", lambda: now + 11)
    assert not rag.retrieve("latest Python version", cache_only=True, **scope)
    assert len(calls) == 1
    assert rag.stats()["ttl_expired"] == 1


def test_soft_pressure_only_uses_scoped_cache():
    calls = []
    rag = AdaptiveWebRAG(fetcher=lambda q: calls.append(q) or [{"url":"https://example.com/python",
                         "title":"Python release", "snippet":"Python release information."}])
    assert rag.retrieve("latest Python version", project_id="a", session_id="one")
    c = EdgeConfig(enable_web_rag=True, research_cache_under_pressure=True)
    captures = []
    def handle(r):
        if r.url.path.endswith("completions"):
            captures.append(json.loads(r.content))
        return httpx.Response(200, json={})
    with TestClient(create_edge_app(c, provider(c, handle, OllamaProvider), governor(85), webrag=rag)) as client:
        headers = {"x-alie-project-id":"a","x-alie-session-id":"one"}
        payload = {"model":"fixture", "messages":[{"role":"user","content":"latest Python version"}]}
        r = client.post("/v1/chat/completions", headers=headers, json=payload)
        assert r.status_code == 200 and r.headers["x-alie-pressure-bypass"] == "true"
        assert "example.com" in json.dumps(captures[-1])
        payload["messages"][0]["content"] = "latest Rust version"
        assert client.post("/v1/chat/completions", headers=headers, json=payload).status_code == 200
    assert len(calls) == 1


def test_native_cache_metrics_and_real_first_token():
    o = CompletionObserver()
    o.observe({"choices":[{"delta":{"role":"assistant"}}]})
    assert not o.first_token_seen
    o.observe({"choices":[{"delta":{"content":"x"}}],
               "usage":{"prompt_tokens":42,"prompt_tokens_details":{"cached_tokens":40}},
               "timings":{"prompt_n":2,"prompt_ms":1.5,"predicted_n":1,"unsafe":"private"}})
    assert o.first_token_seen
    assert o.report()["native_usage"]["cached_tokens"] == 40
    assert o.report()["native_timings"] == {"prompt_n":2,"prompt_ms":1.5,"predicted_n":1}


def test_research_cutoff_waits_for_broad_search_and_diversity():
    def collect(name, query, deadline, url):
        if name == "news":
            time.sleep(.5)
            return []
        if name == "parallel":
            return [{"url":f"https://host{i}.example/doc", "title":"Python release",
                     "snippet":f"Python version source {i}", "provider":name} for i in range(5)]
        return []
    r = ParallelResearch(parallel_search=True, early_exit=True, page_fetch=False, deadline_s=1.0, collect=collect)
    assert len(r("Python release")) == 5
    assert r.stats()["providers"].get("news:cutoff") == 1


def test_remote_native_sse_auth_and_reasoning_effort():
    def handle(req):
        if req.url.path == "/health":
            return httpx.Response(200, json={"status":"ok"})
        if req.url.path == "/v1/models":
            return httpx.Response(200, json={"data":[{"id":"qwen-test"}]})
        if req.url.path == "/props":
            return httpx.Response(200, json={"default_generation_settings":{"n_ctx":16384}, "total_slots":1})
        payload = json.loads(req.content)
        assert payload["reasoning_effort"] == "off"
        return httpx.Response(200, headers={"content-type":"text/event-stream"},
            content=b'data: {"choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"id":"call1","type":"function","function":{"name":"read","arguments":"{}"}}]},"finish_reason":"tool_calls"}]}\n\ndata: [DONE]\n\n')
    c = cfg(host="100.64.0.10", allow_non_loopback=True, gateway_api_key="test-key",
            default_project_id="project", lock_project_scope=True, reasoning_profile="qwen4")
    with TestClient(create_edge_app(c, provider(c, handle), governor()), base_url="http://100.64.0.10:8000") as client:
        payload = {"model":"qwen-test", "messages":[{"role":"user","content":"read a file"}],
                   "reasoning_effort":"none", "stream":True}
        assert client.post("/v1/chat/completions", json=payload).status_code == 401
        headers = {"Authorization":"Bearer test-key","x-alie-project-id":"project"}
        result = client.post("/v1/chat/completions", json=payload, headers=headers)
        assert result.status_code == 200 and "tool_calls" in result.text and "[DONE]" in result.text
        assert client.get("/metrics", headers=headers).json()["last_ttft_ms"] is not None


def test_recovery_respects_max_completion_and_soft_pressure():
    def run(temp):
        captured = []
        def handle(req):
            if req.url.path == "/api/ps":
                return httpx.Response(200,json={"models":[]})
            payload = json.loads(req.content)
            captured.append(payload)
            if len(captured) == 1:
                return httpx.Response(200, json={"choices":[{"finish_reason":"stop","message":{"reasoning_content":"reason"}}]})
            assert "max_completion_tokens" not in payload and payload["max_tokens"] == 128
            assert payload["reasoning_effort"] == "off"
            return httpx.Response(200, json={"choices":[{"message":{"content":"final"}}]})
        c = EdgeConfig(recover_reasoning_only_final=True, reasoning_profile="qwen4")
        with TestClient(create_edge_app(c, provider(c, handle, OllamaProvider), governor(temp))) as client:
            result = client.post("/v1/chat/completions",json={"model":"qwen-test", "max_completion_tokens":128,
                                 "messages":[{"role":"user","content":"hello"}]})
            assert result.status_code == 200
        return captured
    assert len(run(65)) == 2
    assert len(run(85)) == 1
