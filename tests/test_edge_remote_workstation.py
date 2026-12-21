"""Private remote workstation contracts (no GPU, Windows or internet required)."""
import asyncio
import json
import sys
from pathlib import Path

import httpx
import pytest
import yaml
from fastapi.testclient import TestClient

from alie.edge.app import create_edge_app
from alie.edge.config import EdgeConfig, load_config
from alie.edge.remote import load_remote_pair, validate_laptop_profile
from alie.edge import setup
from test_edge_workstation import governor, provider, ask

KEY = "unit-test-remote-key-not-a-real-secret"
IP = "100.101.102.103"
HEADERS = {"Host": f"{IP}:8000", "Authorization": f"Bearer {KEY}", "x-alie-project-id": "project-a"}


@pytest.mark.parametrize("kwargs", [
    {"host": IP}, {"host": IP, "allow_non_loopback": True},
    {"host": IP, "allow_non_loopback": True, "gateway_api_key": " "},
    {"host": "0.0.0.0", "allow_non_loopback": True},
    {"host": "8.8.8.8", "allow_non_loopback": True, "gateway_api_key": KEY},
    {"host": IP, "allow_non_loopback": True, "gateway_api_key": KEY,
     "upstream_base_url": "http://192.168.1.4:11434/v1"},
])
def test_remote_config_fails_closed(kwargs):
    with pytest.raises(ValueError):
        EdgeConfig(**kwargs)
    assert not EdgeConfig().allow_non_loopback


@pytest.mark.parametrize("wildcard", [False, True])
def test_remote_setup_paired_profiles(tmp_path, monkeypatch, wildcard):
    workspace = tmp_path / "host project"
    workspace.mkdir()
    state = tmp_path / "state"
    argv = ["setup", "--workspace", str(workspace), "--state-dir", str(state),
            "--model", "custom-14b", "--context", "32768", "--output", "2048",
            "--bind-host", "0.0.0.0" if wildcard else IP, "--auth", "--online", "--parallel-search"]
    if wildcard:
        argv += ["--advertise-host", IP]
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.delenv("ALIE_EDGE_API_KEY", raising=False)
    with pytest.raises(SystemExit):
        setup.main()
    monkeypatch.setenv("ALIE_EDGE_API_KEY", KEY)
    checked = []
    monkeypatch.setattr(setup, "check_model_context", lambda cfg, model, **kw: checked.append((cfg.context_window, model, kw)) or model)
    assert setup.main() == 0
    assert checked == [(32768, "custom-14b", {"fix": False})]
    cfg_path = next(state.rglob("edge.yaml"))
    profile_path = cfg_path.with_name("opencode.laptop-remote.json")
    cfg_raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    assert "gateway_api_key" not in cfg_raw
    assert all(KEY not in p.read_text(encoding="utf-8") for p in state.rglob("*") if p.is_file())
    if wildcard:
        with pytest.raises(ValueError, match="Wildcard"):
            load_remote_pair(cfg_path, profile_path)
    cfg, endpoint, model = load_remote_pair(cfg_path, profile_path, allow_wildcard=wildcard)
    assert endpoint == f"http://{IP}:8000/v1" and model == "custom-14b"
    assert cfg.parallel_search and cfg.enable_web_rag and cfg.enable_memory
    assert cfg.strict_core_tools and cfg.compact_tool_descriptions and cfg.recover_reasoning_only_final
    assert cfg.web_reasoning_effort == "none" and cfg.web_research_mode == "auto"
    assert profile["permission"]["bash"] != "allow"
    assert not list(workspace.iterdir())
    assert profile["provider"]["alie"]["options"]["apiKey"] == "{env:ALIE_EDGE_API_KEY}"
    bad = json.loads(json.dumps(profile))
    bad["provider"]["alie"]["options"]["baseURL"] = "http://8.8.8.8:8000/v1"
    with pytest.raises(ValueError):
        validate_laptop_profile(cfg, bad, allow_wildcard=wildcard)
    bad = json.loads(json.dumps(profile))
    bad["provider"]["alie"]["models"]["custom-14b"]["limit"]["context"] = 8192
    with pytest.raises(ValueError, match="limits"):
        validate_laptop_profile(cfg, bad, allow_wildcard=wildcard)
    monkeypatch.delenv("ALIE_EDGE_API_KEY")
    with pytest.raises(ValueError):
        load_config(cfg_path)
    with pytest.raises(ValueError):
        load_remote_pair(cfg_path, profile_path, allow_wildcard=wildcard)
    monkeypatch.setenv("ALIE_EDGE_API_KEY", KEY)
    profile["provider"]["alie"]["options"]["apiKey"] = KEY
    profile_path.write_text(json.dumps(profile), encoding="utf-8")
    with pytest.raises(ValueError, match="env-only"):
        load_remote_pair(cfg_path, profile_path, allow_wildcard=wildcard)


def test_remote_auth_and_sse_with_explicit_host():
    cfg = EdgeConfig(host=IP, allow_non_loopback=True, gateway_api_key=KEY,
                     default_project_id="project-a", lock_project_scope=True, sse_keepalive_s=0.01)
    frames = [
        {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "id": "call_1", "type": "function",
            "function": {"name": "read", "arguments": '{"filePath":"x.py"}'}}]}, "finish_reason": None}]},
        {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]},
    ]

    class Delayed(httpx.AsyncByteStream):
        async def __aiter__(self):
            await asyncio.sleep(0.04)
            for frame in frames:
                yield b"data: " + json.dumps(frame).encode() + b"\n\n"
            yield b"data: [DONE]\n\n"

    calls = []

    def upstream(request):
        assert request.headers.get("authorization") is None
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": "salieri"}]})
        if request.url.path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        calls.append(request)
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Delayed())

    g = governor()
    with TestClient(create_edge_app(cfg, provider(cfg, upstream), g), base_url=f"http://{IP}:8000") as client:
        for path in ("/health", "/ready", "/status", "/dashboard", "/v1/models"):
            assert client.get(path, headers={"Host": HEADERS["Host"]}).status_code == 401
        assert client.get("/docs", headers=HEADERS).status_code == 404
        assert client.get("/ready", headers=HEADERS).status_code == 200
        assert client.get("/ready", headers={**HEADERS, "x-alie-project-id": "other"}).status_code == 403
        assert client.post("/v1/chat/completions", headers={**HEADERS, "Authorization": "Bearer wrong"},
                           json=ask("hi", stream=True)).status_code == 401
        assert not calls
        assert client.post("/v1/chat/completions", headers={**HEADERS, "Content-Length": str(cfg.max_body_bytes + 1)},
                           json=ask("hi", stream=True)).status_code == 413
        assert not calls
        response = client.post("/v1/chat/completions", headers=HEADERS, json=ask("hi", stream=True))
        assert response.status_code == 200
        assert ": keepalive" in response.text
        assert '"finish_reason": "tool_calls"' in response.text and "data: [DONE]" in response.text
        assert g.stats()["active"] == 0
        assert len(calls) == 1
        response = client.options("/v1/chat/completions",
                                  headers={"Origin": "https://untrusted.example", "Access-Control-Request-Method": "POST"})
        assert "access-control-allow-origin" not in response.headers


def test_sweep_calibrated_against_historical_counts():
    import runpy
    build = runpy.run_path(str(Path(__file__).resolve().parents[1] / "scripts/edge/sweep_context.py"))["_build_prompt"]
    for target in (512, 2048, 6144, 12288, 32768):
        prompt = build(target, 1024)
        actual_estimate = 63 + 28 * prompt.count("def record_metric(")
        assert abs(actual_estimate - target) < 30
    assert build(6144, 1024, tokens_per_line=30).count("def record_metric(") == (6144 - 65) // 30
