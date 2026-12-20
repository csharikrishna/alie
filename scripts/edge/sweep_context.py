"""Reusable Ollama context / input / output token sweep benchmark.

Works on GTX 1650, RTX 3060, or any local Ollama host without modifying
or overwriting any model tag. Uses Ollama's native POST /api/chat endpoint
so options.num_ctx and options.num_predict are honored and exact llama.cpp
timings (prompt_eval_duration, eval_duration, load_duration) are recorded.
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import httpx


@dataclass
class SweepRow:
    ctx: int
    target_in: int
    target_out: int
    think: bool
    status: str
    load_ms: float = 0.0
    prompt_tokens: int = 0
    prefill_ms: float = 0.0
    prefill_tps: float = 0.0
    completion_tokens: int = 0
    decode_ms: float = 0.0
    decode_tps: float = 0.0
    total_ms: float = 0.0
    loaded_ctx: int = 0
    gpu_offload_pct: float = 0.0
    vram_used_mib: float = 0.0
    vram_free_mib: float = 0.0
    ram_free_mib: float = 0.0
    gpu_temp_c: float = 0.0
    error: str = ""


def _probe_gpu() -> tuple[float, float, float]:
    """Return (vram_used_mib, vram_free_mib, gpu_temp_c) via nvidia-smi."""
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=memory.used,memory.free,temperature.gpu",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=5,
        ).strip()
        parts = [p.strip() for p in out.splitlines()[0].split(",")]
        return float(parts[0]), float(parts[1]), float(parts[2])
    except Exception:
        return 0.0, 0.0, 0.0


def _probe_ram_free_mib() -> float:
    if sys.platform == "win32":
        try:
            out = subprocess.check_output(
                [
                    "powershell",
                    "-NoProfile",
                    "-Command",
                    "(Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory",
                ],
                text=True,
                timeout=5,
            ).strip()
            return round(float(out) / 1024.0, 1)
        except Exception:
            return 0.0
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("MemAvailable:"):
                return round(float(line.split()[1]) / 1024.0, 1)
    except Exception:
        pass
    return 0.0


def _build_prompt(target_in: int, target_out: int, *, tokens_per_line: float = 28.0, overhead_tokens: int = 65) -> str:
    """Build a deterministic prompt close to target_in tokens."""
    # Calibrated from the checked-in Qwen3.5 GTX 1650 native prompt counts.
    filler_unit = (
        "def record_metric(name, value, unit='ms'): "
        "return {'name': name, 'value': value, 'unit': unit}\n"
    )
    header = (
        f"You are benchmarking throughput. Write a detailed, numbered technical checklist "
        f"covering Python backend architecture, memory safety, caching, observability, and testing. "
        f"Keep writing distinct numbered items until you have generated roughly {target_out} tokens. "
        f"Reference code context follows:\n\n"
    )
    target_filler_tokens = max(0, target_in - overhead_tokens)
    repeats = max(0, int(target_filler_tokens // tokens_per_line))
    return header + (filler_unit * repeats)


def _loaded_model_info(client: httpx.Client, root: str, model: str) -> tuple[int, float]:
    try:
        r = client.get(f"{root}/api/ps", timeout=5)
        r.raise_for_status()
        for entry in r.json().get("models", []):
            if entry.get("name") == model or entry.get("model") == model:
                size = float(entry.get("size") or 0)
                vram = float(entry.get("size_vram") or 0)
                offload = round((vram / size) * 100.0, 1) if size > 0 else 0.0
                return int(entry.get("context_length") or 0), offload
    except Exception:
        pass
    return 0, 0.0


def _wait_cooldown(
    soft_pause_c: float, critical_stop_c: float, max_wait_s: int = 60
) -> tuple[bool, float]:
    _, _, temp = _probe_gpu()
    if not 0 < temp < critical_stop_c:
        return False, temp
    waited = 0
    while temp >= soft_pause_c and waited < max_wait_s:
        print(f"  [thermal pause] GPU {temp:.1f}C >= {soft_pause_c:.1f}C, waiting 5s...", flush=True)
        time.sleep(5)
        waited += 5
        _, _, temp = _probe_gpu()
        if not 0 < temp < critical_stop_c:
            return False, temp
    return 0 < temp < soft_pause_c, temp


def _write_reports(rows: list[SweepRow], out_dir: Path, model: str) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    csv_path = out_dir / "sweep_results.csv"
    md_path = out_dir / "sweep_results.md"
    fields = list(SweepRow.__dataclass_fields__.keys())
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow(asdict(row))

    lines = [
        f"# Context / Input / Output Sweep — `{model}`",
        "",
        "| ctx | target_in | target_out | think | status | prompt_tok | prefill_ms | prefill_tps | comp_tok | decode_ms | decode_tps | total_s | load_s | loaded_ctx | gpu_% | vram_used | vram_free | ram_free | temp_C |",
        "| ---: | ---: | ---: | :---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for r in rows:
        lines.append(
            f"| {r.ctx} | {r.target_in} | {r.target_out} | {'yes' if r.think else 'no'} | {r.status} | "
            f"{r.prompt_tokens} | {r.prefill_ms:.0f} | {r.prefill_tps:.1f} | "
            f"{r.completion_tokens} | {r.decode_ms:.0f} | {r.decode_tps:.1f} | "
            f"{r.total_ms / 1000:.2f} | {r.load_ms / 1000:.2f} | {r.loaded_ctx} | "
            f"{r.gpu_offload_pct:.1f} | {r.vram_used_mib:.0f} | {r.vram_free_mib:.0f} | "
            f"{r.ram_free_mib:.0f} | {r.gpu_temp_c:.1f} |"
        )
    if any(r.error for r in rows):
        lines.extend(["", "## Errors", ""])
        for r in rows:
            if r.error:
                lines.append(f"- `ctx={r.ctx}, in={r.target_in}, out={r.target_out}`: {r.error}")
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\nSaved:\n  CSV: {csv_path}\n  MD : {md_path}", flush=True)


def parse_matrix(spec: str) -> list[tuple[int, int, int]]:
    """Parse comma-separated 'ctx:in:out' tuples."""
    combos: list[tuple[int, int, int]] = []
    for item in spec.split(","):
        item = item.strip()
        if not item:
            continue
        parts = [int(p.strip()) for p in item.split(":")]
        if len(parts) != 3:
            raise ValueError(f"Invalid combo '{item}', expected ctx:in:out")
        if any(part <= 0 for part in parts):
            raise ValueError("Matrix values must be positive")
        combos.append((parts[0], parts[1], parts[2]))
    if not combos:
        raise ValueError("Matrix must not be empty")
    return combos


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument("--model", default="qwen3.5-4b-salieri:q4_k_m")
    parser.add_argument(
        "--matrix",
        default=(
            "8192:512:128,8192:2048:512,8192:4096:1024,8192:6144:1024,"
            "16384:512:128,16384:2048:512,16384:4096:1024,16384:8192:1024,16384:12288:2048,"
            "32768:2048:512,32768:8192:1024,32768:16384:2048"
        ),
        help="Comma-separated ctx:in:out combinations",
    )
    parser.add_argument("--tokens-per-line", type=float, default=28.0, help="Calibrated filler tokens per repeated line (Qwen3.5 baseline: 28)")
    parser.add_argument("--prompt-overhead-tokens", type=int, default=65, help="Estimated header plus chat-template tokens")
    parser.add_argument("--think", action="store_true", help="Enable model thinking mode")
    parser.add_argument("--soft-pause-c", type=float, default=84.0)
    parser.add_argument("--critical-stop-c", type=float, default=90.0)
    parser.add_argument("--restore-ctx", type=int, default=16384, help="Reload model at this num_ctx afterwards (0 to skip)")
    parser.add_argument("--timeout", type=float, default=300.0)
    parser.add_argument("--out-dir", type=Path, default=Path("benchmarks/sweep_latest"))
    args = parser.parse_args()

    if not 1 <= args.tokens_per_line <= 256 or not 0 <= args.prompt_overhead_tokens <= 4096:
        parser.error("invalid prompt calibration")
    if not 0 < args.soft_pause_c < args.critical_stop_c <= 90:
        parser.error("thermal limits must satisfy 0 < soft < critical <= 90 C")
    combos = parse_matrix(args.matrix)
    root = args.ollama_url.rstrip("/")
    if root != "http://127.0.0.1:11434" and root != "http://localhost:11434":
        parser.error("run the sweep on the local Ollama host (loopback port 11434)")
    rows: list[SweepRow] = []

    print(f"Starting sweep on {args.model} ({len(combos)} combos, think={args.think})", flush=True)
    with httpx.Client(timeout=args.timeout, trust_env=False) as client:
        for idx, (ctx, target_in, target_out) in enumerate(combos, 1):
            if target_in + target_out + 256 > ctx:
                rows.append(SweepRow(ctx, target_in, target_out, args.think, "skipped", error="in+out+margin > ctx"))
                print(f"[{idx}/{len(combos)}] SKIP ctx={ctx} in={target_in} out={target_out}", flush=True)
                continue

            ok, temp = _wait_cooldown(args.soft_pause_c, args.critical_stop_c)
            if not ok:
                rows.append(SweepRow(ctx, target_in, target_out, args.think, "thermal_stop", gpu_temp_c=temp, error=f"GPU {temp:.1f}C unavailable or not below thermal limits"))
                print(f"[{idx}/{len(combos)}] THERMAL STOP at {temp:.1f}C", flush=True)
                break

            prompt = _build_prompt(target_in, target_out, tokens_per_line=args.tokens_per_line, overhead_tokens=args.prompt_overhead_tokens)
            payload: dict[str, Any] = {
                "model": args.model,
                "messages": [{"role": "user", "content": prompt}],
                "stream": False,
                "think": args.think,
                "keep_alive": "15m",
                "options": {
                    "num_ctx": ctx,
                    "num_predict": target_out,
                    "temperature": 0.2,
                },
            }
            print(f"[{idx}/{len(combos)}] RUN  ctx={ctx:<5} in={target_in:<5} out={target_out:<4} (GPU {temp:.1f}C)...", end="", flush=True)
            started = time.perf_counter()
            try:
                resp = client.post(f"{root}/api/chat", json=payload)
                elapsed_ms = round((time.perf_counter() - started) * 1000.0, 1)
                if resp.status_code != 200:
                    err = resp.text[:240].replace("\n", " ")
                    v_used, v_free, g_temp = _probe_gpu()
                    rows.append(SweepRow(ctx, target_in, target_out, args.think, "error", total_ms=elapsed_ms, vram_used_mib=v_used, vram_free_mib=v_free, ram_free_mib=_probe_ram_free_mib(), gpu_temp_c=g_temp, error=f"HTTP {resp.status_code}: {err}"))
                    print(f" ERROR HTTP {resp.status_code}", flush=True)
                    continue
                data = resp.json()
                load_ms = round(float(data.get("load_duration") or 0) / 1e6, 1)
                p_tok = int(data.get("prompt_eval_count") or 0)
                p_ms = round(float(data.get("prompt_eval_duration") or 0) / 1e6, 1)
                p_tps = round((p_tok / (p_ms / 1000.0)), 1) if p_ms > 0 else 0.0
                c_tok = int(data.get("eval_count") or 0)
                d_ms = round(float(data.get("eval_duration") or 0) / 1e6, 1)
                d_tps = round((c_tok / (d_ms / 1000.0)), 1) if d_ms > 0 else 0.0
                total_ms = round(float(data.get("total_duration") or 0) / 1e6, 1) or elapsed_ms
                loaded_ctx, offload = _loaded_model_info(client, root, args.model)
                v_used, v_free, g_temp = _probe_gpu()
                ram_free = _probe_ram_free_mib()
                comparable = (abs(p_tok - target_in) <= max(64, target_in * 0.05)
                              and loaded_ctx == ctx and p_tok + target_out <= ctx)
                row = SweepRow(
                    ctx=ctx,
                    target_in=target_in,
                    target_out=target_out,
                    think=args.think,
                    status="ok" if comparable else "target_mismatch",
                    error="" if comparable else "Measured prompt/context does not match target; recalibrate or check upstream context",
                    load_ms=load_ms,
                    prompt_tokens=p_tok,
                    prefill_ms=p_ms,
                    prefill_tps=p_tps,
                    completion_tokens=c_tok,
                    decode_ms=d_ms,
                    decode_tps=d_tps,
                    total_ms=total_ms,
                    loaded_ctx=loaded_ctx,
                    gpu_offload_pct=offload,
                    vram_used_mib=v_used,
                    vram_free_mib=v_free,
                    ram_free_mib=ram_free,
                    gpu_temp_c=g_temp,
                )
                rows.append(row)
                print(
                    f" {row.status.upper()} | p={p_tok} ({p_tps:.0f} t/s) | c={c_tok} ({d_tps:.1f} t/s) | "
                    f"tot={total_ms/1000:.1f}s | load={load_ms/1000:.1f}s | ctx={loaded_ctx} | "
                    f"gpu={offload:.0f}% | vram={v_used:.0f}/{v_free:.0f} MiB | {g_temp:.1f}C",
                    flush=True,
                )
            except Exception as exc:
                v_used, v_free, g_temp = _probe_gpu()
                rows.append(SweepRow(ctx, target_in, target_out, args.think, "error", vram_used_mib=v_used, vram_free_mib=v_free, ram_free_mib=_probe_ram_free_mib(), gpu_temp_c=g_temp, error=str(exc)[:240]))
                print(f" ERROR: {exc}", flush=True)

        if args.restore_ctx > 0 and rows and rows[-1].status != "thermal_stop" and _wait_cooldown(args.soft_pause_c, args.critical_stop_c)[0]:
            try:
                response = client.post(
                    f"{root}/api/generate",
                    json={"model": args.model, "prompt": "", "keep_alive": "15m", "options": {"num_ctx": args.restore_ctx}},
                    timeout=60,
                )
                response.raise_for_status()
                if _loaded_model_info(client, root, args.model)[0] != args.restore_ctx:
                    raise RuntimeError("Upstream did not report the requested restored context")
                print(f"Restored {args.model} to num_ctx={args.restore_ctx}", flush=True)
            except Exception as exc:
                print(f"Warning: could not restore num_ctx={args.restore_ctx}: {exc}", flush=True)

    _write_reports(rows, args.out_dir, args.model)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
