#!/usr/bin/env python3
"""Automated sandbox coding, debugging, multi-file reasoning, structured output,
and native tool-calling test suite for Qwen3.5-4B-Salieri (Q4_K_M) via Ollama.

All generated code executes ONLY inside an isolated tempfile.TemporaryDirectory()
with a hard timeout. Stdlib only.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any

from benchmark_ctx import ResourceMonitor, get_ps_entry, stream_chat

OLLAMA_URL = os.environ.get("OLLAMA_HOST_URL", "http://127.0.0.1:11434").rstrip("/")


def extract_python_code(text: str) -> str:
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    m = re.search(r"```(?:python|py)?\s*\n(.*?)```", cleaned, flags=re.S | re.I)
    return m.group(1).strip() if m else cleaned


def extract_json_obj(text: str) -> Any:
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", cleaned, flags=re.S)
        if m:
            return json.loads(m.group(0))
        raise


def run_sandbox_tests(files: dict[str, str], test_code: str, timeout: int = 15) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory(prefix="salieri_sb_") as tmp:
        root = Path(tmp)
        for rel, content in files.items():
            fp = root / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(content, encoding="utf-8")
        tf = root / "_test_suite.py"
        tf.write_text(test_code, encoding="utf-8")
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "unittest", "_test_suite.py", "-v"],
                cwd=tmp,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
            out = (proc.stdout + "\n" + proc.stderr).strip()
            return proc.returncode == 0, out[-1800:]
        except subprocess.TimeoutExpired:
            return False, f"TIMEOUT after {timeout}s"


def chat_once(model: str, messages: list[dict[str, Any]], num_ctx: int, num_predict: int,
              think: bool = True, fmt: dict[str, Any] | None = None,
              tools: list[dict[str, Any]] | None = None, timeout: int = 300) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "model": model,
        "messages": messages,
        "stream": False,
        "keep_alive": "15m",
        "think": think,
        "options": {
            "num_ctx": num_ctx,
            "num_predict": num_predict,
            "temperature": 0.6,
            "top_p": 0.95,
            "top_k": 20,
        },
    }
    if fmt is not None:
        payload["format"] = fmt
    if tools is not None:
        payload["tools"] = tools

    req = urllib.request.Request(
        f"{OLLAMA_URL}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    wall_s = time.perf_counter() - t0
    pec = data.get("prompt_eval_count", 0) or 0
    pens = data.get("prompt_eval_duration", 0) or 0
    ec = data.get("eval_count", 0) or 0
    ens = data.get("eval_duration", 0) or 0
    return {
        "message": data.get("message") or {},
        "done_reason": data.get("done_reason"),
        "wall_s": round(wall_s, 3),
        "prompt_eval_count": pec,
        "prompt_tps": round(pec / (pens / 1e9), 2) if pens > 0 else None,
        "eval_count": ec,
        "eval_tps": round(ec / (ens / 1e9), 2) if ens > 0 else None,
    }


def test_codegen_lru_ttl(model: str, num_ctx: int) -> dict[str, Any]:
    prompt = (
        "Write a Python module `lru_ttl.py` implementing a thread-safe class `LRUTTLCache` with:\n"
        "- `__init__(self, capacity: int, default_ttl: float, clock=time.monotonic)` (raise ValueError if capacity <= 0 or default_ttl <= 0)\n"
        "- `get(self, key, default=None)`: returns value if present and not expired (expires when `clock() >= expires_at`), updates LRU recency, increments hit/miss stats.\n"
        "- `put(self, key, value, ttl: float | None = None)`: inserts/updates key with TTL (`ttl if ttl is not None else default_ttl`), purges expired entries before evicting the least recently used live entry if over capacity.\n"
        "- `delete(self, key) -> bool`: removes key if present and unexpired, returns True if removed else False.\n"
        "- `stats(self) -> dict`: returns `{'hits': int, 'misses': int, 'evictions': int, 'size': int}` (size counts only unexpired entries).\n"
        "Return ONLY a single ```python code block."
    )
    tests = """
import threading, unittest
from lru_ttl import LRUTTLCache

class TestLRUTTL(unittest.TestCase):
    def test_validation(self):
        with self.assertRaises(ValueError): LRUTTLCache(0, 1.0)
        with self.assertRaises(ValueError): LRUTTLCache(2, 0.0)

    def test_lru_and_ttl(self):
        now = [100.0]
        c = LRUTTLCache(2, 10.0, clock=lambda: now[0])
        c.put("a", 1)
        c.put("b", 2)
        self.assertEqual(c.get("a"), 1)  # a is MRU
        c.put("c", 3)  # evicts b
        self.assertIsNone(c.get("b"))
        self.assertEqual(c.get("a"), 1)
        self.assertEqual(c.get("c"), 3)
        now[0] += 10.0
        self.assertIsNone(c.get("a"))
        self.assertEqual(c.get("c", "MISS"), "MISS")
        st = c.stats()
        self.assertEqual(st["size"], 0)
        self.assertEqual(st["evictions"], 1)
        self.assertEqual(st["hits"], 3)
        self.assertEqual(st["misses"], 3)

    def test_expired_not_evicting_live(self):
        now = [0.0]
        c = LRUTTLCache(2, 5.0, clock=lambda: now[0])
        c.put("a", 1, ttl=2.0)
        c.put("b", 2, ttl=10.0)
        now[0] = 3.0
        c.put("c", 3, ttl=10.0)
        self.assertEqual(c.get("b"), 2)
        self.assertEqual(c.get("c"), 3)
        self.assertEqual(c.stats()["evictions"], 0)

    def test_delete_and_threads(self):
        now = [0.0]
        c = LRUTTLCache(50, 60.0, clock=lambda: now[0])
        c.put("x", 99)
        self.assertTrue(c.delete("x"))
        self.assertFalse(c.delete("x"))
        def work(tid):
            for i in range(100):
                c.put(f"{tid}-{i}", i)
                c.get(f"{tid}-{i}")
        ts = [threading.Thread(target=work, args=(t,)) for t in range(4)]
        for t in ts: t.start()
        for t in ts: t.join()
        self.assertLessEqual(c.stats()["size"], 50)
"""
    with ResourceMonitor() as mon:
        res = stream_chat(
            {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "keep_alive": "15m",
                "think": True,
                "options": {"num_ctx": num_ctx, "num_predict": 2048, "temperature": 0.6, "top_p": 0.95, "top_k": 20},
            },
            timeout=300,
        )
    code = extract_python_code(res["content"])
    ok, log = run_sandbox_tests({"lru_ttl.py": code}, tests)
    return {
        "name": "codegen_lru_ttl",
        "passed": ok,
        "test_output": log,
        "prompt_eval_count": res["prompt_eval_count"],
        "prompt_tps": res["prompt_tps"],
        "eval_count": res["eval_count"],
        "eval_tps": res["eval_tps"],
        "wall_s": res["wall_s"],
        "ttft_s": res["ttft_s"],
        "done_reason": res["done_reason"],
        "resources": mon.summary(),
    }


def test_codegen_intervals(model: str, num_ctx: int) -> dict[str, Any]:
    prompt = (
        "Write a Python module `intervals.py` with two functions:\n"
        "1. `merge_and_find_gaps(intervals: list[tuple[int, int]], window: tuple[int, int]) -> tuple[list[tuple[int, int]], list[tuple[int, int]]]`:\n"
        "   Clips intervals to `window = (w_start, w_end)` (discarding zero/negative-length clipped segments), merges overlapping AND touching intervals (`a_end >= b_start`), and returns `(merged, gaps)` inside `window`. Empty intervals -> `([], [(w_start, w_end)])` if `w_start < w_end` else `([], [])`.\n"
        "2. `min_meeting_rooms(intervals: list[tuple[int, int]]) -> int`:\n"
        "   Returns the minimum number of rooms needed for half-open intervals `[start, end)` (ignore intervals where `start >= end`). Touching `[0, 10)` and `[10, 20)` only need 1 room.\n"
        "Return ONLY a single ```python code block."
    )
    tests = """
import unittest
from intervals import merge_and_find_gaps, min_meeting_rooms

class TestIntervals(unittest.TestCase):
    def test_merge_gaps(self):
        self.assertEqual(merge_and_find_gaps([], (0, 10)), ([], [(0, 10)]))
        self.assertEqual(merge_and_find_gaps([], (5, 5)), ([], []))
        self.assertEqual(
            merge_and_find_gaps([(15, 20), (-5, 3), (3, 6), (8, 12)], (0, 10)),
            ([(0, 6), (8, 10)], [(6, 8)]),
        )
        self.assertEqual(
            merge_and_find_gaps([(2, 5), (4, 8), (1, 3)], (0, 10)),
            ([(1, 8)], [(0, 1), (8, 10)]),
        )

    def test_rooms(self):
        self.assertEqual(min_meeting_rooms([]), 0)
        self.assertEqual(min_meeting_rooms([(5, 5), (8, 3)]), 0)
        self.assertEqual(min_meeting_rooms([(0, 10), (10, 20), (20, 30)]), 1)
        self.assertEqual(min_meeting_rooms([(0, 30), (5, 10), (15, 20)]), 2)
        self.assertEqual(min_meeting_rooms([(-10, 0), (-5, 5), (-2, 2), (0, 10)]), 3)
"""
    with ResourceMonitor() as mon:
        res = stream_chat(
            {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "keep_alive": "15m",
                "think": True,
                "options": {"num_ctx": num_ctx, "num_predict": 2048, "temperature": 0.6, "top_p": 0.95, "top_k": 20},
            },
            timeout=300,
        )
    code = extract_python_code(res["content"])
    ok, log = run_sandbox_tests({"intervals.py": code}, tests)
    return {
        "name": "codegen_intervals",
        "passed": ok,
        "test_output": log,
        "prompt_eval_count": res["prompt_eval_count"],
        "prompt_tps": res["prompt_tps"],
        "eval_count": res["eval_count"],
        "eval_tps": res["eval_tps"],
        "wall_s": res["wall_s"],
        "ttft_s": res["ttft_s"],
        "done_reason": res["done_reason"],
        "resources": mon.summary(),
    }


def test_debug_rate_limiter(model: str, num_ctx: int) -> dict[str, Any]:
    buggy = """import threading
import time

class SlidingWindowRateLimiter:
    def __init__(self, max_requests: int, window_seconds: float, clock=time.monotonic):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.clock = clock
        self._hits = {}
        self._lock = threading.Lock()

    def allow(self, key: str) -> bool:
        now = self.clock()
        bucket = self._hits.setdefault(key, [])
        cutoff = now - self.window_seconds
        for ts in bucket:
            if ts < cutoff:
                bucket.remove(ts)
        if len(bucket) > self.max_requests:
            return False
        bucket.append(now)
        return True
"""
    prompt = (
        "Fix all bugs in `rate_limiter.py`. Requirements: thread-safe per key; requests with timestamp `<= now - window_seconds` "
        "are expired (boundary exact: if window is 10s, a hit at t=0 is expired at t=10); allow at most `max_requests` inside the window; "
        "do NOT mutate a list while iterating over it. Return ONLY the corrected complete Python file in a single ```python block.\n\n"
        f"```python\n{buggy}```\n\n"
        "Failing test summary:\n"
        "- AssertionError: allow('u') returned True on the 3rd request when max_requests=2\n"
        "- AssertionError: stale entries skipped during removal when iterating list in-place\n"
        "- AssertionError: hit at t=0.0 still counted at t=10.0 with window_seconds=10.0"
    )
    tests = """
import threading, unittest
from rate_limiter import SlidingWindowRateLimiter

class TestLimiter(unittest.TestCase):
    def test_limit_and_boundary(self):
        now = [0.0]
        rl = SlidingWindowRateLimiter(2, 10.0, clock=lambda: now[0])
        self.assertTrue(rl.allow("u"))
        now[0] = 2.0
        self.assertTrue(rl.allow("u"))
        now[0] = 3.0
        self.assertFalse(rl.allow("u"))
        now[0] = 10.0  # t=0.0 expired
        self.assertTrue(rl.allow("u"))
        self.assertFalse(rl.allow("u"))

    def test_many_expired(self):
        now = [0.0]
        rl = SlidingWindowRateLimiter(5, 10.0, clock=lambda: now[0])
        for i in range(5):
            self.assertTrue(rl.allow("k"))
            now[0] += 0.1
        now[0] = 20.0
        for _ in range(5):
            self.assertTrue(rl.allow("k"))
        self.assertFalse(rl.allow("k"))

    def test_concurrency(self):
        now = [0.0]
        rl = SlidingWindowRateLimiter(10, 60.0, clock=lambda: now[0])
        allowed = []
        lock = threading.Lock()
        def worker():
            ok = rl.allow("shared")
            with lock: allowed.append(ok)
        ts = [threading.Thread(target=worker) for _ in range(25)]
        for t in ts: t.start()
        for t in ts: t.join()
        self.assertEqual(sum(allowed), 10)
"""
    with ResourceMonitor() as mon:
        res = stream_chat(
            {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "keep_alive": "15m",
                "think": True,
                "options": {"num_ctx": num_ctx, "num_predict": 1536, "temperature": 0.6, "top_p": 0.95, "top_k": 20},
            },
            timeout=300,
        )
    code = extract_python_code(res["content"])
    ok, log = run_sandbox_tests({"rate_limiter.py": code}, tests)
    return {
        "name": "debug_rate_limiter",
        "passed": ok,
        "test_output": log,
        "prompt_eval_count": res["prompt_eval_count"],
        "prompt_tps": res["prompt_tps"],
        "eval_count": res["eval_count"],
        "eval_tps": res["eval_tps"],
        "wall_s": res["wall_s"],
        "ttft_s": res["ttft_s"],
        "done_reason": res["done_reason"],
        "resources": mon.summary(),
    }


def test_multifile_reasoning(model: str, num_ctx: int) -> dict[str, Any]:
    files = {
        "models.py": (
            "from dataclasses import dataclass\n"
            "@dataclass(frozen=True)\n"
            "class LineItem:\n"
            "    sku: str\n"
            "    unit_cents: int\n"
            "    qty: int\n"
            "    tax_exempt: bool = False\n"
        ),
        "discounts.py": (
            "def apply_percent_discount(amount_cents: int, percent_off: float) -> int:\n"
            "    # percent_off is a percentage in [0, 100], e.g. 15 means 15% off\n"
            "    return int(round(amount_cents * (1.0 - percent_off)))\n"
        ),
        "checkout.py": (
            "from decimal import Decimal, ROUND_HALF_UP\n"
            "from models import LineItem\n"
            "from discounts import apply_percent_discount\n\n"
            "def compute_total_cents(items: list[LineItem], percent_off: float, tax_rate: float) -> int:\n"
            "    # Spec:\n"
            "    # 1. Discount applies proportionally to each line's subtotal (rounded half-up to cents).\n"
            "    # 2. Tax applies ONLY to non-tax-exempt discounted line amounts, rounded half-up once on taxable sum.\n"
            "    # 3. Total = sum(discounted line amounts) + tax.\n"
            "    subtotal = sum(i.unit_cents * i.qty for i in items)\n"
            "    discounted_total = apply_percent_discount(subtotal, percent_off)\n"
            "    tax = int((Decimal(discounted_total) * Decimal(str(tax_rate))).quantize(Decimal('1'), rounding=ROUND_HALF_UP))\n"
            "    return discounted_total + tax\n"
        ),
    }
    prompt = (
        "These 3 files belong to one Python package. Find and fix ALL cross-file bugs according to the spec in `checkout.py`.\n"
        "Respond with ONLY a JSON object mapping filenames to their complete fixed source code, e.g.:\n"
        '{"discounts.py": "...", "checkout.py": "..."}\n'
        "Include every file you change.\n\n"
        + "\n\n".join(f"### {name}\n```python\n{src}```" for name, src in files.items())
    )
    tests = """
import unittest
from models import LineItem
from discounts import apply_percent_discount
from checkout import compute_total_cents

class TestCheckout(unittest.TestCase):
    def test_discount_unit(self):
        self.assertEqual(apply_percent_discount(1000, 15), 850)
        self.assertEqual(apply_percent_discount(1000, 0), 1000)
        self.assertEqual(apply_percent_discount(1000, 100), 0)

    def test_tax_exempt_and_discount(self):
        items = [
            LineItem("FOOD", 1000, 1, tax_exempt=True),   # 10% off -> 900, no tax
            LineItem("BOOK", 2000, 2, tax_exempt=False),  # 10% off -> 3600, 10% tax -> 360
        ]
        self.assertEqual(compute_total_cents(items, 10.0, 0.10), 900 + 3600 + 360)

    def test_rounding_half_up(self):
        items = [LineItem("A", 105, 1, tax_exempt=False)]  # 50% off -> 52.5 -> 53, 10% tax -> 5.3 -> 5
        self.assertEqual(compute_total_cents(items, 50.0, 0.10), 58)
"""
    with ResourceMonitor() as mon:
        res = stream_chat(
            {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "keep_alive": "15m",
                "think": True,
                "options": {"num_ctx": num_ctx, "num_predict": 2048, "temperature": 0.6, "top_p": 0.95, "top_k": 20},
            },
            timeout=300,
        )
    merged = dict(files)
    parse_err = None
    changed_files: list[str] = []
    try:
        patch = extract_json_obj(res["content"])
        if not isinstance(patch, dict):
            raise ValueError("Expected JSON object")
        for k, v in patch.items():
            if k in merged and isinstance(v, str):
                merged[k] = v
                changed_files.append(k)
    except Exception as exc:
        parse_err = str(exc)

    ok, log = (False, f"JSON parse error: {parse_err}") if parse_err else run_sandbox_tests(merged, tests)
    return {
        "name": "multifile_reasoning",
        "passed": ok,
        "changed_files": changed_files,
        "test_output": log,
        "prompt_eval_count": res["prompt_eval_count"],
        "prompt_tps": res["prompt_tps"],
        "eval_count": res["eval_count"],
        "eval_tps": res["eval_tps"],
        "wall_s": res["wall_s"],
        "ttft_s": res["ttft_s"],
        "done_reason": res["done_reason"],
        "resources": mon.summary(),
    }


def test_structured_output(model: str, num_ctx: int) -> dict[str, Any]:
    schema = {
        "type": "object",
        "properties": {
            "root_cause_file": {"type": "string"},
            "severity": {"type": "string", "enum": ["low", "medium", "high", "critical"]},
            "exception_type": {"type": "string"},
            "line_number": {"type": "integer"},
            "summary": {"type": "string"},
            "fix_steps": {"type": "array", "items": {"type": "string"}, "minItems": 2},
        },
        "required": ["root_cause_file", "severity", "exception_type", "line_number", "summary", "fix_steps"],
        "additionalProperties": False,
    }
    prompt = (
        "Analyze this production traceback and output the structured JSON report.\n"
        "```text\n"
        "Traceback (most recent call last):\n"
        '  File "app/server.py", line 88, in handle_request\n'
        "    return parse_config(raw_bytes)\n"
        '  File "app/config_loader.py", line 42, in parse_config\n'
        "    timeout = int(data['timeout_ms']) / 1000\n"
        "KeyError: 'timeout_ms'\n"
        "```"
    )
    with ResourceMonitor() as mon:
        res = chat_once(
            model,
            [{"role": "user", "content": prompt}],
            num_ctx=num_ctx,
            num_predict=512,
            think=False,
            fmt=schema,
            timeout=180,
        )
    content = (res["message"].get("content") or "").strip()
    valid = False
    parsed = None
    err = None
    try:
        parsed = json.loads(content)
        valid = (
            set(parsed.keys()) == set(schema["required"])
            and "config_loader.py" in parsed["root_cause_file"]
            and parsed["exception_type"] == "KeyError"
            and parsed["line_number"] == 42
            and parsed["severity"] in {"low", "medium", "high", "critical"}
            and isinstance(parsed["fix_steps"], list)
            and len(parsed["fix_steps"]) >= 2
        )
    except Exception as exc:
        err = str(exc)
    return {
        "name": "structured_output",
        "passed": valid,
        "parsed": parsed,
        "error": err,
        "prompt_eval_count": res["prompt_eval_count"],
        "prompt_tps": res["prompt_tps"],
        "eval_count": res["eval_count"],
        "eval_tps": res["eval_tps"],
        "wall_s": res["wall_s"],
        "resources": mon.summary(),
    }


def test_tool_calling_agent(model: str, num_ctx: int) -> dict[str, Any]:
    tools = [
        {
            "type": "function",
            "function": {
                "name": "list_files",
                "description": "List files in the project sandbox directory.",
                "parameters": {"type": "object", "properties": {}, "required": []},
            },
        },
        {
            "type": "function",
            "function": {
                "name": "read_file",
                "description": "Read a UTF-8 text file in the project sandbox.",
                "parameters": {
                    "type": "object",
                    "properties": {"path": {"type": "string", "description": "Relative file path"}},
                    "required": ["path"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "write_file",
                "description": "Overwrite a UTF-8 text file in the project sandbox.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "path": {"type": "string"},
                        "content": {"type": "string"},
                    },
                    "required": ["path", "content"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "run_tests",
                "description": "Run the project unit tests and return exit code and output.",
                "parameters": {"type": "object", "properties": {}, "required": []},
            },
        },
    ]

    with tempfile.TemporaryDirectory(prefix="salieri_agent_") as tmp:
        root = Path(tmp).resolve()
        (root / "stats_util.py").write_text(
            "def median(nums: list[float]) -> float:\n"
            "    if not nums:\n"
            "        raise ValueError('empty')\n"
            "    s = sorted(nums)\n"
            "    mid = len(s) // 2\n"
            "    if len(s) % 2 == 0:\n"
            "        return s[mid]\n"
            "    return float(s[mid])\n",
            encoding="utf-8",
        )
        (root / "test_stats_util.py").write_text(
            "import unittest\n"
            "from stats_util import median\n"
            "class T(unittest.TestCase):\n"
            "    def test_odd(self): self.assertEqual(median([3, 1, 2]), 2.0)\n"
            "    def test_even(self): self.assertEqual(median([4, 1, 3, 2]), 2.5)\n"
            "    def test_empty(self):\n"
            "        with self.assertRaises(ValueError): median([])\n",
            encoding="utf-8",
        )

        def safe_resolve(rel: str) -> Path:
            p = (root / rel).resolve()
            if not str(p).startswith(str(root)):
                raise ValueError("Path escapes sandbox")
            return p

        def exec_tool(name: str, args: dict[str, Any]) -> str:
            if name == "list_files":
                return json.dumps(sorted(str(p.relative_to(root)) for p in root.rglob("*") if p.is_file() and "__pycache__" not in p.parts))
            if name == "read_file":
                p = safe_resolve(args["path"])
                return p.read_text(encoding="utf-8")
            if name == "write_file":
                p = safe_resolve(args["path"])
                p.write_text(args["content"], encoding="utf-8")
                return f"Wrote {len(args['content'])} bytes to {args['path']}"
            if name == "run_tests":
                proc = subprocess.run(
                    [sys.executable, "-m", "unittest", "test_stats_util.py", "-v"],
                    cwd=str(root),
                    capture_output=True,
                    text=True,
                    timeout=15,
                )
                return f"exit_code={proc.returncode}\n{(proc.stdout + proc.stderr).strip()}"
            return f"Unknown tool: {name}"

        messages: list[dict[str, Any]] = [
            {
                "role": "system",
                "content": "You are a concise coding agent. Use the provided tools to inspect the repo, fix the bug, and verify with run_tests.",
            },
            {
                "role": "user",
                "content": "One of the unit tests in this sandbox is failing. Find the bug, fix stats_util.py, run the tests to verify they pass, and summarize the fix.",
            },
        ]

        trace: list[dict[str, Any]] = []
        tool_call_count = 0
        raw_xml_leak = False
        tests_passed = False
        total_eval_tps: list[float] = []
        t_start = time.perf_counter()

        with ResourceMonitor() as mon:
            for turn in range(1, 9):
                res = chat_once(model, messages, num_ctx=num_ctx, num_predict=1024, think=True, tools=tools, timeout=240)
                msg = res["message"]
                messages.append(msg)
                if res["eval_tps"]:
                    total_eval_tps.append(res["eval_tps"])
                content = msg.get("content") or ""
                if "<tool_call>" in content:
                    raw_xml_leak = True
                tcalls = msg.get("tool_calls") or []
                trace.append(
                    {
                        "turn": turn,
                        "tool_calls": [tc.get("function", {}).get("name") for tc in tcalls],
                        "eval_count": res["eval_count"],
                        "eval_tps": res["eval_tps"],
                        "wall_s": res["wall_s"],
                    }
                )
                if not tcalls:
                    break
                for tc in tcalls:
                    fn = tc.get("function") or {}
                    name = fn.get("name", "")
                    args = fn.get("arguments") or {}
                    if isinstance(args, str):
                        args = json.loads(args)
                    tool_call_count += 1
                    try:
                        out = exec_tool(name, args)
                    except Exception as exc:
                        out = f"ERROR: {exc}"
                    if name == "run_tests" and "exit_code=0" in out:
                        tests_passed = True
                    messages.append({"role": "tool", "name": name, "content": out})

        # Independent final verification inside sandbox
        final_proc = subprocess.run(
            [sys.executable, "-m", "unittest", "test_stats_util.py", "-v"],
            cwd=str(root),
            capture_output=True,
            text=True,
            timeout=15,
        )
        final_ok = final_proc.returncode == 0
        wall_s = round(time.perf_counter() - t_start, 3)

    return {
        "name": "tool_calling_agent",
        "passed": final_ok and tool_call_count >= 2 and not raw_xml_leak,
        "sandbox_tests_passed": final_ok,
        "agent_ran_passing_tests": tests_passed,
        "tool_call_count": tool_call_count,
        "raw_xml_leak": raw_xml_leak,
        "turns": len(trace),
        "avg_eval_tps": round(sum(total_eval_tps) / len(total_eval_tps), 2) if total_eval_tps else None,
        "wall_s": wall_s,
        "trace": trace,
        "final_test_output": (final_proc.stdout + final_proc.stderr).strip()[-1000:],
        "resources": mon.summary(),
    }


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True)
    p.add_argument("--num-ctx", type=int, required=True)
    p.add_argument("--output", required=True)
    args = p.parse_args()

    out_path = Path(args.output)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    ps = get_ps_entry(args.model)
    print(f"Running coding suite on {args.model} (num_ctx={args.num_ctx}) | ps={ps}")

    suite = [
        test_codegen_lru_ttl,
        test_codegen_intervals,
        test_debug_rate_limiter,
        test_multifile_reasoning,
        test_structured_output,
        test_tool_calling_agent,
    ]
    results: list[dict[str, Any]] = []
    for fn in suite:
        print(f"-> {fn.__name__} ...")
        try:
            r = fn(args.model, args.num_ctx)
        except Exception as exc:
            r = {"name": fn.__name__, "passed": False, "error": str(exc)}
        print(
            f"   {'PASS' if r.get('passed') else 'FAIL'} | "
            f"eval_tps={r.get('eval_tps', r.get('avg_eval_tps'))} | wall={r.get('wall_s')}s | "
            f"peakVRAM={r.get('resources', {}).get('peak_vram_used_mib')}MiB"
        )
        results.append(r)

    passed = sum(1 for r in results if r.get("passed"))
    payload = {
        "model": args.model,
        "num_ctx": args.num_ctx,
        "ollama_ps": get_ps_entry(args.model),
        "passed": passed,
        "total": len(results),
        "results": results,
    }
    out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"SUITE DONE: {passed}/{len(results)} passed -> {out_path}")


if __name__ == "__main__":
    main()
