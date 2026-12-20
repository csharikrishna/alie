"""Runtime-efficiency witnesses: software fixtures only, no model or internet."""
import json
from pathlib import Path
import time
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from fastapi.testclient import TestClient

from alie.edge.app import create_edge_app
from alie.edge.benchmark import fixture
from alie.edge.config import EdgeConfig
from alie.edge.context import estimate_prompt_tokens
from alie.edge.ollama_context import check_model_context, modelfile_context
from alie.edge.research import ParallelResearch, PublicSourceUnavailable, _enrich
from alie.edge.setup import build_profile
from alie.edge.workstation import compact_tools, restrict_core_tools
from alie.edge.webrag import AdaptiveWebRAG
from alie.test_runner import _module_env
from test_edge_workstation import governor, provider, ask


def test_core_allowlist_reduces_offered_tools_without_mutating_messages_or_schemas():
    payload = fixture()
    for name in ("task", "skill", "question", "custom_mcp", "webfetch"):
        payload["tools"].append({"type":"function","function":{"name":name,"description":"unused description " * 80,"parameters":{"type":"object"}}})
    original = json.loads(json.dumps(payload))
    filtered, count = restrict_core_tools(payload)
    compacted, changed = compact_tools(filtered)
    assert count == 5 and changed == 6
    assert compacted["messages"] == original["messages"] and payload == original
    assert len(compacted["tools"]) == 6
    assert estimate_prompt_tokens(compacted) < estimate_prompt_tokens(payload)
    for a,b in zip(compacted["tools"],original["tools"]):
        assert a["function"]["parameters"] == b["function"]["parameters"]
    with pytest.raises(ValueError):
        restrict_core_tools({**payload,"tool_choice":{"type":"function","function":{"name":"task"}}})
    assert len(restrict_core_tools({**payload,"tools":[{"type":"function","function":{"name":"alie_web_search"}}]},visible_search=True)[0]["tools"]) == 1


def test_gateway_reports_original_and_forwarded_tools_and_preserves_approvals():
    cfg = EdgeConfig(strict_core_tools=True, compact_tool_descriptions=True)
    captured=[]
    p=provider(cfg,lambda r: captured.append(json.loads(r.content)) or httpx.Response(200,json={}))
    payload = fixture()
    payload["model"]="local"
    payload["tools"].append({"type":"function","function":{"name":"unwanted","description":"unused"*100}})
    with TestClient(create_edge_app(cfg,p,governor())) as c:
        assert c.post("/v1/chat/completions",json=payload).status_code==200
        context=c.get("/metrics").json()["last_context"]
        assert context["tool_count"]==6 and context["removed_tools"]==1
        assert any(x["name"]=="unwanted" for x in context["original_tool_costs"])
        assert len(context["tool_costs"])==6
    prof=build_profile(cfg,"local",lean_agent=True)
    for name in ("edit","write","bash"):
        assert prof["permission"][name]=="ask"
    assert prof["permission"]["*"]=="deny" and prof["permission"]["external_directory"]=="deny"
    assert prof["mcp"]["search"]["enabled"] is False and prof["mcp"]["search"]["type"]=="local"


def test_context_readonly_missing_and_safe_new_alias():
    calls=[]
    created=False
    def handler(req):
        nonlocal created
        data=json.loads(req.content) if req.content else {}
        calls.append((req.url.path,data))
        if req.url.path=="/api/tags":
            return httpx.Response(200,json={"models":[{"name":"local:q4"}]})
        if req.url.path=="/api/show":
            return httpx.Response(200,json={"parameters":"num_ctx 16384" if created and data["model"]!="local:q4" else "num_ctx 8192"})
        assert req.url.path=="/api/create" and data["from"]=="local:q4"
        assert data["model"]=="local:q4-alie-ctx16384" and data["parameters"]=={"num_ctx":16384}
        created=True
        return httpx.Response(200,json={"status":"success"})
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(ValueError,match="requires 16384"):
            check_model_context(EdgeConfig(),"local:q4",client=client)
        assert all(path!="/api/create" for path,_ in calls)
        assert check_model_context(EdgeConfig(),"local:q4",fix=True,client=client)=="local:q4-alie-ctx16384"
    assert modelfile_context({"parameters":"num_ctx 8192\nnum_ctx 16384"}) is None
    assert modelfile_context({"parameters":{"num_ctx":True}}) is None


def test_web_reasoning_only_factual_and_client_choice_retained():
    cfg=EdgeConfig(enable_web_rag=True,web_reasoning_effort="none",default_reasoning_effort="high",emit_research_in_reasoning=False)
    captures=[]
    def handler(r):
        if r.url.path=="/api/ps": return httpx.Response(404)
        captures.append(json.loads(r.content))
        return httpx.Response(200,json={})
    rag=AdaptiveWebRAG(fetcher=lambda q:[{"url":"https://example.com","snippet":"Python release documentation and current facts"}])
    with TestClient(create_edge_app(cfg,provider(cfg,handler),governor(),webrag=rag)) as c:
        for query,extra,wanted in [("latest Python version",{},"none"),("latest Python version",{"reasoning_effort":"medium"},"medium"),("fix the code using official docs",{},"high"),("write a local calculator",{},"high")]:
            assert c.post("/v1/chat/completions",json=ask(query,**extra)).status_code==200
            assert captures[-1]["reasoning_effort"]==wanted


def test_wikipedia_plaintext_preserves_citation_and_news_breaker_diagnostics(monkeypatch):
    from alie.edge import research
    def fetch(url,deadline):
        assert url.startswith("https://en.wikipedia.org/w/api.php?")
        params=parse_qs(urlsplit(url).query)
        assert params["prop"]==["extracts"] and params["explaintext"]==["1"] and params["titles"]==["Python"]
        return "application/json",json.dumps({"query":{"pages":[{"extract":"Python release supports new features."}]}}).encode()
    monkeypatch.setattr(research,"_get_public",fetch)
    row={"provider":"wikipedia","url":"https://en.wikipedia.org/wiki/Python","snippet":"old"}
    enriched=_enrich(row,"Python release",time.monotonic()+1)
    assert enriched["url"]==row["url"] and enriched["evidence_kind"]=="page_excerpt"
    events=[]
    def collect(name,*args):
        if name=="news": raise PublicSourceUnavailable(302)
        return []
    engine=ParallelResearch(deadline_s=0.5,page_fetch=False,collect=collect)
    for _ in range(4): engine.research_with_progress("Python release",events.append)
    assert any(x.get("status")=="redirect_blocked" for x in events)
    assert any(x.get("status")=="breaker" for x in events)
    assert engine.stats()["providers"]["news:redirect_blocked"]==3


def test_windows_module_state_is_unique_and_cleaned():
    original={"LOCALAPPDATA":"existing","OTHER":"unchanged"}
    with _module_env(original,windows=True) as a, _module_env(original,windows=True) as b:
        assert a["LOCALAPPDATA"]!=b["LOCALAPPDATA"]
        assert Path(a["LOCALAPPDATA"]).is_dir() and Path(b["LOCALAPPDATA"]).is_dir()
        assert a["OTHER"]==b["OTHER"]=="unchanged"
    assert not Path(a["LOCALAPPDATA"]).exists() and not Path(b["LOCALAPPDATA"]).exists()
    assert original["LOCALAPPDATA"]=="existing"


def test_research_trace_toggle_keeps_real_sse_content():
    class SSE(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'data: {"choices":[{"index":0,"delta":{"content":"OK"},"finish_reason":"stop"}]}\n\n'
            yield b'data: [DONE]\n\n'
    cfg=EdgeConfig(enable_web_rag=True,emit_research_in_reasoning=False)
    def handler(r):
        if r.url.path=="/api/ps": return httpx.Response(404)
        return httpx.Response(200,stream=SSE(),headers={"content-type":"text/event-stream"})
    rag=AdaptiveWebRAG(fetcher=lambda q:[{"url":"https://example.com","snippet":"Python release facts"}])
    with TestClient(create_edge_app(cfg,provider(cfg,handler),governor(),webrag=rag)) as c:
        res=c.post("/v1/chat/completions",json=ask("latest Python version",stream=True))
        assert res.status_code==200 and "ALIE Web Research" not in res.text
        assert '"content":"OK"' in res.text and "[DONE]" in res.text


def test_auto_heal_never_reloads_during_soft_pressure():
    from alie.edge.governor import ResourceGovernor
    cfg=EdgeConfig(auto_heal_context=True)
    def handler(r):
        if r.url.path=="/api/ps":
            return httpx.Response(200,json={"models":[{"name":"salieri","context_length":8192}]})
        pytest.fail("Request or reload must not reach upstream under context mismatch and soft pressure")
    gov = ResourceGovernor(probe_fn=lambda:{"ram_free_mib":2800,"vram_free_mib":900,"gpu_temp_c":65})
    with TestClient(create_edge_app(cfg,provider(cfg,handler),gov)) as c:
        res=c.post("/v1/chat/completions",json=ask("hello",stream=True))
        assert res.status_code==503 and res.json()["error"]["type"]=="upstream_context_mismatch"
        assert c.get("/metrics").json()["requests_rejected"]==1
        assert gov.stats()["active"]==0 and gov.stats()["pressure_reason"]=="ram"


def test_setup_profile_includes_reasoning_effort_variants():
    from alie.edge.setup import build_profile
    profile = build_profile(EdgeConfig(strict_core_tools=True), "salieri")
    variants = profile["provider"]["alie"]["models"]["salieri"]["variants"]
    assert list(variants) == ["none", "low", "medium", "high"]
    assert variants["none"] == {"reasoningEffort": "none"}
    assert variants["high"] == {"reasoningEffort": "high"}


def test_reasoning_only_final_recovery_stream_and_nonstream():
    class ReasoningOnlySSE(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield b'data: {"choices":[{"index":0,"delta":{"reasoning_content":"Functions are add, clamp."},"finish_reason":null}]}\n\n'
            yield b'data: {"choices":[{"index":0,"delta":{},"finish_reason":"stop"}]}\n\n'
            yield b'data: [DONE]\n\n'
    calls = []
    def handler(r):
        if r.url.path == "/api/ps":
            return httpx.Response(404)
        body = json.loads(r.content)
        calls.append(body)
        if body.get("stream"):
            return httpx.Response(200, stream=ReasoningOnlySSE(), headers={"content-type": "text/event-stream"})
        if body.get("reasoning_effort") == "none":
            assert "tools" not in body
            return httpx.Response(200, json={"choices": [{"index": 0, "message": {"role": "assistant", "content": "add, clamp"}, "finish_reason": "stop"}]})
        return httpx.Response(200, json={"choices": [{"index": 0, "message": {"role": "assistant", "reasoning_content": "Functions are add, clamp.", "content": ""}, "finish_reason": "stop"}]})
    cfg = EdgeConfig(recover_reasoning_only_final=True)
    with TestClient(create_edge_app(cfg, provider(cfg, handler), governor())) as c:
        sres = c.post("/v1/chat/completions", json=ask("list functions", stream=True))
        assert sres.status_code == 200
        assert sres.text.index('"content":"add, clamp"') < sres.text.index('"finish_reason":"stop"') < sres.text.index("[DONE]")
        assert c.get("/metrics").json()["reasoning_only_recovered"] == 1
        nres = c.post("/v1/chat/completions", json=ask("list functions", stream=False))
        assert nres.status_code == 200
        assert nres.json()["choices"][0]["message"]["content"] == "add, clamp"
        assert nres.headers.get("x-alie-reasoning-only-recovered") == "true"
        assert c.get("/metrics").json()["reasoning_only_recovered"] == 2
