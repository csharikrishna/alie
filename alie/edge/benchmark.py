"""Paired local OpenAI-compatible benchmark; no remote endpoint or model download."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
from pathlib import Path
import statistics
import time

import httpx

from .config import EdgeConfig, ENV_GATEWAY_API_KEY, ENV_UPSTREAM_API_KEY
from .context import estimate_prompt_tokens
from .workstation import compact_tools, restrict_core_tools


def fixture() -> dict:
    """Synthetic verbose-tool stress fixture, not an actual OpenCode capture."""
    descriptions = [
        ("read", ["filePath"], ["offset", "limit"]),
        ("glob", ["pattern"], ["path"]),
        ("grep", ["pattern"], ["path", "include"]),
        ("edit", ["filePath", "oldString", "newString"], ["replaceAll"]),
        ("write", ["filePath", "content"], []),
        ("bash", ["command", "description"], ["timeout", "workdir"]),
    ]
    tools = []
    for name, required, optional in descriptions:
        properties = {k: {"type": "string"} for k in required + optional}
        for k in ("offset", "limit", "timeout"):
            if k in properties:
                properties[k] = {"type": "integer"}
        if "replaceAll" in properties:
            properties["replaceAll"] = {"type": "boolean"}
        tools.append({"type": "function", "function": {
            "name": name, "description": (
                f"Use the {name} tool to do local coding tasks. Read existing files first. "
                "Use narrow paths and respect approval rules. Do not expose private information. "
                "Prefer small targeted changes and inspect results before taking further action. "
            ) * 6,
            "parameters": {"type": "object", "properties": properties, "required": required},
        }})
    return {"messages": [{"role": "system", "content": "You are a local coding assistant."},
                         {"role": "user", "content": "Return exactly the word READY. Do not call tools."}],
            "tools": tools}


def synthetic(runs: int) -> dict:
    payload = fixture()
    before = estimate_prompt_tokens(payload)
    samples = []
    for _ in range(runs):
        start = time.perf_counter_ns()
        compacted, count = compact_tools(payload)
        after = estimate_prompt_tokens(compacted)
        samples.append((time.perf_counter_ns() - start) / 1000)
    return {"kind": "synthetic_verbose_tools", "runs": runs, "tools_compacted": count,
            "before_tokens_est": before, "after_tokens_est": after,
            "saved_tokens_est": before - after,
            "median_compaction_and_estimate_us": round(statistics.median(samples), 2)}


def strict_synthetic(runs: int) -> dict:
    """Eleven synthetic tools, not a captured OpenCode request."""
    payload = fixture()
    for name in ("task", "skill", "question", "custom_mcp", "webfetch"):
        payload["tools"].append({"type": "function", "function": {
            "name": name, "description": "unused description " * 80,
            "parameters": {"type": "object"}}})
    before = estimate_prompt_tokens(payload)
    compact_only = estimate_prompt_tokens(compact_tools(payload)[0])
    samples = []
    for _ in range(runs):
        start = time.perf_counter_ns()
        filtered, removed = restrict_core_tools(payload)
        compacted, changed = compact_tools(filtered)
        after = estimate_prompt_tokens(compacted)
        samples.append((time.perf_counter_ns() - start) / 1000)
    return {"kind": "synthetic_eleven_tools", "runs": runs, "before_tokens_est": before,
            "compact_only_tokens_est": compact_only, "strict_and_compact_tokens_est": after,
            "tools_removed": removed, "tools_compacted": changed,
            "median_filter_compact_estimate_us": round(statistics.median(samples), 2)}


def source_components(checkout: Path) -> dict:
    """Reconstruct static OpenCode v1 prompt components from a local checkout."""
    from .setup import LEAN_AGENT_PROMPT

    root = checkout / "packages" / "opencode" / "src"
    payload = fixture()
    payload["tools"] = payload["tools"][:-1]  # shell is dynamically rendered
    payload["messages"][0]["content"] = (root / "session/prompt/default.txt").read_text(encoding="utf-8")
    for tool in payload["tools"]:
        fn = tool["function"]
        fn["description"] = (root / "tool" / (fn["name"] + ".txt")).read_text(encoding="utf-8")
    before = estimate_prompt_tokens(payload)
    compacted, count = compact_tools(payload)
    after = estimate_prompt_tokens(compacted)
    lean = {**compacted, "messages": [{"role": "system", "content": LEAN_AGENT_PROMPT}, payload["messages"][1]]}
    lean_after = estimate_prompt_tokens(lean)
    return {"kind": "static_source_components", "tools_compacted": count,
            "before_tokens_est": before, "tools_only_tokens_est": after,
            "lean_plus_tools_tokens_est": lean_after, "saved_tokens_est": before - lean_after,
            "excludes": "dynamic shell, runtime and project prompts, MCP, conversation; reconstructed parameter schemas"}


async def mock_pairs(runs: int) -> dict:
    """In-process mock-provider/ASGI overhead, not TCP or model performance."""
    from .app import create_edge_app
    from .governor import ResourceGovernor
    from .proxy import OllamaProvider

    cfg = EdgeConfig(compact_tool_descriptions=True)
    provider = OllamaProvider(cfg)
    await provider.aclose()
    mock = httpx.MockTransport(lambda _: httpx.Response(
        200, json={"choices": [{"finish_reason": "stop", "message": {"content": "READY"}}]}))
    provider._client = httpx.AsyncClient(transport=mock, trust_env=False)
    governor = ResourceGovernor(probe_fn=lambda: {
        "ram_free_mib": 6000, "vram_free_mib": 837, "gpu_temp_c": 65})
    app = create_edge_app(cfg, provider, governor)
    samples: dict[str, list[float]] = {"direct_mock": [], "edge_asgi": []}
    payload = {**fixture(), "model": "fixture"}
    try:
        async with httpx.AsyncClient(transport=mock, base_url="http://local-test") as direct, httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://local-edge"
        ) as edge:
            clients = {"direct_mock": direct, "edge_asgi": edge}
            for i in range(runs + 10):
                for name in (("direct_mock", "edge_asgi") if i % 2 == 0 else ("edge_asgi", "direct_mock")):
                    start = time.perf_counter_ns()
                    response = await clients[name].post("/v1/chat/completions", json=payload)
                    response.raise_for_status()
                    if response.json()["choices"][0]["message"]["content"] != "READY":
                        raise RuntimeError("mock response mismatch")
                    if i >= 10:
                        samples[name].append((time.perf_counter_ns() - start) / 1e6)
            metrics = (await edge.get("/metrics")).json()
        return {"kind": "mock_transport_asgi_no_tcp_or_gpu", "paired_runs": runs,
                "direct_mock_median_ms": round(statistics.median(samples["direct_mock"]), 3),
                "edge_asgi_median_ms": round(statistics.median(samples["edge_asgi"]), 3),
                "edge_asgi_p95_ms": round(sorted(samples["edge_asgi"])[max(0, (95 * runs + 99)//100 - 1)], 3),
                "saved_tokens_est_per_request": metrics["last_context"]["saved_tokens_est"],
                "correct_responses": runs * 2}
    finally:
        await provider.aclose()


def measure(client: httpx.Client, base: str, payload: dict, key: str | None) -> dict:
    start = time.perf_counter()
    first = None
    first_research_trace = None
    chunks = []
    usage = {}
    finished = False
    tool_called = False
    with client.stream("POST", base + "/chat/completions", json=payload,
                       headers={"Authorization": f"Bearer {key}"} if key else {}) as response:
        response.raise_for_status()
        for line in response.iter_lines():
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                finished = True
                break
            obj = json.loads(data)
            if str(obj.get("id", "")).startswith("alie-research-"):
                if first_research_trace is None:
                    first_research_trace = time.perf_counter()
                continue
            if obj.get("usage"):
                usage = {k: v for k, v in obj["usage"].items() if k in ("prompt_tokens", "completion_tokens", "total_tokens")}
            for choice in obj.get("choices", []):
                delta = choice.get("delta", {})
                tool_called |= bool(delta.get("tool_calls"))
                if delta.get("content") or delta.get("reasoning") or delta.get("reasoning_content") or delta.get("tool_calls"):
                    if first is None:
                        first = time.perf_counter()
                if isinstance(delta.get("content"), str):
                    chunks.append(delta["content"])
        saved = response.headers.get("x-alie-prompt-saved-est")
    return {"ttft_ms": round((first - start) * 1000, 2) if first else None,
            "research_trace_ms": round((first_research_trace-start)*1000, 2) if first_research_trace else None,
            "total_ms": round((time.perf_counter() - start) * 1000, 2),
            "usage": usage, "done": finished,
            "expected_answer": "".join(chunks).strip() == "READY" and not tool_called,
            "unexpected_tool_call": tool_called, "saved_tokens_est": int(saved) if saved else None}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--synthetic", action="store_true", help="CPU-only; no inference or network.")
    parser.add_argument("--strict-synthetic", action="store_true", help="Eleven synthetic tool schemas; strict filtering plus compaction.")
    parser.add_argument("--mock", action="store_true", help="CPU-only mock provider and ASGI comparison (no TCP/GPU).")
    parser.add_argument("--opencode-source", type=Path, help="Estimate static components from an existing OpenCode v1 source checkout (no network).")
    parser.add_argument("--model")
    parser.add_argument("--direct", default="http://127.0.0.1:11434/v1")
    parser.add_argument("--edge", default="http://127.0.0.1:8000/v1")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--tools", action="store_true", help="Use synthetic verbose tools; compare with compaction enabled.")
    args = parser.parse_args()
    if not 1 <= args.runs <= 10000:
        parser.error("runs must be in 1..10000")
    if args.mock:
        print(json.dumps(asyncio.run(mock_pairs(args.runs)), indent=2))
        return 0
    if args.opencode_source:
        print(json.dumps(source_components(args.opencode_source), indent=2))
        return 0
    if args.strict_synthetic:
        print(json.dumps(strict_synthetic(args.runs), indent=2))
        return 0
    if args.synthetic:
        print(json.dumps(synthetic(args.runs), indent=2))
        return 0
    if not args.model or args.runs > 30:
        parser.error("live runs require --model and runs <= 30")
    direct = EdgeConfig(upstream_base_url=args.direct).upstream_v1_url
    edge = EdgeConfig(upstream_base_url=args.edge).upstream_v1_url
    payload = {**fixture(), "model": args.model, "stream": True, "stream_options": {"include_usage": True},
               "max_tokens": 128, "temperature": 0}
    if not args.tools:
        payload.pop("tools")
    results = {"direct": [], "edge": []}
    targets = {
        "direct": (direct, os.environ.get(ENV_UPSTREAM_API_KEY)),
        "edge": (edge, os.environ.get(ENV_GATEWAY_API_KEY)),
    }
    with httpx.Client(timeout=300, trust_env=False, follow_redirects=False) as client:
        # Alternate order; warmup each path, then retain every measured sample.
        for target in targets.values():
            measure(client, target[0], payload, target[1])
        for i in range(args.runs):
            for name in (("direct", "edge") if i % 2 == 0 else ("edge", "direct")):
                url, key = targets[name]
                results[name].append(measure(client, url, payload, key))
    summary = {}
    for name, rows in results.items():
        summary[name] = {
            "median_total_ms": statistics.median(row["total_ms"] for row in rows),
            "median_ttft_ms": statistics.median([row["ttft_ms"] for row in rows if row["ttft_ms"] is not None]) if any(row["ttft_ms"] is not None for row in rows) else None,
            "correct": sum(row["expected_answer"] for row in rows),
            "completed": sum(row["done"] for row in rows),
        }
    print(json.dumps({"kind": "live_paired", "runs": args.runs, "synthetic_tools": args.tools,
                      "summary": summary, "samples": results}, indent=2))
    return 0 if all(row["done"] and row["expected_answer"] for rows in results.values() for row in rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
