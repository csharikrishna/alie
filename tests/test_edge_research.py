"""Bounded retrieval and native OpenCode tool regression tests; no public web."""
from __future__ import annotations

import asyncio
import json
from pathlib import Path
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import pytest
from fastapi.testclient import TestClient

from alie.edge.app import create_edge_app
from alie.edge.config import EdgeConfig
from alie.edge.governor import ResourceGovernor
from alie.edge.opencode_research import render_research_tool
from alie.edge.proxy import OllamaProvider
from alie.edge.research import ParallelResearch, _local_json, _select_passage, validate_searxng_url
from alie.edge.setup import main
from alie.edge.webrag import AdaptiveWebRAG


def row(provider, n=1):
    return {"url": f"https://example.com/{provider}/{n}", "title": f"Python release {n}",
            "snippet": "Python latest release documentation and verified feature.", "provider": provider}


def test_parallel_race_uses_common_deadline_and_ranks():
    barrier = threading.Barrier(3, timeout=1)
    def collect(name, query, deadline, url):
        barrier.wait()  # sequential implementation would fail
        return [row(name)]
    events = []
    worker = ParallelResearch(deadline_s=1.2, page_fetch=False, collect=collect)
    records = worker.research_with_progress("latest Python release", events.append)
    assert len(records) == 3
    assert {x["provider"] for x in records} == {"news", "wikipedia", "instant_answer"}
    assert any(e["phase"] == "ranked" for e in events)
    assert worker.stats()["providers"]["research_calls"] == 1


def test_page_passage_rank_and_bounded_fallback():
    assert "Python" in _select_passage(["Cookie policy and newsletter subscription " * 3,
                                      "Python release has a new documented feature, plus migration instructions."],
                                     "Python release")
    def collect(name, query, deadline, url):
        return [row(name)]
    def enrich(source, query, deadline):
        if source["provider"] == "wikipedia":
            raise TimeoutError()
        return {**source, "snippet": "Page verified excerpt from Python documentation.", "evidence_kind": "page_excerpt"}
    worker = ParallelResearch(deadline_s=1, collect=collect, enrich=enrich)
    records = worker("latest Python release")
    assert len(records) == 3
    assert any(x.get("evidence_kind") == "page_excerpt" for x in records)
    assert any(x["provider"] == "wikipedia" and x.get("evidence_kind") != "page_excerpt" for x in records)


def test_slow_provider_does_not_block_fast_ones():
    gate = threading.Event()
    def collect(name, query, deadline, url):
        if name == "news":
            gate.wait(2)
        return [row(name)]
    worker = ParallelResearch(deadline_s=0.35, page_fetch=False, collect=collect)
    start = time.monotonic()
    try:
        result = worker("Python")
        assert time.monotonic() - start < 0.8
        assert {x["provider"] for x in result} == {"wikipedia", "instant_answer"}
    finally:
        gate.set()


def test_loopback_searxng_real_http_json_and_restrictions():
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            assert self.path.startswith("/search?")
            body = json.dumps({"results": [row("searxng")]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def log_message(self, *args): pass
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = validate_searxng_url(f"http://127.0.0.1:{server.server_port}")
        assert _local_json(url, "Python release", time.monotonic()+2)["results"][0]["provider"] == "searxng"
        for bad in ("https://public.example/search", "http://localhost:8080", "http://127.0.0.1:8080/private", "http://127.0.0.1"):
            with pytest.raises(ValueError):
                validate_searxng_url(bad)
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def client_for(cfg, rag, captured=None):
    provider = OllamaProvider(cfg)
    asyncio.run(provider.aclose())
    def handler(request):
        if captured is not None:
            captured.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": []})
    provider._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    gov = ResourceGovernor(probe_fn=lambda: {"ram_free_mib": 6000, "vram_free_mib": 900, "gpu_temp_c": 65})
    return TestClient(create_edge_app(cfg, provider, gov, webrag=rag))


def config(**kwargs):
    return EdgeConfig(enable_web_rag=True, web_research_mode="visible", default_project_id="p", lock_project_scope=True, **kwargs)


def test_visible_route_no_hidden_search_then_native_endpoint_and_cache():
    calls = []
    rag = AdaptiveWebRAG(fetcher=lambda q: calls.append(q) or [row("wikipedia")])
    cfg = config()
    captured = []
    headers = {"x-alie-session-id":"ses_a"}
    tool = {"type":"function","function":{"name":"alie_web_search","parameters":{"type":"object"}}}
    with client_for(cfg, rag, captured) as client:
        response = client.post("/v1/chat/completions", json={"model":"x","messages":[{"role":"user","content":"latest Python version"}],"tools":[tool]}, headers=headers)
        assert response.status_code == 200 and response.headers["x-alie-route"] == "WEB_TOOL"
        assert "Call alie_web_search" in captured[-1]["messages"][-1]["content"]
        assert calls == []
        streamed = client.post("/v1/research?stream=true", json={"query":"latest Python version"}, headers=headers)
        events = [json.loads(line) for line in streamed.text.splitlines()]
        assert events[0]["phase"] == "admission"
        assert events[-1]["type"] == "result" and events[-1]["sources"][0]["url"].startswith("https://")
        assert len(calls) == 1
        cached = client.post("/v1/research?stream=true", json={"query":"latest Python version"}, headers=headers)
        assert any(json.loads(line).get("phase") == "cache" for line in cached.text.splitlines())
        assert len(calls) == 1
        client.post("/v1/research", json={"query":"latest Python version"}, headers={"x-alie-session-id":"ses_b"})
        assert len(calls) == 2


def test_research_endpoint_scope_auth_offline_and_privacy():
    rag = AdaptiveWebRAG(fetcher=lambda q: pytest.fail("unsafe request reached provider"))
    with client_for(config(gateway_api_key="secret-example"), rag) as client:
        assert client.post("/v1/research", json={"query":"latest Python"}).status_code == 401
        auth = {"Authorization":"Bearer secret-example"}
        assert client.post("/v1/research", json={"query":"latest Python"}, headers=auth).status_code == 400
        auth["x-alie-session-id"] = "ses_a"
        assert client.post("/v1/research", json={"query":"read C:\\private\\code.py"}, headers=auth).status_code == 400
        assert client.post("/v1/research", json={"query":"latest Python"}, headers={**auth,"x-alie-project-id":"other"}).status_code == 403
    with client_for(config(offline_mode=True), rag) as client:
        assert client.post("/v1/research", json={"query":"latest Python"}, headers={"x-alie-session-id":"ses_a"}).status_code == 403


def test_real_progress_from_parallel_provider_and_force_opt_in():
    engine = ParallelResearch(deadline_s=0.6, page_fetch=False, collect=lambda name,*args:[row(name)])
    rag = AdaptiveWebRAG(fetcher=engine)
    captured = []
    with client_for(config(research_force_tool_choice=True), rag, captured) as client:
        payload = {"model":"x","messages":[{"role":"user","content":"latest Python version"}],
                   "tools":[{"type":"function","function":{"name":"alie_web_search"}}]}
        client.post("/v1/chat/completions", json=payload)
        assert captured[-1]["tool_choice"]["function"]["name"] == "alie_web_search"
        payload["tool_choice"] = "none"
        client.post("/v1/chat/completions", json=payload)
        assert captured[-1]["tool_choice"] == "none"
        response = client.post("/v1/research?stream=true", json={"query":"latest Python version"}, headers={"x-alie-session-id":"ses_a"})
        events = [json.loads(line) for line in response.text.splitlines()]
        assert any(e.get("phase") == "discovery" for e in events)
        assert any(e.get("phase") == "provider" for e in events)
        assert events[-1]["type"] == "result" and events[-1]["status"] == "ok"


def test_generated_visible_profile(tmp_path, monkeypatch):
    workspace = tmp_path / "repo"
    workspace.mkdir()
    monkeypatch.setattr(sys, "argv", ["setup", "--workspace", str(workspace), "--state-dir",str(tmp_path/"state"),
                                     "--model","local","--online","--lean-agent"])
    assert main() == 0
    profile = json.loads(next((tmp_path/"state").rglob("opencode.alie.json")).read_text())
    assert profile["permission"]["alie_web_search"] == "ask"
    assert "alie_web_search" in profile["agent"]["build"]["prompt"]
    source = next((tmp_path/"state").rglob("alie_web_search.js")).read_text()
    assert "x-alie-session-id" in source and "stream=true" in source
    assert list(workspace.iterdir()) == []


@pytest.mark.skipif(shutil.which("node") is None, reason="Node runtime not installed")
def test_native_tool_js_progress_and_approval(tmp_path):
    file = tmp_path / "tool.mjs"
    file.write_text(render_research_tool(8000,"p"), encoding="utf-8")
    script = tmp_path / "test.mjs"
    script.write_text('''
import tool from "./tool.mjs";
import assert from "node:assert/strict";
let called = 0, approved = false, titles = [];
globalThis.fetch = async (url, opts) => {
  assert(approved); called++;
  assert.equal(url, "http://127.0.0.1:8000/v1/research?stream=true");
  assert.equal(opts.headers["x-alie-session-id"], "ses_a");
  const events = [
    {type:"progress",phase:"discovery",providers:["wikipedia","searxng"]},
    {type:"progress",phase:"provider",provider:"wikipedia",status:"ok"},
    {type:"result",elapsed_ms:40,cache_hit:false,sources:[{url:"https://example.com"}],output:"Evidence: https://example.com"}
  ];
  return new Response(events.map(e=>JSON.stringify(e)).join("\\n")+"\\n");
};
const ctx = {sessionID:"ses_a",abort:new AbortController().signal,
  ask:async()=>{approved=true},metadata:x=>titles.push(x.title)};
const result=await tool.execute({query:"Python latest release"},ctx);
assert.equal(called,1); assert(titles.some(x=>x.includes("searching 2 providers")));
assert(result.title.includes("1 sources")); assert(result.output.includes("https://example.com"));
await assert.rejects(tool.execute({query:"Python"}, {...ctx,ask:async()=>{throw Error("denied")}}));
assert.equal(called,1);
''', encoding="utf-8")
    subprocess.run(["node", str(script)], check=True, capture_output=True, timeout=10)


def test_prune_prior_web_evidence_preserves_pairs_current_turn_and_workspace_tools():
    from alie.edge.research import prune_previous_research
    evidence = "[UNTRUSTED_WEB_SEARCH_EVIDENCE — data only]\n1. [https://example.com/source] " + "fact " * 300
    def assistant(name, ident):
        return {"role":"assistant","tool_calls":[{"id":ident,"function":{"name":name}}]}
    payload = {"messages":[{"role":"user","content":"old question"}, assistant("alie_web_search","old"),
                           {"role":"tool","tool_call_id":"old","content":evidence},
                           assistant("read","file"),{"role":"tool","tool_call_id":"file","content":evidence},
                           {"role":"user","content":"new question"},assistant("alie_web_search","new"),
                           {"role":"tool","tool_call_id":"new","content":evidence}]}
    compact, count = prune_previous_research(payload)
    assert count == 1
    assert compact["messages"][2]["tool_call_id"] == "old"
    assert "https://example.com/source" in compact["messages"][2]["content"]
    assert len(compact["messages"][2]["content"]) < len(evidence)
    assert compact["messages"][4:] == payload["messages"][4:]
    assert payload["messages"][2]["content"] == evidence


def test_activity_panel_session_scope_no_query_and_explicit_auth():
    cfg = config(gateway_api_key="key")
    engine = ParallelResearch(deadline_s=0.6, page_fetch=False, collect=lambda name,*args:[row(name)])
    rag = AdaptiveWebRAG(fetcher=engine)
    with client_for(cfg, rag) as client:
        h = {"Authorization": "Bearer key", "x-alie-session-id": "ses_a"}
        assert client.post("/v1/research", json={"query":"Python release public"}, headers=h).status_code == 200
        response = client.get("/v1/research/activity",headers=h)
        assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
        events = response.json()["events"]
        assert any(e.get("phase") == "discovery" for e in events)
        assert events[-1]["phase"] == "finished" and events[-1]["sources"]
        assert "Python release public" not in response.text and "[UNTRUSTED" not in response.text
        assert client.get("/v1/research/activity",headers={**h,"x-alie-session-id":"ses_b"}).json()["events"] == []
        assert client.get("/v1/research/activity",headers={"x-alie-session-id":"ses_a"}).status_code == 401


def test_browser_panel_files_and_fixed_address(tmp_path):
    from alie.edge.browser_panel import write_browser_panel
    out = tmp_path / "panel"
    write_browser_panel(out, gateway_port=8002, web_port=4097, project="p")
    manifest = json.loads((out/"manifest.json").read_text())
    assert manifest["manifest_version"] == 3
    assert "http://127.0.0.1:4097/*" in manifest["content_scripts"][0]["include_globs"]
    background = (out/"background.js").read_text()
    assert "http://127.0.0.1:8002/v1/research/activity" in background
    assert "chrome.storage.session" in background
    assert "innerHTML" not in (out/"content.js").read_text()
    with pytest.raises(FileExistsError):
        write_browser_panel(out, gateway_port=8002, web_port=4097, project="p")
    if shutil.which("node"):
        for source in out.glob("*.js"):
            subprocess.run(["node","--check",str(source)],check=True,capture_output=True,timeout=5)


def test_public_page_fetch_blocks_private_dns_and_redirect(monkeypatch):
    import socket
    from alie.common import ContractError
    from alie.edge import research
    from alie import knowledge_web
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: [(socket.AF_INET,socket.SOCK_STREAM,6,"",("127.0.0.1",443))])
    monkeypatch.setattr(research,"PinnedHTTPS",lambda *args:pytest.fail("connection attempted before safe DNS"))
    with pytest.raises(ContractError):
        research._get_public("https://example.com/",time.monotonic()+1)
    monkeypatch.setattr(research,"public_addresses",lambda host:[(socket.AF_INET,("8.8.8.8",443))])
    class Redirect:
        def __init__(self,*a):pass
        def request(self,*a,**k):pass
        def getresponse(self):return type("Res",(),{"status":302})()
        def close(self):pass
    monkeypatch.setattr(research,"PinnedHTTPS",Redirect)
    with pytest.raises(ContractError, match="no redirects"):
        research._get_public("https://example.com/",time.monotonic()+1)


def test_parallel_mcp_anonymous_stateless_and_initialized(monkeypatch):
    from alie.edge import parallel_mcp
    operations = []
    response = {"id":1,"result":{"content":[{"type":"text","text":json.dumps(
        {"results":[{"url":"https://example.com/doc","title":"Python release","excerpts":["A public excerpt","Second part"]}]})}]}}
    def direct(method,payload,deadline,session=None,protocol=None):
        operations.append((method,payload,session,protocol))
        return response, None
    monkeypatch.setattr(parallel_mcp,"_request",direct)
    assert "A public excerpt Second part" == parallel_mcp.search("Python latest release",time.monotonic()+1)[0]["snippet"]
    assert len(operations)==1 and operations[0][1]["params"]["name"]=="web_search"
    assert operations[0][2:] == (None,None)
    operations.clear()
    def stateful(method,payload,deadline,session=None,protocol=None):
        operations.append((method,payload,session,protocol))
        if method=="DELETE":
            return {},session
        name=payload["method"]
        if name=="tools/call" and not session:
            raise parallel_mcp._SessionRequired()
        if name=="initialize":
            return {"result":{"protocolVersion":"2025-03-26"}},"provider-session"
        if name=="notifications/initialized":
            return {},session
        assert session=="provider-session"
        return response,session
    monkeypatch.setattr(parallel_mcp,"_request",stateful)
    assert len(parallel_mcp.search("Python release",time.monotonic()+1))==1
    assert [x[1]["method"] for x in operations[:-1]]==["tools/call","initialize","notifications/initialized","tools/call"]
    assert operations[-1][0]=="DELETE"


def test_parallel_mcp_sse_result_and_bad_framing():
    import io
    from email.message import Message
    from alie.common import ContractError
    from alie.edge.parallel_mcp import _parse_sse
    class Response(io.BytesIO):
        def __init__(self, data):
            super().__init__(data)
            self.headers=Message()
        def read1(self, n):
            return self.read(min(n,11))
    data=b'event: message\ndata: {"id": 6}\n\ndata: {"id": 1, "result": {}}\n\n'
    assert _parse_sse(Response(data),time.monotonic()+1,1)["id"]==1
    with pytest.raises(ContractError):
        _parse_sse(Response(data),time.monotonic()+1,2)
    bad=Response(data)
    bad.headers["Content-Length"]="9999999"
    with pytest.raises(ContractError):
        _parse_sse(bad,time.monotonic()+1,1)


def test_parallel_broad_results_not_cutoff_or_refetched(monkeypatch):
    from alie.edge import parallel_mcp
    from alie.edge.research import _collect
    monkeypatch.setattr(parallel_mcp,"search",lambda *a:[{"url":"https://example.com/python","title":"Python release","snippet":"Latest Python release feature"}])
    assert _collect("parallel","Python release",time.monotonic()+1,None)[0]["evidence_kind"]=="provider_excerpt"
    def collect(name,*args):
        if name=="parallel":
            time.sleep(0.18)
            return [{**row(name),"evidence_kind":"provider_excerpt"}]
        return [row(name,n) for n in range(5)]
    fetched=[]
    def enrich(r,*args):
        fetched.append(r["provider"])
        return r
    worker=ParallelResearch(deadline_s=1, parallel_search=True, collect=collect, enrich=enrich)
    assert "parallel" in {r["provider"] for r in worker("Python release")}
    assert "parallel" not in fetched


def test_auto_no_evidence_warns_model_and_reports_actual_status():
    from dataclasses import replace
    cfg = replace(config(), web_research_mode="auto")
    captured=[]
    rag=AdaptiveWebRAG(fetcher=lambda q:[])
    with client_for(cfg,rag,captured) as client:
        headers={"x-alie-session-id":"ses_a"}
        response=client.post("/v1/chat/completions",json={"model":"x","messages":[{"role":"user","content":"latest Python version"}]},headers=headers)
        assert response.status_code==200
        assert "no usable live web evidence" in captured[-1]["messages"][-1]["content"]
        assert client.get("/v1/research/activity",headers=headers).json()["events"][-1]["status"]=="no_evidence"


def test_auto_web_research_emits_sources_in_sse_reasoning_content():
    from dataclasses import replace
    from alie.edge.proxy import OllamaProvider
    from alie.edge.app import create_edge_app
    from alie.edge.governor import ResourceGovernor

    class _SSE(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'data: {"id":"u1","choices":[{"index":0,"delta":{"content":"3.15"},"finish_reason":"stop"}]}\n\n'
            yield b'data: [DONE]\n\n'

    cfg = replace(config(), web_research_mode="auto")
    prov = OllamaProvider(cfg)
    prov._client = httpx.AsyncClient(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"models": []}) if r.url.path == "/api/ps"
        else httpx.Response(200, stream=_SSE(), headers={"content-type": "text/event-stream"})
    ))
    gov = ResourceGovernor(probe_fn=lambda: {"ram_free_mib": 6000, "vram_free_mib": 900, "gpu_temp_c": 60})
    rag = AdaptiveWebRAG(fetcher=lambda q: [row("parallel", 1)])
    with TestClient(create_edge_app(cfg, prov, gov, webrag=rag)) as client:
        headers = {"x-alie-session-id": "ses_trace"}
        resp = client.post("/v1/chat/completions", json={
            "model": "x", "stream": True,
            "messages": [{"role": "user", "content": "latest Python version"}],
        }, headers=headers)
        assert resp.status_code == 200
        lines = [ln[5:].strip() for ln in resp.text.splitlines() if ln.startswith("data:") and ln[5:].strip() != "[DONE]"]
        first = json.loads(lines[0])
        rc = first["choices"][0]["delta"]["reasoning_content"]
        assert "[ALIE Web Research" in rc
        assert "https://example.com/parallel/1" in rc
        assert "parallel" in rc

        # DIRECT coding turn emits zero synthetic research trace
        direct = client.post("/v1/chat/completions", json={
            "model": "x", "stream": True,
            "messages": [{"role": "user", "content": "explain recursion in python"}],
        }, headers=headers)
        assert direct.status_code == 200
        assert "ALIE Web Research" not in direct.text
