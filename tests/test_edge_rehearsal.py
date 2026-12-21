"""Same-machine acceptance over actual TCP; deterministic upstream, no GPU/net."""
from __future__ import annotations

import asyncio
from dataclasses import replace
import json
import os
import socket
from pathlib import Path
import sys
import threading
import time

import httpx
import pytest
import uvicorn
import yaml
from fastapi.testclient import TestClient

from alie.edge.app import create_edge_app
from alie.edge.config import EdgeConfig
from alie.edge.rehearsal import (RehearsalError, acceptance, client_env, prepare_run,
                                 spawn, stop_owned, validate_effective_config, verify_listeners)
from test_edge_workstation import governor, provider


def prepare(tmp_path, port=8001, model="fixture"):
    return prepare_run(tmp_path, model=model, backend="ollama", upstream_port=11434,
                       edge_port=port, context=16384, output=1024,
                       online=False, parallel_search=False, reasoning_profile="legacy")


def test_generated_rehearsal_isolated_and_no_secrets(tmp_path, monkeypatch):
    monkeypatch.setenv("ALIE_EDGE_API_KEY", "existing-key")
    monkeypatch.setenv("ALIE_EDGE_UPSTREAM_API_KEY", "runtime-key")
    monkeypatch.setenv("OPENCODE_CONFIG_CONTENT", '{"untrusted":1}')
    monkeypatch.setenv("OPENCODE_PERMISSION", '{"bash":"allow"}')
    monkeypatch.setenv("HTTP_PROXY", "http://example.invalid:8080")
    cfg, profile, run = prepare(tmp_path)
    cfg2, _, run2 = prepare(tmp_path)
    assert cfg.gateway_api_key != cfg2.gateway_api_key
    assert cfg.default_project_id != cfg2.default_project_id
    assert run != run2
    raw = yaml.safe_load((run / "edge.yaml").read_text(encoding="utf-8"))
    assert raw["host"] == "127.0.0.1" and raw["allow_non_loopback"] is False
    assert raw["protect_diagnostics"] is True and raw["runtime_model"] == "fixture"
    assert "gateway_api_key" not in raw and "upstream_api_key" not in raw
    assert not any(cfg.gateway_api_key in p.read_text(encoding="utf-8") for p in run.rglob("*") if p.is_file())
    assert profile["permission"]["edit"] == "ask" and profile["permission"]["bash"] == "ask"
    env = client_env(cfg, profile, run, "test-ui-password")
    assert env["ALIE_EDGE_API_KEY"] == cfg.gateway_api_key
    assert "ALIE_EDGE_UPSTREAM_API_KEY" not in env and "OPENCODE_PERMISSION" not in env
    assert "HTTP_PROXY" not in env and env["OPENCODE_PURE"] == "true"
    assert Path(env["XDG_CONFIG_HOME"]).is_relative_to(run)
    assert os.environ["ALIE_EDGE_API_KEY"] == "existing-key"
    validate_effective_config(profile, profile)
    unsafe = json.loads(json.dumps(profile))
    unsafe["permission"]["bash"] = "allow"
    with pytest.raises(RehearsalError, match="permissions"):
        validate_effective_config(unsafe, profile)
    with pytest.raises(ValueError, match="Protected workstation"):
        EdgeConfig(protect_diagnostics=True)


def test_model_pin_output_cap_and_fresh_context(tmp_path):
    cfg, _, _ = prepare(tmp_path, model="fixture")
    seen = []
    def handler(request):
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "fixture:latest"}, {"id": "other"}]})
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": "fixture:latest", "context_length": 16384},
                                                        {"name": "other", "context_length": 2048}]})
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "fixture:latest"}]})
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": "READY"}}]})
    headers = {"Authorization": f"Bearer {cfg.gateway_api_key}", "x-alie-project-id": cfg.default_project_id}
    with TestClient(create_edge_app(cfg, provider(cfg, handler), governor())) as client:
        assert client.get("/health").status_code == 401
        assert client.get("/v1/models", headers=headers).json()["data"] == [{"id": "fixture"}]
        assert client.get("/ready", headers=headers).status_code == 200  # unrelated model is not a context mismatch
        base = {"model": "fixture", "messages": [{"role": "user", "content": "hello"}]}
        for extra in ({"model": "other"}, {"max_tokens": 1025}, {"max_tokens": 1, "max_completion_tokens": 2},
                      {"max_tokens": True}, {"max_tokens": []}):
            assert client.post("/v1/chat/completions", headers=headers, json={**base, **extra}).status_code == 400
        assert not seen
        assert client.post("/v1/chat/completions", headers=headers, json=base).status_code == 200
        assert seen[-1]["max_tokens"] == 1024
        assert client.post("/v1/chat/completions", headers=headers, json={**base, "max_completion_tokens": 128}).status_code == 200
        assert seen[-1]["max_tokens"] == 128 and "max_completion_tokens" not in seen[-1]


class FixtureStream(httpx.AsyncByteStream):
    def __init__(self, frames, delay=False):
        self.frames = frames
        self.delay = delay

    async def __aiter__(self):
        for i, frame in enumerate(self.frames):
            if i and self.delay:
                await asyncio.sleep(.4)
            yield b"data: " + json.dumps(frame).encode() + b"\n\n"
        yield b"data: [DONE]\n\n"


@pytest.mark.parametrize("online", [False, True])
def test_acceptance_real_loopback_tcp(tmp_path, online):
    # Bind the socket first: no free-port selection race.
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    cfg, _, _ = prepare(tmp_path, port=port)
    def handle(request):
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "fixture"}]})
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": [{"name": "fixture", "context_length": 16384}]})
        if request.url.path == "/v1/models":
            return httpx.Response(200, json={"data": [{"id": "fixture"}]})
        payload = json.loads(request.content)
        cancel = "List numbers" in payload["messages"][-1]["content"]
        if payload.get("tools"):
            frames = [{"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "id": "call_test",
                        "type": "function", "function": {"name": "read", "arguments": '{"filePath":"calculator.py"}'}}]},
                        "finish_reason": None}]}, {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}]
        else:
            frames = [{"choices": [{"index": 0, "delta": {"content": "1" if cancel else "READY"}, "finish_reason": None}]},
                      {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                       "usage": {"prompt_tokens": 40, "completion_tokens": 1}}]
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=FixtureStream(frames, cancel))
    from alie.edge.webrag import AdaptiveWebRAG
    cfg = replace(cfg, offline_mode=not online, enable_web_rag=online)
    rag = AdaptiveWebRAG(fetcher=lambda _: [{"url": "https://example.org/python-release", "title": "Python release",
                                           "snippet": "Public Python release documentation."}])
    app = create_edge_app(cfg, provider(cfg, handle), governor(), webrag=rag)
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    records = {}
    try:
        with httpx.Client(timeout=5, trust_env=False) as client:
            deadline = time.monotonic() + 10
            while not server.started and thread.is_alive() and time.monotonic() < deadline:
                time.sleep(.02)
            assert server.started
            acceptance(client, cfg, lambda name, detail: records.update({name: detail}), online=online)
            assert records["security_and_context"]["status"] == "pass"
            assert records["streaming"]["ready_answer"]
            assert records["native_tool_call"]["tool_name"] == "read"
            assert "arguments" not in records["native_tool_call"]
            assert records["disconnect_recovery"]["follow_up_completed"]
            assert records["gateway_metrics"]["active_requests"] == 0
            assert records["research"]["status"] == ("pass" if online else "offline_blocked")
            if online:
                assert records["research"]["cache_hit"] and records["research"]["automatic"]["research_trace"]
    finally:
        server.should_exit = True
        thread.join(timeout=12)
        sock.close()
    assert not thread.is_alive()


def test_child_cleanup_and_collision_refusal(tmp_path, monkeypatch):
    from types import SimpleNamespace
    import alie.edge.rehearsal as r
    def listener(ip, port):
        return SimpleNamespace(status="LISTEN", laddr=SimpleNamespace(ip=ip, port=port))
    monkeypatch.setattr(r.psutil, "net_connections", lambda **_: [listener("127.0.0.1", 11434), listener("127.0.0.1", 8001)])
    with pytest.raises(RehearsalError, match="already listening"):
        verify_listeners(11434, 8001, 4097)
    monkeypatch.setattr(r.psutil, "net_connections", lambda **_: [listener("0.0.0.0", 11434)])
    with pytest.raises(RehearsalError, match="127.0.0.1 only"):
        verify_listeners(11434, 8001, 4097)
    child = spawn([sys.executable, "-c", "import time; time.sleep(60)"], cwd=tmp_path, env=os.environ.copy())
    try:
        assert child.poll() is None
    finally:
        stop_owned(child)
    assert child.poll() is not None


def test_client_read_witness_requires_completed_tool_and_final_answer(tmp_path):
    from alie.edge.rehearsal_checks import client_read_test
    cfg, _, run = prepare(tmp_path)
    workspace = run / "workspace"
    requests = []
    answer = {"info": {}, "parts": [{"type": "text", "text": "add"}]}
    def handler(req):
        requests.append((req.method, req.url.path))
        if req.url.path == "/session":
            return httpx.Response(200, json={"id": "session-test"})
        if req.url.path.endswith("/message") and req.method == "POST":
            return httpx.Response(200, json=answer)
        if req.url.path.endswith("/message"):
            return httpx.Response(200, json=[{"parts": [{"type": "tool", "tool": "read",
                "state": {"status": "completed", "input": {"filePath": str(workspace / "calculator.py")}}}]}])
        if req.url.path.endswith("/abort"):
            return httpx.Response(200, json=True)
        raise AssertionError("Unexpected request")
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        result = client_read_test(client, "http://127.0.0.1:4097", ("opencode", "test"), cfg, workspace)
        assert result["read_witness"] and result["final_answer_verified"]
        answer["parts"][0]["text"] = ""
        with pytest.raises(RehearsalError, match="final answer"):
            client_read_test(client, "http://127.0.0.1:4097", ("opencode", "test"), cfg, workspace)
        assert requests[-1] == ("POST", "/session/session-test/abort")
        assert not any("permission" in path for _, path in requests)


def test_session_scoped_native_metrics_and_git_baseline(tmp_path):
    from alie.edge.rehearsal import init_workspace
    from alie.edge.rehearsal_checks import verify_client_gateway_flow, native_residency
    import shutil
    import subprocess
    cfg, _, run = prepare(tmp_path)
    metrics = run / "metrics.jsonl"
    events = [
        {"session_id": "different", "project_id": cfg.default_project_id, "status_code": 200, "route": "DIRECT"},
        {"session_id": "ses_test", "project_id": cfg.default_project_id, "status_code": 200, "route": "DIRECT",
         "ttft_ms": 21.0, "native_usage": {"prompt_tokens": 100}},
    ]
    metrics.write_text("\n".join(map(json.dumps, events)) + "\n", encoding="utf-8")
    result = verify_client_gateway_flow(metrics, cfg, "ses_test")
    assert result["requests"] == 1 and result["samples"][0]["native_usage"]["prompt_tokens"] == 100
    with pytest.raises(RehearsalError, match="session-scoped"):
        verify_client_gateway_flow(metrics, cfg, "missing")
    with metrics.open("a", encoding="utf-8") as f:
        f.write(json.dumps({**events[1], "route": "WEB"}) + "\n")
    with pytest.raises(RehearsalError, match="unexpectedly triggered"):
        verify_client_gateway_flow(metrics, cfg, "ses_test")
    with httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(200, json={
            "models": [{"name": "fixture:latest", "size": 100, "size_vram": 80, "context_length": 16384}]}))) as client:
        assert native_residency(client, cfg)["reported_resident_vram_fraction"] == .8
    if shutil.which("git"):
        init_workspace(run)
        workspace = run / "workspace"
        assert subprocess.check_output(["git", "status", "--porcelain"], cwd=workspace).strip() == b""
        assert subprocess.check_output(["git", "remote"], cwd=workspace).strip() == b""
