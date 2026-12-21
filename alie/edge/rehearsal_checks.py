"""Read-only API and OpenCode acceptance witnesses for the isolated rehearsal."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import time
from typing import Any

import httpx

from .benchmark import measure
from .config import EdgeConfig
from .workstation import CompletionObserver


class RehearsalError(RuntimeError):
    """An actionable acceptance failure without upstream content or secrets."""


def require(condition: bool, reason: str) -> None:
    if not condition:
        raise RehearsalError(reason)


def common_payload(cfg: EdgeConfig, query: str, cap: int = 256) -> dict:
    return {"model": cfg.runtime_model, "messages": [{"role": "user", "content": query}],
            "max_tokens": min(cap, cfg.default_output_tokens), "temperature": 0,
            "stream": True, "stream_options": {"include_usage": True},
            "reasoning_effort": cfg.normalize_reasoning("none")}


def stream_check(client: httpx.Client, base: str, headers: dict, payload: dict, *, cancel: bool = False) -> dict:
    """Read actual SSE framing; accumulate only bounded synthetic-test output."""
    observer = CompletionObserver()
    start = time.monotonic()
    first = None
    done = False
    finish = None
    trace = False
    content: list[str] = []
    content_chars = 0
    tool_name = ""
    arguments = ""
    with client.stream("POST", base + "/v1/chat/completions", json=payload, headers=headers) as response:
        require(response.status_code == 200, f"Streaming inference rejected (HTTP {response.status_code}).")
        route = response.headers.get("x-alie-route")
        for line in response.iter_lines():
            require(time.monotonic() - start < 300, "Streaming acceptance exceeded wall-clock budget.")
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                done = True
                break
            obj = json.loads(data)
            if str(obj.get("id", "")).startswith("alie-research-"):
                trace = True
                continue
            observer.observe(obj)
            if observer.first_token_seen and first is None:
                first = round((time.monotonic() - start) * 1000, 2)
                if cancel:
                    break
            for choice in obj.get("choices", []):
                if choice.get("index", 0) != 0:
                    continue
                finish = choice.get("finish_reason") or finish
                delta = choice.get("delta", {})
                if isinstance(delta.get("content"), str):
                    content.append(delta["content"])
                    content_chars += len(delta["content"])
                for call in delta.get("tool_calls") or []:
                    fn = call.get("function") or {}
                    tool_name += fn.get("name") or ""
                    arguments += fn.get("arguments") or ""
            require(content_chars + len(arguments) < 32768, "Synthetic output exceeded acceptance buffer.")
    return {"done": done, "first_token_ms": first, "total_ms": round((time.monotonic() - start) * 1000, 2),
            "finish_reason": finish, "route": route, "research_trace": trace,
            "ready_answer": "".join(content).strip() == "READY", "has_content": bool("".join(content).strip()),
            "tool_name": tool_name, "arguments": arguments, "native_usage": observer.usage,
            "native_timings": observer.timings}


def safe_stream(sample: dict) -> dict:
    # Never persist arguments or generated text.
    return {k: v for k, v in sample.items() if k != "arguments"}


def acceptance(client: httpx.Client, cfg: EdgeConfig, record: Any, *, online: bool, benchmark_runs: int = 0) -> None:
    base = f"http://127.0.0.1:{cfg.port}"
    headers = {"Authorization": f"Bearer {cfg.gateway_api_key}", "x-alie-project-id": cfg.default_project_id,
               "x-opencode-session-id": "rehearsal-api"}
    def get(path: str) -> dict:
        response = client.get(base + path, headers=headers)
        require(response.status_code == 200, f"{path} returned HTTP {response.status_code}.")
        return response.json()
    for path in ("/ready", "/v1/models", "/status"):
        require(client.get(base + path).status_code == 401, f"Unauthenticated {path} did not fail closed.")
    require(client.get(base + "/ready", headers={**headers, "Authorization": "Bearer invalid"}).status_code == 401,
            "Incorrect key accepted.")
    require(client.get(base + "/ready", headers={**headers, "x-alie-project-id": "wrong"}).status_code == 403,
            "Incorrect project accepted.")
    require(client.get(base + "/docs", headers=headers).status_code == 404, "Protected diagnostics exposed API docs.")
    require([row["id"] for row in get("/v1/models")["data"]] == [cfg.runtime_model], "Pinned model not advertised.")
    query = common_payload(cfg, "Return exactly READY. No other text.")
    for bad in ({**query, "model": "unconfigured-model"}, {**query, "max_tokens": cfg.default_output_tokens + 1},
                {**query, "max_completion_tokens": query["max_tokens"] + 1}):
        require(client.post(base + "/v1/chat/completions", json=bad, headers=headers).status_code == 400,
                "Model or output-budget rejection failed.")
    huge = {**query, "messages": [{"role": "user", "content": "x" * (cfg.context_window * 4 + 4096)}]}
    require(client.post(base + "/v1/chat/completions", json=huge, headers=headers).status_code == 400,
            "Oversized context not rejected.")
    cors = client.options(base + "/v1/chat/completions", headers={"Origin": "https://untrusted.example",
        "Access-Control-Request-Method": "POST"})
    require("access-control-allow-origin" not in cors.headers, "Unexpected browser cross-origin access.")
    record("security_and_context", {"status": "pass"})
    ready = get("/ready")
    record("resources_before", ready.get("governor", {}))

    # Memory is isolated in this run, not the user's persistent daily workspace.
    item = client.post(base + "/v1/memory", headers=headers, json={"content": "Rehearsal marker QUARTZ-918"})
    require(item.status_code == 201, "Scoped memory write failed.")
    require(any("QUARTZ-918" in row["content"] for row in get("/v1/memory")["items"]), "Scoped memory read failed.")
    require(client.get(base + "/v1/memory", headers={**headers, "x-alie-project-id": "wrong"}).status_code == 403,
            "Memory project boundary failed.")
    record("memory_scope", {"status": "pass"})

    answer = stream_check(client, base, headers, query)
    record("streaming", safe_stream(answer))
    require(answer["done"] and answer["ready_answer"] and answer["first_token_ms"] is not None, "READY streaming/content witness failed.")
    # Re-read fresh native context after actual generation, not the pre-load metadata.
    loaded = get("/ready").get("loaded_models", {})
    require(any(cfg.matches_runtime_model(name) and ctx >= cfg.context_window for name, ctx in loaded.items()),
            "Loaded native context could not be confirmed after inference.")
    record("loaded_context", {"status": "pass", "models": {name: ctx for name, ctx in loaded.items()
            if cfg.matches_runtime_model(name)}})

    tool_payload = common_payload(cfg, "Call read exactly once with filePath calculator.py. Use the tool, not text.")
    tool_payload["tools"] = [{"type": "function", "function": {"name": "read", "description": "Read a file. "
                              "Call this tool with filePath.", "parameters": {"type": "object",
                              "properties": {"filePath": {"type": "string"}}, "required": ["filePath"]}}}]
    tool = stream_check(client, base, headers, tool_payload)
    record("native_tool_call", safe_stream(tool))
    require(tool["done"] and tool["finish_reason"] == "tool_calls" and tool["tool_name"] == "read",
            "Native read tool-call witness failed; no shell or file action was executed.")
    require(isinstance(json.loads(tool["arguments"]), dict) and
            json.loads(tool["arguments"]).get("filePath") == "calculator.py", "Native tool arguments were not valid.")
    before = get("/metrics")["requests_cancelled"]
    interrupted = stream_check(client, base, headers, common_payload(cfg, "List numbers from 1 to 150 one per line.", 256), cancel=True)
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        metrics = get("/metrics")
        if not metrics["active_requests"] and not metrics["queued_requests"]:
            break
        time.sleep(0.1)
    require(not metrics["active_requests"] and not metrics["queued_requests"], "Generation lease was not released after disconnect.")
    again = stream_check(client, base, headers, query)
    require(again["done"] and again["ready_answer"], "Post-disconnect generation failed.")
    record("disconnect_recovery", {"status": "pass" if metrics["requests_cancelled"] > before else "inconclusive",
                                   "first_token_ms": interrupted["first_token_ms"], "follow_up_completed": True})

    public = "What is the latest Python release version?"
    response = client.post(base + "/v1/research", headers=headers, json={"query": public})
    if not online:
        require(response.status_code == 403, "Offline research endpoint was not blocked.")
        record("research", {"status": "offline_blocked"})
    else:
        blocked = client.post(base + "/v1/research", headers=headers, json={"query": r"Check C:\Users\Private\api_key.txt"})
        require(blocked.status_code == 400, "Synthetic private path was not blocked by research policy.")
        require(response.status_code == 200, f"Public research returned HTTP {response.status_code}.")
        cold = response.json()
        require(cold.get("status") == "ok" and bool(cold.get("sources")), "No live public evidence; check providers/connectivity.")
        warm_response = client.post(base + "/v1/research", headers=headers, json={"query": public})
        require(warm_response.status_code == 200, "Warm public research failed.")
        warm = warm_response.json()
        require(warm.get("cache_hit") is True and warm.get("sources") == cold.get("sources"), "Scoped cache-hit witness failed.")
        generation = stream_check(client, base, headers, common_payload(cfg, public))
        record("research", {"status": "pass", "cold_ms": cold.get("elapsed_ms"), "warm_ms": warm.get("elapsed_ms"),
                            "sources": len(cold["sources"]), "cache_hit": True, "automatic": safe_stream(generation)})
        require(generation["done"] and generation["route"] == "WEB" and generation["research_trace"]
                and generation["has_content"], "Automatic research route/visible trace/final answer not observed.")
    for index in range(benchmark_runs):
        samples = {}
        for name in (("direct", "edge") if index % 2 == 0 else ("edge", "direct")):
            # Do not benchmark around the governor while the machine is critical.
            get("/ready")
            sample = measure(client, cfg.upstream_v1_url if name == "direct" else base + "/v1",
                             query, cfg.upstream_api_key if name == "direct" else cfg.gateway_api_key)
            require(sample["done"] and sample["expected_answer"], f"{name} benchmark answer failed.")
            samples[name] = sample
        record("paired_benchmark", samples)
    record("resources_after", get("/ready").get("governor", {}))
    record("gateway_metrics", get("/metrics"))


def validate_effective_config(actual: dict, expected: dict) -> None:
    """Verify the effective v1 config without logging resolved credentials."""
    require(actual.get("enabled_providers") == ["alie"] and actual.get("model") == expected["model"],
            "OpenCode merged unexpected provider/model configuration.")
    opts = actual.get("provider", {}).get("alie", {}).get("options", {})
    exp = expected["provider"]["alie"]["options"]
    require(opts.get("baseURL") == exp["baseURL"] and opts.get("headers", {}).get("x-alie-project-id") == exp["headers"]["x-alie-project-id"],
            "OpenCode effective endpoint/project differs from the generated profile.")
    permissions = actual.get("permission", {})
    require(isinstance(permissions, dict) and all(permissions.get(name) == value for name, value in expected["permission"].items()),
            "OpenCode permissions were altered by merged configuration.")
    require(not actual.get("plugin") and all(isinstance(value, dict) and value.get("enabled") is False
            for value in actual.get("mcp", {}).values()), "Unexpected active OpenCode plugins/MCP.")
    build = actual.get("agent", {}).get("build", {})
    require(build.get("prompt") == expected["agent"]["build"]["prompt"] and
            build.get("permission") == expected["agent"]["build"]["permission"], "OpenCode build agent is not the lean approved profile.")



def client_read_test(client: httpx.Client, web_base: str, auth: tuple,
                     cfg: EdgeConfig, workspace: Path) -> dict:
    """Exercise the actual v1 agent harness, never approve mutations."""
    fixture = workspace / "calculator.py"
    original = hashlib.sha256(fixture.read_bytes()).digest()
    started = time.monotonic()
    session = client.post(web_base + "/session", auth=auth, json={"title": "ALIE read-only acceptance"}, timeout=15)
    require(session.status_code == 200, "OpenCode session creation failed.")
    session_id = session.json().get("id")
    require(isinstance(session_id, str) and bool(re.fullmatch(r"[A-Za-z0-9_-]{1,128}", session_id)),
            "OpenCode returned an invalid session ID.")
    session_url = web_base + "/session/" + session_id
    completed = False
    try:
        response = client.post(session_url + "/message", auth=auth, timeout=240,
            json={"model": {"providerID": "alie", "modelID": cfg.runtime_model}, "agent": "build",
                  "parts": [{"type": "text", "text": "Use read to read calculator.py. Tell me only the function name you read. "
                             "Do not edit, write, or run commands."}]})
        require(response.status_code == 200, "OpenCode read-only test returned a non-success status.")
        messages = client.get(session_url + "/message", auth=auth, timeout=15)
        require(messages.status_code == 200, "Could not verify OpenCode tool activity.")
        rows = messages.json()
        require(isinstance(rows, list), "Unexpected OpenCode message list.")
        reads = []
        for row in rows:
            for part in row.get("parts", []):
                if part.get("type") != "tool":
                    continue
                name = part.get("tool")
                state = part.get("state", {})
                require(name in ("read", "glob", "grep"), "OpenCode attempted an unexpected tool; no approval was granted.")
                if name == "read" and state.get("status") == "completed":
                    file_path = state.get("input", {}).get("filePath")
                    if isinstance(file_path, str):
                        path = Path(file_path)
                        if not path.is_absolute():
                            path = workspace / path
                        reads.append(path.resolve() == fixture.resolve())
        require(any(reads), "OpenCode did not complete a native read of calculator.py.")
        final = response.json()
        info = final.get("info", {})
        require(not info.get("error"), "OpenCode reported an agent/model error.")
        answer = " ".join(part.get("text", "") for part in final.get("parts", []) if part.get("type") == "text")
        require(bool(re.search(r"\badd\b", answer, re.I)), "OpenCode read was completed but the final answer did not name add.")
        require(hashlib.sha256(fixture.read_bytes()).digest() == original, "Read-only fixture changed unexpectedly.")
        completed = True
        return {"status": "pass", "session_id": session_id, "elapsed_ms": round((time.monotonic()-started)*1000, 2),
                "read_witness": True, "fixture_unchanged": True, "final_answer_verified": True}
    finally:
        if not completed:
            # Never grant permission programmatically. Abort only our session.
            try:
                client.post(session_url + "/abort", auth=auth, timeout=5)
            except httpx.HTTPError:
                pass



def native_residency(client: httpx.Client, cfg: EdgeConfig) -> dict:
    """Passive native Ollama accounting, not a measured layer-offload ratio."""
    if cfg.upstream_kind != "ollama":
        return {"status": "not_advertised_by_this_probe"}
    headers = {"Authorization": f"Bearer {cfg.upstream_api_key}"} if cfg.upstream_api_key else {}
    response = client.get(cfg.upstream_root_url + "/api/ps", headers=headers, timeout=5)
    require(response.status_code == 200, "Ollama native resident-model probe failed.")
    for item in response.json().get("models", []):
        if isinstance(item, dict) and cfg.matches_runtime_model(item.get("name", item.get("model"))):
            size, vram = item.get("size"), item.get("size_vram")
            data = {"context_length": item.get("context_length")}
            if type(size) is int and type(vram) is int and 0 <= vram <= size and size > 0:
                data.update({"reported_size_bytes": size, "reported_vram_bytes": vram,
                             "reported_resident_vram_fraction": round(vram / size, 4)})
            return data
    raise RehearsalError("Pinned resident model no longer advertised by Ollama.")


def verify_client_gateway_flow(path: Path, cfg: EdgeConfig, session_id: str) -> dict:
    """Check actual session-scoped OpenCode traffic, not just effective config."""
    matches = []
    # Fresh run, bounded tail; no prompt/response text or headers are persisted.
    with path.open("rb") as handle:
        end = handle.seek(0, 2)
        handle.seek(max(0, end - 256 * 1024))
        if end > 256 * 1024:
            handle.readline()
        for line in handle:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if (event.get("session_id") == session_id and event.get("project_id") == cfg.default_project_id
                    and event.get("status_code") == 200):
                require(event.get("route") == "DIRECT", "Read-only coding session unexpectedly triggered optional retrieval.")
                matches.append({"native_usage": event.get("native_usage", {}),
                                "native_timings": event.get("native_timings", {}),
                                "ttft_ms": event.get("ttft_ms"), "latency_ms": event.get("latency_ms"),
                                "prompt_saved_est": event.get("saved_prompt_tokens_est"),
                                "context": event.get("context", {})})
    require(bool(matches), "No successful session-scoped OpenCode DIRECT request was observed in Edge metrics.")
    return {"status": "pass", "session_header_verified": True, "requests": len(matches), "samples": matches}
