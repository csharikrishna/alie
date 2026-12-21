"""Defect witnesses for the Edge gateway's resource and trust boundaries."""
import asyncio
import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from alie.edge.app import create_edge_app
from alie.edge.config import EdgeConfig
from alie.edge.governor import AdmissionRejected, ResourceGovernor
from alie.edge.memory import ProjectMemoryStore
from alie.edge.proxy import OllamaProvider
from alie.edge.webrag import AdaptiveWebRAG


def governor(**kwargs):
    return ResourceGovernor(probe_fn=lambda: {
        "ram_free_mib": 6000, "vram_free_mib": 837, "gpu_temp_c": 65,
    }, **kwargs)


def provider(config, handler):
    p = OllamaProvider(config)
    asyncio.run(p.aclose())
    p._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return p


def ask(text, **extra):
    return {"model": "salieri", "messages": [{"role": "user", "content": text}], **extra}


def test_simultaneous_burst_reserves_capacity_before_await():
    async def run():
        g = governor(max_queue=0)
        release = asyncio.Event()
        entered = asyncio.Event()

        async def attempt():
            try:
                async with g.acquire():
                    entered.set()
                    await release.wait()
                return "success"
            except AdmissionRejected as exc:
                return exc.reason

        tasks = [asyncio.create_task(attempt()) for _ in range(20)]
        await entered.wait()
        await asyncio.sleep(0.03)
        release.set()
        results = await asyncio.gather(*tasks)
        assert results.count("success") == 1
        assert results.count("queue_full") == 19
        assert g.stats()["active"] == g.stats()["queued"] == 0

    asyncio.run(run())


def test_critical_admission_rejects_before_external_retrieval():
    config = EdgeConfig(enable_web_rag=True)
    calls = []
    g = ResourceGovernor(probe_fn=lambda: {"ram_free_mib": 1000, "vram_free_mib": 837})
    rag = AdaptiveWebRAG(fetcher=lambda query: calls.append(query) or [])
    p = provider(config, lambda _: httpx.Response(200, json={}))
    with TestClient(create_edge_app(config, p, g, webrag=rag)) as client:
        r = client.post("/v1/chat/completions", json=ask("latest Python version"))
        assert r.status_code == 503
        assert calls == []


def test_direct_uses_one_resource_probe_and_preserves_payload():
    config = EdgeConfig()
    probes, captured = [], []
    g = ResourceGovernor(probe_fn=lambda: probes.append(1) or {"ram_free_mib": 6000, "vram_free_mib": 837})
    p = provider(config, lambda r: captured.append(json.loads(r.content)) or httpx.Response(200, json={}))
    original = ask("Read main.py", tools=[{"type": "function", "function": {"name": "read"}}])
    with TestClient(create_edge_app(config, p, g)) as client:
        assert client.post("/v1/chat/completions", json=original).status_code == 200
        assert captured == [original]
        assert len(probes) == 1


def test_oversized_context_rejected_before_upstream():
    config = EdgeConfig()
    calls = []
    p = provider(config, lambda r: calls.append(r) or httpx.Response(200, json={}))
    with TestClient(create_edge_app(config, p, governor())) as client:
        r = client.post("/v1/chat/completions", json=ask("x" * 60000))
        assert r.status_code == 400
        assert r.json()["error"]["type"] == "context_length_exceeded"
        assert calls == []


def test_memory_without_explicit_scope_never_injected_or_written(tmp_path):
    config = EdgeConfig(enable_memory=True)
    captured = []
    p = provider(config, lambda r: captured.append(json.loads(r.content)) or httpx.Response(200, json={}))
    mem = ProjectMemoryStore(tmp_path / "memory.db")
    try:
        mem.add("default", "architecture_decision", "previous decision was confidential")
        payload = ask("What was our previous decision?")
        with TestClient(create_edge_app(config, p, governor(), memory=mem)) as client:
            assert client.post("/v1/chat/completions", json=payload).status_code == 200
            assert captured == [payload]
            assert client.post("/v1/memory", json={"content": "test"}).status_code == 400
            assert client.get("/v1/memory").status_code == 400
            assert client.post("/v1/memory", headers={"x-alie-project-id": "p1"}, json={"content": "test"}).status_code == 201
    finally:
        mem.close()


def test_unscoped_cache_and_query_privacy():
    calls = []
    rag = AdaptiveWebRAG(fetcher=lambda q: calls.append(q) or [{"url": "https://example.com", "snippet": "fact"}])
    rag.retrieve("latest Python version", project_id="p1")
    rag.retrieve("latest Python version", project_id="p1")
    assert len(calls) == 2
    assert rag.retrieve(r"latest version C:\Private\secret.py") == []
    assert len(calls) == 2


def test_retrieval_sends_clean_query_and_does_not_repeat_on_tool_continuation():
    config = EdgeConfig(enable_web_rag=True)
    calls, captured = [], []
    rag = AdaptiveWebRAG(fetcher=lambda q: calls.append(q) or [{"url": "https://example.com", "snippet": "public fact"}])
    p = provider(config, lambda r: captured.append(json.loads(r.content)) or httpx.Response(200, json={}))
    payload = ask("<system-reminder>private internal source text</system-reminder>latest Python version")
    with TestClient(create_edge_app(config, p, governor(), webrag=rag)) as client:
        assert client.post("/v1/chat/completions", json=payload).status_code == 200
        assert calls == ["latest Python version"]
        assert "public fact" in captured[-1]["messages"][-1]["content"]
        payload["messages"] += [{"role": "assistant", "tool_calls": []}, {"role": "tool", "content": "latest release", "tool_call_id": "t"}]
        assert client.post("/v1/chat/completions", json=payload).status_code == 200
        assert len(calls) == 1
        assert captured[-1] == payload


@pytest.mark.parametrize("remote", [False, True])
def test_stream_heartbeat_before_first_token_and_disconnect_cleanup(remote):
    async def run():
        cfg = EdgeConfig(sse_keepalive_s=0.01, **({
            "host": "100.101.102.103", "allow_non_loopback": True,
            "gateway_api_key": "test-remote-key",
        } if remote else {}))
        closed = asyncio.Event()

        class Delayed(httpx.AsyncByteStream):
            async def __aiter__(self):
                await asyncio.sleep(5)
                yield b"data: [DONE]\n\n"

            async def aclose(self):
                closed.set()

        p = OllamaProvider(cfg)
        await p.aclose()
        p._client = httpx.AsyncClient(transport=httpx.MockTransport(
            lambda _: httpx.Response(200, stream=Delayed(), headers={"content-type": "text/event-stream"})
        ))
        g = governor()
        app = create_edge_app(cfg, p, g)
        disconnected = asyncio.Event()
        chunks = []
        sent_request = False

        async def receive():
            nonlocal sent_request
            if not sent_request:
                sent_request = True
                return {"type": "http.request", "body": json.dumps(ask("hi", stream=True)).encode(), "more_body": False}
            await disconnected.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            if message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))
                if b": keepalive" in chunks[-1]:
                    disconnected.set()

        scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
                 "http_version": "1.1", "method": "POST", "scheme": "http",
                 "path": "/v1/chat/completions", "raw_path": b"/v1/chat/completions",
                 "query_string": b"", "headers": [(b"content-type", b"application/json")],
                 "client": ("127.0.0.1", 1), "server": ("127.0.0.1", 8000)}
        if remote:
            scope["headers"].extend([(b"host", b"100.101.102.103:8000"), (b"authorization", b"Bearer test-remote-key")])
            scope["client"] = ("100.101.102.104", 1)
            scope["server"] = ("100.101.102.103", 8000)
        await asyncio.wait_for(app(scope, receive, send), timeout=1)
        assert any(b": keepalive" in c for c in chunks)
        assert closed.is_set()
        assert g.stats()["active"] == 0
        await p.aclose()

    asyncio.run(run())


def test_missing_done_and_transport_errors_are_not_reported_as_success():
    class Truncated(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'data: {"choices":[{"delta":{"content":"partial"}}]}\n\n'

    cfg = EdgeConfig()
    p = provider(cfg, lambda _: httpx.Response(200, stream=Truncated(), headers={"content-type": "text/event-stream"}))
    g = governor()
    app = create_edge_app(cfg, p, g)
    with TestClient(app, raise_server_exceptions=False) as client:
        client.post("/v1/chat/completions", json=ask("hi", stream=True))
        assert g.stats()["active"] == 0
        assert g.stats()["circuit_failures"] == 1
        assert client.get("/metrics").json()["requests_error"] == 1


def test_zero_web_budget_is_valid_and_does_not_fetch():
    config = EdgeConfig(enable_web_rag=True, web_evidence_max_tokens=0)
    calls = []
    rag = AdaptiveWebRAG(fetcher=lambda q: calls.append(q) or [])
    p = provider(config, lambda r: httpx.Response(200, json={}))
    with TestClient(create_edge_app(config, p, governor(), webrag=rag)) as client:
        assert client.post("/v1/chat/completions", json=ask("latest Python version")).status_code == 200
        assert calls == []


def test_proactive_upstream_context_mismatch_returns_503_not_400():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [
                {"name": "qwen3.5-4b-salieri:q4_k_m", "model": "qwen3.5-4b-salieri:q4_k_m", "context_length": 8192}
            ]})
        if req.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3.5-4b-salieri:q4_k_m"}]})
        if req.url.path == "/api/generate":
            pytest.fail("Default context check must never reload the model")
        raise AssertionError(f"Should not forward oversized request to Ollama: {req.url}")

    cfg = EdgeConfig(context_window=16384, default_output_tokens=1024, context_safety_tokens=512)
    p = provider(cfg, handler)
    with TestClient(create_edge_app(cfg, p, governor())) as client:
        ready = client.get("/ready")
        assert ready.status_code == 503
        assert ready.json()["context_mismatch"] is True
        assert ready.json()["context_mismatches"] == {"qwen3.5-4b-salieri:q4_k_m": 8192}

        big_prompt = "x" * 34000  # ~8,500 est tokens: fits 16384, overflows 8192
        resp = client.post("/v1/chat/completions", json={
            "model": "qwen3.5-4b-salieri:q4_k_m",
            "stream": True,
            "messages": [{"role": "user", "content": big_prompt}],
        })
        assert resp.status_code == 503
        assert resp.json()["error"]["type"] == "upstream_context_mismatch"
        assert "8192" in resp.json()["error"]["message"]
        assert "16384" in resp.json()["error"]["message"]


def test_reactive_ollama_context_mismatch_rewritten_to_503():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        return httpx.Response(
            400,
            json={"error": {"message": "request (9169 tokens) exceeds the available context size (8192 tokens), try increasing it"}},
        )

    cfg = EdgeConfig(context_window=16384)
    p = provider(cfg, handler)
    with TestClient(create_edge_app(cfg, p, governor())) as client:
        resp = client.post("/v1/chat/completions", json={
            "model": "qwen3.5-4b-salieri:q4_k_m",
            "stream": True,
            "messages": [{"role": "user", "content": "hi"}],
        })
        assert resp.status_code == 503
        assert resp.json()["error"]["type"] == "upstream_context_mismatch"
        assert "8192" in resp.json()["error"]["message"]


def test_genuine_context_overflow_at_expected_window_stays_400():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        return httpx.Response(
            400,
            json={"error": {"message": "request (17000 tokens) exceeds the available context size (16384 tokens), try increasing it"}},
        )

    cfg = EdgeConfig(context_window=16384)
    p = provider(cfg, handler)
    with TestClient(create_edge_app(cfg, p, governor())) as client:
        resp = client.post("/v1/chat/completions", json={
            "model": "qwen3.5-4b-salieri:q4_k_m",
            "stream": False,
            "messages": [{"role": "user", "content": "hi"}],
        })
        assert resp.status_code == 400


def test_loaded_context_matching_window_stays_ready_and_passes_through():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [
                {"name": "qwen3.5-4b-salieri:q4_k_m", "model": "qwen3.5-4b-salieri:q4_k_m", "context_length": 16384}
            ]})
        if req.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "qwen3.5-4b-salieri:q4_k_m"}]})
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": "OK"}}]})

    cfg = EdgeConfig(context_window=16384)
    p = provider(cfg, handler)
    with TestClient(create_edge_app(cfg, p, governor())) as client:
        ready = client.get("/ready")
        assert ready.status_code == 200
        assert ready.json().get("context_mismatch") is None
        resp = client.post("/v1/chat/completions", json={
            "model": "qwen3.5-4b-salieri:q4_k_m",
            "stream": False,
            "messages": [{"role": "user", "content": "hi"}],
        })
        assert resp.status_code == 200


def test_auto_heal_reloads_ollama_to_expected_context_and_succeeds():
    state = {"ctx": 8192, "reloads": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [
                {"name": "qwen3.5-4b-salieri:q4_k_m", "model": "qwen3.5-4b-salieri:q4_k_m", "context_length": state["ctx"]}
            ]})
        if req.url.path == "/api/generate":
            body = json.loads(req.content.decode("utf-8"))
            assert body["options"]["num_ctx"] == 16384
            state["ctx"] = 16384
            state["reloads"] += 1
            return httpx.Response(200, json={"done": True})
        if req.url.path == "/v1/chat/completions":
            return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {"content": "HEALED"}}]})
        return httpx.Response(404)

    cfg = EdgeConfig(context_window=16384, default_output_tokens=1024, context_safety_tokens=512, auto_heal_context=True)
    p = provider(cfg, handler)
    with TestClient(create_edge_app(cfg, p, governor())) as client:
        big_prompt = "x" * 34000
        resp = client.post("/v1/chat/completions", json={
            "model": "qwen3.5-4b-salieri:q4_k_m",
            "stream": False,
            "messages": [{"role": "user", "content": big_prompt}],
        })
        assert resp.status_code == 200
        assert resp.json()["choices"][0]["message"]["content"] == "HEALED"
        assert state["reloads"] == 1
        assert state["ctx"] == 16384
