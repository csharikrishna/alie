#!/usr/bin/env python3
"""Benchmark Ollama context length, GPU residency, KV cache, VRAM/RAM, PP/TG speed,
and multi-needle long-context recall on Qwen3.5-4B-Salieri (Q4_K_M).

Stdlib only. Never fabricates metrics; writes raw JSON results to disk.
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import random
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

OLLAMA_URL = os.environ.get("OLLAMA_HOST_URL", "http://127.0.0.1:11434").rstrip("/")


class MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [
        ("dwLength", ctypes.c_ulong),
        ("dwMemoryLoad", ctypes.c_ulong),
        ("ullTotalPhys", ctypes.c_ulonglong),
        ("ullAvailPhys", ctypes.c_ulonglong),
        ("ullTotalPageFile", ctypes.c_ulonglong),
        ("ullAvailPageFile", ctypes.c_ulonglong),
        ("ullTotalVirtual", ctypes.c_ulonglong),
        ("ullAvailVirtual", ctypes.c_ulonglong),
        ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
    ]


def get_ram_snapshot_mb() -> tuple[float, float]:
    """Return (used_mb, avail_mb) for physical RAM."""
    stat = MEMORYSTATUSEX()
    stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
    total = stat.ullTotalPhys / (1024 * 1024)
    avail = stat.ullAvailPhys / (1024 * 1024)
    return round(total - avail, 1), round(avail, 1)


def get_gpu_snapshot_mib() -> dict[str, float]:
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=memory.total,memory.used,memory.free,utilization.gpu,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=5,
        ).strip()
        parts = [p.strip() for p in out.split(",")]
        return {
            "total_mib": float(parts[0]),
            "used_mib": float(parts[1]),
            "free_mib": float(parts[2]),
            "util_pct": float(parts[3]),
            "temp_c": float(parts[4]),
        }
    except Exception as exc:
        return {"error": str(exc)}


class ResourceMonitor:
    def __init__(self, interval: float = 0.15):
        self.interval = interval
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.peak_vram_used_mib = 0.0
        self.min_vram_free_mib = float("inf")
        self.peak_gpu_util_pct = 0.0
        self.peak_ram_used_mb = 0.0
        self.min_ram_avail_mb = float("inf")
        self.samples = 0

    def _run(self) -> None:
        while not self._stop.is_set():
            g = get_gpu_snapshot_mib()
            if "used_mib" in g:
                self.peak_vram_used_mib = max(self.peak_vram_used_mib, g["used_mib"])
                self.min_vram_free_mib = min(self.min_vram_free_mib, g["free_mib"])
                self.peak_gpu_util_pct = max(self.peak_gpu_util_pct, g["util_pct"])
            used_mb, avail_mb = get_ram_snapshot_mb()
            self.peak_ram_used_mb = max(self.peak_ram_used_mb, used_mb)
            self.min_ram_avail_mb = min(self.min_ram_avail_mb, avail_mb)
            self.samples += 1
            time.sleep(self.interval)

    def __enter__(self) -> "ResourceMonitor":
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *_: Any) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def summary(self) -> dict[str, Any]:
        return {
            "samples": self.samples,
            "peak_vram_used_mib": round(self.peak_vram_used_mib, 1),
            "min_vram_free_mib": round(self.min_vram_free_mib, 1) if self.min_vram_free_mib != float("inf") else None,
            "peak_gpu_util_pct": round(self.peak_gpu_util_pct, 1),
            "peak_ram_used_mb": round(self.peak_ram_used_mb, 1),
            "min_ram_avail_mb": round(self.min_ram_avail_mb, 1) if self.min_ram_avail_mb != float("inf") else None,
        }


def http_json(method: str, path: str, payload: dict[str, Any] | None = None, timeout: int = 300) -> dict[str, Any]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        f"{OLLAMA_URL}{path}",
        data=data,
        headers={"Content-Type": "application/json"},
        method=method,
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def stream_chat(payload: dict[str, Any], timeout: int = 300) -> dict[str, Any]:
    """Stream /api/chat to measure accurate TTFT and collect final Ollama timings."""
    payload = dict(payload)
    payload["stream"] = True
    req = urllib.request.Request(
        f"{OLLAMA_URL}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.perf_counter()
    ttft_s: float | None = None
    content_parts: list[str] = []
    thinking_parts: list[str] = []
    final_chunk: dict[str, Any] = {}
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            for raw_line in resp:
                line = raw_line.decode("utf-8").strip()
                if not line:
                    continue
                chunk = json.loads(line)
                msg = chunk.get("message") or {}
                c = msg.get("content") or ""
                th = msg.get("thinking") or ""
                if (c or th) and ttft_s is None:
                    ttft_s = time.perf_counter() - t0
                if c:
                    content_parts.append(c)
                if th:
                    thinking_parts.append(th)
                if chunk.get("done"):
                    final_chunk = chunk
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {exc.code}: {body[:500]}") from exc
    wall_s = time.perf_counter() - t0

    prompt_eval_count = final_chunk.get("prompt_eval_count", 0) or 0
    prompt_eval_ns = final_chunk.get("prompt_eval_duration", 0) or 0
    eval_count = final_chunk.get("eval_count", 0) or 0
    eval_ns = final_chunk.get("eval_duration", 0) or 0
    load_ns = final_chunk.get("load_duration", 0) or 0
    total_ns = final_chunk.get("total_duration", 0) or 0

    return {
        "content": "".join(content_parts),
        "thinking": "".join(thinking_parts),
        "done_reason": final_chunk.get("done_reason"),
        "ttft_s": round(ttft_s, 3) if ttft_s is not None else None,
        "wall_s": round(wall_s, 3),
        "load_s": round(load_ns / 1e9, 3),
        "total_s": round(total_ns / 1e9, 3),
        "prompt_eval_count": prompt_eval_count,
        "prompt_eval_s": round(prompt_eval_ns / 1e9, 3),
        "prompt_tps": round(prompt_eval_count / (prompt_eval_ns / 1e9), 2) if prompt_eval_ns > 0 else None,
        "eval_count": eval_count,
        "eval_s": round(eval_ns / 1e9, 3),
        "eval_tps": round(eval_count / (eval_ns / 1e9), 2) if eval_ns > 0 else None,
    }


def make_code_haystack(target_tokens: int, seed: int) -> tuple[str, dict[str, Any]]:
    """Build a realistic synthetic Python codebase with 3 embedded needles at 10%, 50%, 90%."""
    rng = random.Random(seed)
    # Empirically measured on Qwen3.5 tokenizer: ~151 tokens/module block.
    target_modules = max(6, int(target_tokens / 155))
    idx_start = max(1, int(target_modules * 0.10))
    idx_mid = int(target_modules * 0.50)
    idx_end = min(target_modules - 2, int(target_modules * 0.90))

    needles = {
        "start": f"ALPHA_{rng.randint(1000, 9999)}_{rng.choice(['KESTREL', 'COBALT', 'ORCHID', 'QUARTZ'])}",
        "mid": f"BETA_{rng.randint(1000, 9999)}_{rng.choice(['FERN', 'VECTOR', 'SLATE', 'AMBER'])}",
        "end": f"GAMMA_{rng.randint(1000, 9999)}_{rng.choice(['RIDGE', 'PULSE', 'DELTA', 'ONYX'])}",
        "sum_value": rng.randint(100, 400) + rng.randint(100, 400),
    }
    a_val = needles["sum_value"] // 2
    b_val = needles["sum_value"] - a_val

    domains = ["billing", "scheduler", "ledger", "cache", "parser", "router", "metrics", "storage"]
    blocks: list[str] = []
    for i in range(target_modules):
        dom = domains[i % len(domains)]
        extra = ""
        if i == idx_start:
            extra = f'    TOKEN_START = "{needles["start"]}"  # audit marker A\n    PART_A = {a_val}\n'
        elif i == idx_mid:
            extra = f'    TOKEN_MID = "{needles["mid"]}"  # audit marker B\n    PART_B = {b_val}\n'
        elif i == idx_end:
            extra = f'    TOKEN_END = "{needles["end"]}"  # audit marker C\n'
        mod_id = f"{dom}_{i:03d}"
        weight = rng.randint(3, 97)
        cap = rng.randint(16, 512)
        blocks.append(
            f"# --- module: services/{mod_id}.py ---\n"
            f"class {dom.title()}Worker{i:03d}:\n"
            f"{extra}"
            f"    def __init__(self, limit: int = {cap}) -> None:\n"
            f"        self.limit = limit\n"
            f"        self.weight = {weight}\n"
            f"        self.items: list[tuple[str, int]] = []\n\n"
            f"    def record(self, key: str, value: int) -> bool:\n"
            f"        if len(self.items) >= self.limit:\n"
            f"            self.items.pop(0)\n"
            f"        self.items.append((key, value * self.weight))\n"
            f"        return value >= 0\n\n"
            f"    def total(self) -> int:\n"
            f"        return sum(v for _, v in self.items)\n"
        )
    return "\n".join(blocks), needles


def get_ps_entry(model: str) -> dict[str, Any] | None:
    ps = http_json("GET", "/api/ps")
    for m in ps.get("models", []):
        if m.get("name") == model or m.get("model") == model:
            size = m.get("size", 0) or 0
            size_vram = m.get("size_vram", 0) or 0
            m["gpu_offload_pct"] = round(100.0 * size_vram / size, 2) if size > 0 else 0.0
            m["size_mib"] = round(size / (1024 * 1024), 1)
            m["size_vram_mib"] = round(size_vram / (1024 * 1024), 1)
            return m
    return None


def parse_needle_json(text: str) -> dict[str, Any] | None:
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    m = re.search(r"\{[^{}]*\}", cleaned, flags=re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


def run_benchmark(args: argparse.Namespace) -> dict[str, Any]:
    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    # Baseline telemetry before load
    baseline_gpu = get_gpu_snapshot_mib()
    baseline_ram_used, baseline_ram_avail = get_ram_snapshot_mb()
    print(f"[{args.tag}] Baseline GPU: {baseline_gpu} | RAM used={baseline_ram_used}MB avail={baseline_ram_avail}MB")

    # Warmup / load model at requested num_ctx
    print(f"[{args.tag}] Loading {args.model} with num_ctx={args.num_ctx} ...")
    warm_payload = {
        "model": args.model,
        "messages": [{"role": "user", "content": "Reply with exactly: READY"}],
        "keep_alive": "15m",
        "think": False,
        "options": {
            "num_ctx": args.num_ctx,
            "num_predict": 16,
            "temperature": 0.6,
            "top_p": 0.95,
            "top_k": 20,
        },
    }
    try:
        with ResourceMonitor() as mon:
            warm = stream_chat(warm_payload, timeout=240)
        warm_res = mon.summary()
    except Exception as exc:
        result = {
            "tag": args.tag,
            "model": args.model,
            "num_ctx": args.num_ctx,
            "kv_cache": args.kv_cache,
            "flash_attn": args.flash_attn,
            "status": "LOAD_FAILED",
            "error": str(exc),
            "baseline_gpu": baseline_gpu,
            "baseline_ram_mb": {"used": baseline_ram_used, "avail": baseline_ram_avail},
        }
        out_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(f"[{args.tag}] LOAD_FAILED: {exc}")
        return result

    ps_entry = get_ps_entry(args.model)
    print(f"[{args.tag}] Loaded! ps={json.dumps(ps_entry)} | warm load_s={warm['load_s']}s")

    tests: list[dict[str, Any]] = []
    # Short warm coding prompt
    short_prompt = (
        "Write a concise Python function `is_balanced(s: str) -> bool` that checks balanced (), [], {} "
        "brackets and ignores all other characters. Output only the code block."
    )
    print(f"[{args.tag}] Running short warm prompt ...")
    with ResourceMonitor() as mon:
        short_res = stream_chat(
            {
                "model": args.model,
                "messages": [{"role": "user", "content": short_prompt}],
                "keep_alive": "15m",
                "think": False,
                "options": {
                    "num_ctx": args.num_ctx,
                    "num_predict": 256,
                    "temperature": 0.6,
                    "top_p": 0.95,
                    "top_k": 20,
                },
            },
            timeout=240,
        )
    short_mon = mon.summary()
    tests.append({"name": "short_warm_nothink", **short_res, "resources": short_mon})
    print(
        f"  short: p={short_res['prompt_eval_count']}t ({short_res['prompt_tps']} t/s) "
        f"g={short_res['eval_count']}t ({short_res['eval_tps']} t/s) "
        f"ttft={short_res['ttft_s']}s peakVRAM={short_mon['peak_vram_used_mib']}MiB"
    )

    # Short prompt with thinking enabled (default Salieri mode)
    print(f"[{args.tag}] Running short warm prompt (thinking=True) ...")
    with ResourceMonitor() as mon:
        short_think = stream_chat(
            {
                "model": args.model,
                "messages": [{"role": "user", "content": short_prompt}],
                "keep_alive": "15m",
                "think": True,
                "options": {
                    "num_ctx": args.num_ctx,
                    "num_predict": 1024,
                    "temperature": 0.6,
                    "top_p": 0.95,
                    "top_k": 20,
                },
            },
            timeout=300,
        )
    st_mon = mon.summary()
    tests.append({"name": "short_warm_think", **short_think, "resources": st_mon})
    print(
        f"  short(think): p={short_think['prompt_eval_count']}t ({short_think['prompt_tps']} t/s) "
        f"g={short_think['eval_count']}t ({short_think['eval_tps']} t/s) "
        f"ttft={short_think['ttft_s']}s peakVRAM={st_mon['peak_vram_used_mib']}MiB"
    )

    # Multi-needle long-context verification
    haystack_target = int(args.num_ctx * args.fill_ratio)
    haystack, needles = make_code_haystack(haystack_target, seed=args.seed)
    long_prompt = (
        "Inspect the Python modules below. Extract the exact string values of TOKEN_START, TOKEN_MID, "
        "TOKEN_END, and compute PART_A + PART_B. Reply with ONLY a valid JSON object with keys "
        '{"token_start": ..., "token_mid": ..., "token_end": ..., "part_sum": <int>}.\n\n'
        f"{haystack}\n\n"
        "Return ONLY the JSON object now."
    )
    print(f"[{args.tag}] Running long-context multi-needle test (target ~{haystack_target} tokens) ...")
    with ResourceMonitor() as mon:
        long_res = stream_chat(
            {
                "model": args.model,
                "messages": [{"role": "user", "content": long_prompt}],
                "keep_alive": "15m",
                "think": False,
                "options": {
                    "num_ctx": args.num_ctx,
                    "num_predict": 256,
                    "temperature": 0.6,
                    "top_p": 0.95,
                    "top_k": 20,
                },
            },
            timeout=480,
        )
    long_mon = mon.summary()
    parsed = parse_needle_json(long_res["content"])
    checks = {
        "start_ok": bool(parsed and parsed.get("token_start") == needles["start"]),
        "mid_ok": bool(parsed and parsed.get("token_mid") == needles["mid"]),
        "end_ok": bool(parsed and parsed.get("token_end") == needles["end"]),
        "sum_ok": bool(parsed and parsed.get("part_sum") == needles["sum_value"]),
    }
    score = sum(1 for v in checks.values() if v)
    # Detect silent truncation (prompt_eval_count way below expected or capped at num_ctx/default 4096)
    truncated = long_res["prompt_eval_count"] < int(haystack_target * 0.75)
    tests.append(
        {
            "name": "long_multi_needle",
            "target_tokens": haystack_target,
            "needles": needles,
            "parsed": parsed,
            "checks": checks,
            "score": f"{score}/4",
            "silent_truncation_suspected": truncated,
            **long_res,
            "resources": long_mon,
        }
    )
    print(
        f"  long: p={long_res['prompt_eval_count']}t ({long_res['prompt_tps']} t/s) "
        f"g={long_res['eval_count']}t ({long_res['eval_tps']} t/s) "
        f"ttft={long_res['ttft_s']}s wall={long_res['wall_s']}s "
        f"score={score}/4 trunc={truncated} peakVRAM={long_mon['peak_vram_used_mib']}MiB"
    )

    result = {
        "tag": args.tag,
        "model": args.model,
        "num_ctx": args.num_ctx,
        "kv_cache": args.kv_cache,
        "flash_attn": args.flash_attn,
        "status": "OK",
        "baseline_gpu": baseline_gpu,
        "baseline_ram_mb": {"used": baseline_ram_used, "avail": baseline_ram_avail},
        "ollama_ps": ps_entry,
        "warmup": {**warm, "resources": warm_res},
        "tests": tests,
    }
    out_path.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"[{args.tag}] Saved -> {out_path}")
    return result


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True)
    p.add_argument("--tag", required=True)
    p.add_argument("--num-ctx", type=int, required=True)
    p.add_argument("--kv-cache", required=True)
    p.add_argument("--flash-attn", required=True)
    p.add_argument("--fill-ratio", type=float, default=0.80)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--output", required=True)
    args = p.parse_args()
    run_benchmark(args)


if __name__ == "__main__":
    main()
