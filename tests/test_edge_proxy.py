"""Mocked tests for alie.edge.config, proxy, and create_edge_app."""
from __future__ import annotations

import asyncio
import json
import time

from fastapi.testclient import TestClient
import httpx
import pytest

from alie.edge.app import create_edge_app
from alie.edge.config import EdgeConfig
from alie.edge.governor import ResourceGovernor
from alie.edge.memory import ProjectMemoryStore
from alie.edge.proxy import OllamaProvider, UpstreamError
from alie.edge.router import StateGateRouter
from alie.edge.webrag import AdaptiveWebRAG


def _governor():
    return ResourceGovernor(probe_fn=lambda: {"ram_free_mib": 6000, "vram_free_mib": 900, "gpu_temp_c": 65})


def _provider_with_transport(config: EdgeConfig, handler) -> OllamaProvider:
    prov = OllamaProvider(config)
    asyncio.run(prov.aclose())
    prov._client = httpx.AsyncClient(
        transport=httpx.MockTransport(handler),
        trust_env=False,
        follow_redirects=False,
    )
    return prov


def test_config_loopback_validation_and_auth():
    cfg = EdgeConfig()
    assert cfg.host == '127.0.0.1'
    assert cfg.upstream_v1_url == 'http://127.0.0.1:11434/v1'
    assert cfg.upstream_root_url == 'http://127.0.0.1:11434'

    with pytest.raises(ValueError):
        EdgeConfig(host='0.0.0.0')
    with pytest.raises(ValueError):
        EdgeConfig(upstream_base_url='http://example.com:11434/v1')

    authed = EdgeConfig(gateway_api_key='super-secret-edge-key')
    assert authed.auth_enabled is True
    assert authed.verify_gateway_api_key('super-secret-edge-key') is True
    assert authed.verify_gateway_api_key('wrong-key') is False
    assert authed.verify_gateway_api_key(None) is False
    assert 'super-secret' not in str(authed.safe_summary())


def test_health_ready_models_and_bearer_auth():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/api/tags':
            return httpx.Response(200, json={'models': [{'name': 'qwen3.5-4b-salieri:q4_k_m'}]})
        if request.url.path == '/v1/models':
            return httpx.Response(200, json={'object': 'list', 'data': [{'id': 'qwen3.5-4b-salieri:q4_k_m'}]})
        return httpx.Response(404, json={'error': 'not found'})

    cfg = EdgeConfig(gateway_api_key='edge-test-token')
    prov = _provider_with_transport(cfg, handler)
    app = create_edge_app(cfg, provider=prov, governor=_governor())

    with TestClient(app) as client:
        assert client.get('/health').status_code == 200
        assert client.get('/ready').status_code == 200

        # Auth enforced on /v1/models, /status, /metrics, /routing/stats.
        assert client.get('/v1/models').status_code == 401
        assert client.get('/v1/models', headers={'Authorization': 'Bearer wrong'}).status_code == 401
        ok = client.get('/v1/models', headers={'Authorization': 'Bearer edge-test-token'})
        assert ok.status_code == 200
        assert ok.json()['data'][0]['id'] == 'qwen3.5-4b-salieri:q4_k_m'


def test_non_streaming_passthrough_preserves_tools_reasoning_usage_and_unknown_fields():
    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/api/tags':
            return httpx.Response(200, json={'models': []})
        captured['body'] = json.loads(request.content.decode('utf-8'))
        return httpx.Response(
            200,
            json={
                'id': 'chatcmpl-1',
                'object': 'chat.completion',
                'model': 'qwen3.5-4b-salieri:q4_k_m',
                'choices': [{
                    'index': 0,
                    'message': {
                        'role': 'assistant',
                        'content': None,
                        'reasoning': 'thinking step',
                        'tool_calls': [{'id': 'call_1', 'type': 'function', 'function': {'name': 'read', 'arguments': '{"path":"a.py"}'}}],
                    },
                    'finish_reason': 'tool_calls',
                }],
                'usage': {'prompt_tokens': 12, 'completion_tokens': 8, 'total_tokens': 20},
                'custom_vendor_field': 'preserved',
            },
        )

    cfg = EdgeConfig()
    prov = _provider_with_transport(cfg, handler)
    app = create_edge_app(cfg, provider=prov, governor=_governor())

    req_body = {
        'model': 'qwen3.5-4b-salieri:q4_k_m',
        'messages': [{'role': 'user', 'content': 'Read a.py'}],
        'tools': [{'type': 'function', 'function': {'name': 'read', 'parameters': {'type': 'object'}}}],
        'parallel_tool_calls': True,
        'options': {'num_ctx': 16384},
    }
    with TestClient(app) as client:
        resp = client.post('/v1/chat/completions', json=req_body)
        assert resp.status_code == 200
        assert captured['body']['parallel_tool_calls'] is True
        assert captured['body']['options'] == {'num_ctx': 16384}
        data = resp.json()
        assert data['choices'][0]['message']['reasoning'] == 'thinking step'
        assert data['choices'][0]['message']['tool_calls'][0]['id'] == 'call_1'
        assert data['usage']['total_tokens'] == 20
        assert data['custom_vendor_field'] == 'preserved'


def test_streaming_sse_preserves_fragmented_tool_calls_finish_reason_and_done():
    sse_events = [
        b'data: {"id":"c1","choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"id":"call_9","type":"function","function":{"name":"re","arguments":""}}]}}]}\n\n',
        b'data: {"id":"c1","choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"function":{"name":"ad","arguments":"{\\"path\\":"}}]}}]}\n\n',
        b'data: {"id":"c1","choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"function":{"arguments":"\\"x.py\\"}"}}]},"finish_reason":"tool_calls"}]}\n\n',
        b'data: [DONE]\n\n',
    ]

    class _SSEByteStream(httpx.AsyncByteStream):
        def __init__(self, chunks):
            self._chunks = chunks

        async def __aiter__(self):
            for ch in self._chunks:
                yield ch

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/api/tags':
            return httpx.Response(200, json={'models': []})
        return httpx.Response(
            200,
            headers={'content-type': 'text/event-stream'},
            stream=_SSEByteStream(sse_events),
        )

    cfg = EdgeConfig(sse_keepalive_s=0.0)
    prov = _provider_with_transport(cfg, handler)
    app = create_edge_app(cfg, provider=prov, governor=_governor())

    with TestClient(app) as client:
        resp = client.post(
            '/v1/chat/completions',
            json={
                'model': 'qwen3.5-4b-salieri:q4_k_m',
                'stream': True,
                'messages': [{'role': 'user', 'content': 'Read x.py'}],
            },
        )
        assert resp.status_code == 200
        raw = resp.content
        for ev in sse_events:
            assert ev in raw


def test_upstream_4xx_and_5xx_passthrough():
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/api/tags':
            return httpx.Response(200, json={'models': []})
        body = json.loads(request.content.decode('utf-8'))
        if body.get('model') == 'missing':
            return httpx.Response(404, json={'error': {'message': 'model not found'}})
        return httpx.Response(500, json={'error': {'message': 'backend crash'}})

    cfg = EdgeConfig()
    prov = _provider_with_transport(cfg, handler)
    app = create_edge_app(cfg, provider=prov, governor=_governor())

    with TestClient(app) as client:
        r404 = client.post('/v1/chat/completions', json={'model': 'missing', 'messages': [{'role': 'user', 'content': 'hi'}]})
        assert r404.status_code == 404
        assert 'model not found' in r404.text

        r500 = client.post('/v1/chat/completions', json={'model': 'boom', 'stream': True, 'messages': [{'role': 'user', 'content': 'hi'}]})
        assert r500.status_code == 500
        assert 'backend crash' in r500.text


def test_stream_cancellation_closes_upstream_and_releases_slot():
    closed = asyncio.Event()

    class HangingProvider:
        def capabilities(self):
            return {'provider': 'mock'}

        async def health(self):
            return {'ok': True}

        async def list_models(self):
            raise UpstreamError(501, 'unused')

        async def chat_completion(self, payload, headers=None):
            raise UpstreamError(501, 'unused')

        async def stream_chat_completion(self, payload, headers=None):
            try:
                yield b'data: {"choices":[{"delta":{"content":"hi"}}]}\n\n'
                await asyncio.sleep(10)
            finally:
                closed.set()

        async def aclose(self):
            pass

    async def _run():
        cfg = EdgeConfig(max_concurrent=1, sse_keepalive_s=0.0)
        app = create_edge_app(cfg, provider=HangingProvider(), governor=_governor())
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
            async with client.stream(
                'POST',
                '/v1/chat/completions',
                json={'model': 'm', 'stream': True, 'messages': [{'role': 'user', 'content': 'hi'}]},
            ) as resp:
                assert resp.status_code == 200
                aiter = resp.aiter_bytes()
                chunk = await aiter.__anext__()
                assert b'hi' in chunk
        await asyncio.wait_for(closed.wait(), timeout=2.0)
        assert app.state.metrics.active_requests == 0

    asyncio.run(_run())


def test_create_edge_app_end_to_end_with_real_edge_components(tmp_path):
    """Integration witness: exercises real ResourceGovernor + StateGateRouter + AdaptiveWebRAG + ProjectMemoryStore."""
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == '/api/tags':
            return httpx.Response(200, json={'models': [{'name': 'qwen3.5-4b-salieri:q4_k_m'}]})
        return httpx.Response(200, json={'id': 'c1', 'choices': [{'message': {'role': 'assistant', 'content': 'ok'}}]})

    cfg = EdgeConfig(enable_web_rag=True, enable_memory=True, offline_mode=False)
    prov = _provider_with_transport(cfg, handler)
    gov = ResourceGovernor(
        probe_fn=lambda: {
            'vram_free_mib': 830.0,
            'ram_free_mib': 6000.0,
            'gpu_temp_c': 65.0,
            'probe_errors': [],
            'measured_unix': time.time(),
        }
    )
    router = StateGateRouter(enable_web_rag=True, enable_memory=True)
    rag = AdaptiveWebRAG(fetcher=lambda q: [{'url': 'https://example.com', 'title': 'T', 'snippet': 'S'}])
    mem = ProjectMemoryStore(tmp_path / 'e2e.db')
    try:
        app = create_edge_app(cfg, provider=prov, governor=gov, router=router, webrag=rag, memory=mem)
        with TestClient(app) as client:
            resp = client.post(
                '/v1/chat/completions',
                headers={'x-alie-project-id': 'proj-e2e'},
                json={'model': 'qwen3.5-4b-salieri:q4_k_m', 'messages': [{'role': 'user', 'content': 'hello'}]},
            )
            assert resp.status_code == 200
    finally:
        mem.close()
