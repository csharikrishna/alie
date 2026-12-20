"""Measure parallel retrieval and session cache; live mode targets only loopback."""
from __future__ import annotations

import argparse
import json
import os
import statistics
import time
import uuid

import httpx

from .config import ENV_GATEWAY_API_KEY
from .research import ParallelResearch
from .webrag import AdaptiveWebRAG

_DELAYS = {"wikipedia": 0.16, "instant_answer": 0.28, "news": 0.42}


def synthetic(runs: int) -> dict:
    def collect(name, query, deadline, url):
        time.sleep(_DELAYS[name])
        return [{"url": f"https://example.com/{name}", "provider": name,
                 "title": f"Python release {name}", "snippet": f"Public fact about Python from {name}."}]
    serial_ms, parallel_ms, cached_ms = [], [], []
    for index in range(runs):
        start = time.perf_counter()
        serial = [item for name in _DELAYS for item in collect(name, "Python", None, None)]
        serial_ms.append((time.perf_counter() - start) * 1000)
        engine = ParallelResearch(deadline_s=1.5, page_fetch=False, collect=collect)
        rag = AdaptiveWebRAG(fetcher=engine, fetch_deadline_s=1.7)
        start = time.perf_counter()
        records = rag.retrieve("Python", project_id="benchmark", session_id=str(index))
        parallel_ms.append((time.perf_counter() - start) * 1000)
        if {item["url"] for item in serial} != {rec.source_url for rec in records}:
            raise RuntimeError("synthetic evidence coverage mismatch")
        start = time.perf_counter()
        cached = rag.retrieve("Python", project_id="benchmark", session_id=str(index))
        cached_ms.append((time.perf_counter() - start) * 1000)
        if cached != records or rag.stats()["cache_hits"] != 1:
            raise RuntimeError("session cache mismatch")
    baseline, parallel = statistics.median(serial_ms), statistics.median(parallel_ms)
    return {"kind": "synthetic_provider_delays_no_network", "runs": runs,
            "sequential_median_ms": round(baseline, 2), "parallel_median_ms": round(parallel, 2),
            "latency_reduction_pct": round((baseline-parallel)/baseline*100, 1),
            "session_cache_median_ms": round(statistics.median(cached_ms), 3),
            "sources_each": 3}


def live(port: int, query: str, project: str | None) -> dict:
    session = "bench-" + uuid.uuid4().hex[:20]
    headers = {"x-alie-session-id": session}
    if project:
        headers["x-alie-project-id"] = project
    if os.environ.get(ENV_GATEWAY_API_KEY):
        headers["Authorization"] = f"Bearer {os.environ[ENV_GATEWAY_API_KEY]}"
    samples = []
    with httpx.Client(timeout=20, follow_redirects=False, trust_env=False) as client:
        for _ in range(2):
            start = time.perf_counter()
            progress = []
            result = None
            with client.stream("POST", f"http://127.0.0.1:{port}/v1/research?stream=true",
                               json={"query": query}, headers=headers) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    event = json.loads(line)
                    if event.get("type") == "progress":
                        progress.append({**event, "observed_ms": round((time.perf_counter()-start)*1000, 2)})
                    elif event.get("type") in ("result", "error"):
                        result = {k: v for k, v in event.items() if k != "output"}
            samples.append({"total_ms": round((time.perf_counter()-start)*1000, 2),
                            "progress": progress, "result": result})
    return {"kind": "live_local_gateway", "samples": samples}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--synthetic", action="store_true")
    mode.add_argument("--query", help="Only use non-private public terms. Sends the query to configured public providers.")
    parser.add_argument("--runs", type=int, default=5)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--project")
    args = parser.parse_args()
    if not 1 <= args.runs <= 30 or not 1 <= args.port <= 65535:
        parser.error("invalid runs or port")
    report = synthetic(args.runs) if args.synthetic else live(args.port,args.query,args.project)
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
