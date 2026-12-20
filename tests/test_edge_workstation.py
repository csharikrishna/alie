"""Workstation regression witnesses; no model, GPU or public internet required."""
import asyncio
import json
import socket
import sys

import httpx
import pytest
from fastapi.testclient import TestClient

from alie.edge.app import create_edge_app
from alie.edge.benchmark import fixture, synthetic
from alie.edge.config import EdgeConfig, load_config
from alie.edge.governor import ResourceGovernor
from alie.edge.setup import main
from alie.edge.workstation import CompletionObserver, compact_tools
from alie.edge.webrag import AdaptiveWebRAG
from alie.zcode_compat import fetch_web_rag_snippets
from alie.edge.proxy import OllamaProvider


def governor():
    return ResourceGovernor(probe_fn=lambda: {"ram_free_mib": 6000, "vram_free_mib": 837, "gpu_temp_c": 65})


def provider(config, handler):
    p = OllamaProvider(config)
    asyncio.run(p.aclose())
    p._client = httpx.AsyncClient(transport=httpx.MockTransport(handler), trust_env=False, follow_redirects=False)
    return p


def ask(text, **extra):
    return {"model": "salieri", "messages": [{"role": "user", "content": text}], **extra}


def test_compaction_changes_only_recognized_descriptions():
    payload = fixture()
    payload["tools"].append({"type": "function", "function": {
        "name": "read", "description": "custom function " * 100,
        "parameters": {"type": "object", "properties": {"url": {}}, "required": ["url"]}}})
    copy = json.loads(json.dumps(payload))
    compacted, count = compact_tools(payload)
    assert count == 6 and payload == copy
    assert compacted["messages"] == copy["messages"]
    for old, new in zip(copy["tools"], compacted["tools"]):
        assert {k: v for k, v in old["function"].items() if k != "description"} == {
            k: v for k, v in new["function"].items() if k != "description"}
    assert compacted["tools"][-1] == copy["tools"][-1]
    assert synthetic(10)["saved_tokens_est"] > 1000


def test_compaction_can_admit_request_that_did_not_fit():
    payload = {**fixture(), "model": "salieri", "max_tokens": 128}
    old = EdgeConfig(context_window=2048)
    with TestClient(create_edge_app(old, provider(old, lambda _: httpx.Response(200, json={})), governor())) as client:
        assert client.post("/v1/chat/completions", json=payload).status_code == 400
    cfg = EdgeConfig(context_window=2048, compact_tool_descriptions=True)
    captures = []
    with TestClient(create_edge_app(cfg, provider(cfg, lambda r: captures.append(json.loads(r.content)) or httpx.Response(200, json={
        "usage": {"prompt_tokens": 710}, "choices": [{"finish_reason": "stop", "message": {"content": "READY"}}]
    })), governor())) as client:
        response = client.post("/v1/chat/completions", json=payload)
        assert response.status_code == 200
        assert int(response.headers["x-alie-prompt-saved-est"]) > 1000
        assert captures[0]["messages"] == payload["messages"]
        metrics = client.get("/metrics").json()
        assert metrics["last_context"]["native_usage"]["prompt_tokens"] == 710
        assert metrics["saved_prompt_tokens_est_total"] > 1000


def test_pressure_is_configurable_and_visible():
    with pytest.raises(ValueError):
        EdgeConfig(soft_temp_c=91, critical_temp_c=90)
    cfg = EdgeConfig(enable_web_rag=True, soft_temp_c=70, critical_temp_c=90)
    g = ResourceGovernor(soft_temp_c=cfg.soft_temp_c, critical_temp_c=cfg.critical_temp_c,
                         probe_fn=lambda: {"ram_free_mib": 6000, "vram_free_mib": 837, "gpu_temp_c": 75})
    calls = []
    rag = AdaptiveWebRAG(fetcher=lambda q: calls.append(q) or [])
    with TestClient(create_edge_app(cfg, provider(cfg, lambda _: httpx.Response(200, json={})), g, webrag=rag)) as client:
        response = client.post("/v1/chat/completions", json=ask("latest Python version"))
        assert response.headers["x-alie-pressure-bypass"] == "true"
        assert client.get("/metrics").json()["pressure_bypasses"] == 1
        assert not calls


def test_reasoning_observation_not_rewrite_and_explicit_options_win():
    cfg = EdgeConfig(default_reasoning_effort="none")
    data = {"choices": [{"finish_reason": "stop", "message": {"reasoning_content": "private", "content": ""}}]}
    seen = []
    with TestClient(create_edge_app(cfg, provider(cfg, lambda r: seen.append(json.loads(r.content)) or httpx.Response(200, json=data)), governor())) as client:
        response = client.post("/v1/chat/completions", json=ask("hello", reasoning_effort="high"))
        assert response.json() == data and seen[-1]["reasoning_effort"] == "high"
        assert response.headers["x-alie-reasoning-only-final"] == "true"
        client.post("/v1/chat/completions", json=ask("hello"))
        assert seen[-1]["reasoning_effort"] == "none"
        assert client.get("/metrics").json()["reasoning_only_finals"] == 2


def test_fragmented_observer_handles_native_tools_and_usage():
    observer = CompletionObserver()
    chunks = [{"choices":[{"index":0,"delta":{"reasoning":"x"}}]},
              {"choices":[{"index":0,"delta":{"tool_calls":[{"index":0}]},"finish_reason":"stop"}]},
              {"choices":[],"usage":{"prompt_tokens":42}}]
    raw = b"".join(b"data: " + json.dumps(chunk).encode() + b"\n\n" for chunk in chunks)
    for offset in range(0, len(raw), 7):
        observer.feed(raw[offset:offset+7])
    assert observer.report() == {"native_usage":{"prompt_tokens":42}, "reasoning_only_final":False}
    observer.feed(b"x" * (observer.MAX_LINE + 1))
    assert observer.disabled


def test_setup_generic_and_safe(tmp_path, monkeypatch):
    workspace = tmp_path / "my repo"
    workspace.mkdir()
    monkeypatch.setattr(sys, "argv", ["setup", "--workspace", str(workspace), "--state-dir", str(tmp_path / "state"),
                                      "--model", "custom-14b", "--context", "32768", "--port", "8092", "--memory", "--compact-tools"])
    assert main() == 0
    config_path = next((tmp_path / "state").rglob("edge.yaml"))
    profile_path = config_path.with_name("opencode.alie.json")
    cfg = load_config(config_path)
    profile = json.loads(profile_path.read_text())
    assert cfg.enable_memory and cfg.offline_mode and cfg.compact_tool_descriptions
    assert cfg.default_session_id is None
    assert profile["provider"]["alie"]["options"]["headers"]["x-alie-project-id"] == cfg.default_project_id
    assert profile["provider"]["alie"]["models"]["custom-14b"]["limit"]["context"] == 32768
    assert profile["permission"]["external_directory"] == "deny"
    assert list(workspace.iterdir()) == []
    with pytest.raises(SystemExit):
        main()


def test_pinned_web_rejects_private_dns_before_connect(monkeypatch):
    from alie import knowledge_web, zcode_compat
    monkeypatch.setattr(zcode_compat, "_WEB_BREAKER", {"failures": 0, "open_until": 0.0})
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443))])
    calls = []
    monkeypatch.setattr(knowledge_web, "PinnedHTTPS", lambda *a, **kw: calls.append(a))
    assert fetch_web_rag_snippets("latest Python version", local_search=False, shared_cache=False, pinned_https=True) == []
    assert not calls


def test_dashboard_does_not_expose_auth_or_allow_remote_assets():
    cfg = EdgeConfig(gateway_api_key="private-test-key")
    with TestClient(create_edge_app(cfg, provider(cfg, lambda _: httpx.Response(200, json={})), governor())) as client:
        r = client.get("/dashboard")
        assert r.status_code == 200 and "private-test-key" not in r.text
        assert "connect-src 'self'" in r.headers["content-security-policy"]
        assert client.get("/status").status_code == 401


def test_project_lock_does_not_allow_header_scope_switch():
    cfg = EdgeConfig(default_project_id="project-a", lock_project_scope=True)
    with TestClient(create_edge_app(cfg, provider(cfg, lambda _: httpx.Response(200, json={})), governor())) as client:
        assert client.post("/v1/chat/completions", json=ask("hello"), headers={"x-alie-project-id": "project-b"}).status_code == 403
        assert client.post("/v1/chat/completions", json=ask("hello")).status_code == 200


def test_near_full_context_keeps_only_complete_fitting_citations():
    cfg = EdgeConfig(context_window=1024, default_output_tokens=128, context_safety_tokens=64, enable_web_rag=True)
    captured = []
    rag = AdaptiveWebRAG(fetcher=lambda q: [
        {"url": "https://example.com/a", "snippet": "Python version A " + "first evidence " * 30},
        {"url": "https://example.com/b", "snippet": "Python version B " + "second evidence " * 26},
    ])
    payload = ask("latest Python version")
    payload["messages"].insert(0, {"role": "system", "content": "x" * 2400})
    with TestClient(create_edge_app(cfg, provider(cfg, lambda r: captured.append(json.loads(r.content)) or httpx.Response(200, json={})), governor(), webrag=rag)) as client:
        response = client.post("/v1/chat/completions", json=payload)
        assert response.status_code == 200
        content = captured[-1]["messages"][-1]["content"]
        assert "https://example.com/a" in content
        assert "https://example.com/b" not in content
        assert content.endswith("latest Python version")


def test_pinned_public_dns_uses_resolved_addresses_and_never_redirects(monkeypatch):
    from alie import knowledge_web, zcode_compat
    monkeypatch.setattr(zcode_compat, "_WEB_BREAKER", {"failures": 0, "open_until": 0.0})
    addresses = [(socket.AF_INET, ("8.8.8.8", 443))]
    monkeypatch.setattr(knowledge_web, "public_addresses", lambda host: addresses)
    seen = []

    class Connection:
        def __init__(self, host, resolved, timeout):
            assert resolved is addresses and timeout > 0
            self.host = host
        def request(self, method, target, headers):
            seen.append((self.host, method, target, headers))
        def getresponse(self):
            return type("Response", (), {"status": 302, "headers": {"Location": "https://private.example/secret"}})()
        def close(self):
            pass

    monkeypatch.setattr(knowledge_web, "PinnedHTTPS", Connection)
    assert fetch_web_rag_snippets("latest Python version", local_search=False, shared_cache=False, pinned_https=True) == []
    assert {item[0] for item in seen} == {"news.google.com", "api.duckduckgo.com", "en.wikipedia.org"}
    assert all(item[3]["Accept-Encoding"] == "identity" for item in seen)


def test_opencode_v1_shell_keeps_windows_shell_specific_guidance():
    payload = fixture()
    shell = payload["tools"][-1]["function"]
    shell["description"] = "Be aware: OS: win32, Shell: powershell\n" + shell["description"]
    shell["parameters"]["required"] = ["command"]
    shell["parameters"]["properties"].pop("description")
    result, count = compact_tools(payload)
    assert count == 6
    desc = result["tools"][-1]["function"]["description"]
    assert "PowerShell 5.1" in desc and "no &&" in desc
    assert "never commit secrets" in desc
    assert result["tools"][-1]["function"]["parameters"] == shell["parameters"]


def test_lean_agent_is_explicit_and_preserves_permissions():
    from alie.edge.setup import build_profile
    cfg = EdgeConfig()
    standard = build_profile(cfg, "local")
    lean = build_profile(cfg, "local", lean_agent=True)
    assert "build" not in standard["agent"]
    assert "read a file before editing" in lean["agent"]["build"]["prompt"]
    assert lean["permission"] == standard["permission"]


def test_native_opencode_session_cache_isolated_in_locked_project():
    with pytest.raises(ValueError):
        EdgeConfig(trust_opencode_session_header=True)
    cfg = EdgeConfig(enable_web_rag=True, default_project_id="p", lock_project_scope=True, trust_opencode_session_header=True)
    calls = []
    rag = AdaptiveWebRAG(fetcher=lambda q: calls.append(q) or [{"url":"https://example.com", "snippet":"public fact"}])
    with TestClient(create_edge_app(cfg, provider(cfg, lambda _: httpx.Response(200, json={})), governor(), webrag=rag)) as client:
        for session in ("ses_a", "ses_a", "ses_b"):
            assert client.post("/v1/chat/completions", json=ask("latest Python version"), headers={"x-opencode-session-id":session}).status_code == 200
        assert len(calls) == 2
        assert client.post("/v1/chat/completions", json=ask("latest Python version"), headers={"x-opencode-session-id":"bad/session"}).status_code == 400
