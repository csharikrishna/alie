#!/usr/bin/env python3
"""Run a clean matrix of Ollama server configs (Flash Attention, KV cache type, context length)
capturing exact llama.cpp/Ollama server logs alongside benchmark_ctx.py telemetry.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

OLLAMA_EXE = r"C:\Users\cshar\AppData\Local\Programs\Ollama\ollama.exe"
OLLAMA_URL = "http://127.0.0.1:11434"


def wait_for_server(timeout_s: int = 30) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(f"{OLLAMA_URL}/api/version", timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:
            time.sleep(0.5)
    return False


def stop_ollama() -> None:
    subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "Stop-Process -Name 'ollama app','ollama','llama-server' -ErrorAction SilentlyContinue | Out-Null"],
        capture_output=True,
    )
    # Wait: NEVER stop external llama-server.exe owned by ALIE-042-light!


def stop_ollama_only() -> None:
    subprocess.run(
        ["powershell", "-NoProfile", "-Command",
         "Stop-Process -Name 'ollama app','ollama' -Force -ErrorAction SilentlyContinue"],
        capture_output=True,
    )
    time.sleep(1.5)


def extract_log_evidence(log_path: Path) -> dict[str, list[str]]:
    patterns = {
        "offload": re.compile(r"offloaded\s+\d+/\d+\s+layers|load_tensors:.*layers|using\s+CUDA|CUDA\d+.*buffer size|CPU.*buffer size|common_memory_breakdown_print", re.I),
        "kv_and_fa": re.compile(r"flash.?attn|cache_type|kv_cache|KV\s+buffer|type_k|type_v|n_ctx\s*=|n_parallel|OLLAMA_KV_CACHE_TYPE|OLLAMA_FLASH_ATTENTION|llama_kv_cache:|llama_memory_recurrent:", re.I),
        "errors": re.compile(r"out of memory|cudaMalloc failed|error loading model|alloc failed|ggml_backend_cuda_buffer_type_alloc_buffer|exceeds the available context", re.I),
        "fit": re.compile(r"cannot meet free memory target|projected to use|ngl_per_device|set_ngl|LLAMA_ARG_FIT|gpu memory|starting llama-server", re.I),
    }
    found: dict[str, list[str]] = {k: [] for k in patterns}
    if not log_path.exists():
        return found
    for line in log_path.read_text(encoding="utf-8", errors="replace").splitlines():
        for k, rx in patterns.items():
            if rx.search(line) and len(found[k]) < 25:
                found[k].append(line.strip()[:300])
    return found


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--model", required=True)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--configs", default="8192:q8_0:1,16384:q8_0:1,32768:q8_0:1,16384:q4_0:1,32768:q4_0:1",
                   help="Comma-separated ctx:kv_type:flash_attn[:fit_target_mib]")
    p.add_argument("--fit-target", default="256",
                   help="Default LLAMA_ARG_FIT_TARGET in MiB (or 'default' to leave unset, or 'off' to disable fit)")
    p.add_argument("--fill-ratio", type=float, default=0.76)
    args = p.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    bench_script = Path(__file__).parent / "benchmark_ctx.py"

    summary = []
    for item in args.configs.split(","):
        parts = item.strip().split(":")
        ctx_s, kv, fa = parts[0], parts[1], parts[2]
        fit_t = parts[3] if len(parts) >= 4 else args.fit_target
        ctx = int(ctx_s)
        fit_suffix = f"_fit{fit_t}" if fit_t else ""
        tag = f"ctx{ctx}_kv{kv}_fa{fa}{fit_suffix}"
        log_path = out_dir / f"server_{tag}.log"
        json_path = out_dir / f"{tag}.json"
        print(f"\n========== {tag} ==========", flush=True)

        stop_ollama_only()
        env = os.environ.copy()
        env.update({
            "OLLAMA_HOST": "127.0.0.1:11434",
            "OLLAMA_NUM_PARALLEL": "1",
            "OLLAMA_MAX_LOADED_MODELS": "1",
            "OLLAMA_MAX_QUEUE": "8",
            "OLLAMA_FLASH_ATTENTION": fa,
            "OLLAMA_KV_CACHE_TYPE": kv,
            "OLLAMA_CONTEXT_LENGTH": str(ctx),
            "OLLAMA_KEEP_ALIVE": "15m",
            "OLLAMA_DEBUG": "1",
            "OLLAMA_NO_CLOUD": "1",
        })
        if fit_t == "off":
            env["LLAMA_ARG_FIT"] = "off"
        elif fit_t and fit_t != "default":
            env["LLAMA_ARG_FIT"] = "on"
            env["LLAMA_ARG_FIT_TARGET"] = str(fit_t)
        with open(log_path, "w", encoding="utf-8") as log_f:
            srv = subprocess.Popen(
                [OLLAMA_EXE, "serve"],
                env=env,
                stdout=log_f,
                stderr=subprocess.STDOUT,
            )
            try:
                if not wait_for_server(35):
                    raise RuntimeError("Ollama server failed to start in 35s")
                cmd = [
                    sys.executable, str(bench_script),
                    "--model", args.model,
                    "--tag", tag,
                    "--num-ctx", str(ctx),
                    "--kv-cache", kv,
                    "--flash-attn", fa,
                    "--fill-ratio", str(args.fill_ratio),
                    "--output", str(json_path),
                ]
                proc = subprocess.run(cmd, text=True)
                # Give logs a moment to flush
                time.sleep(0.5)
                # Unload model cleanly before killing server
                try:
                    req = urllib.request.Request(
                        f"{OLLAMA_URL}/api/generate",
                        data=json.dumps({"model": args.model, "keep_alive": 0}).encode("utf-8"),
                        headers={"Content-Type": "application/json"},
                        method="POST",
                    )
                    urllib.request.urlopen(req, timeout=15).read()
                except Exception:
                    pass
                evidence = extract_log_evidence(log_path)
                if json_path.exists():
                    data = json.loads(json_path.read_text(encoding="utf-8"))
                    data["log_evidence"] = evidence
                    data["bench_exit_code"] = proc.returncode
                    json_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
                    summary.append({
                        "tag": tag,
                        "status": data.get("status"),
                        "ps": data.get("ollama_ps"),
                        "tests": data.get("tests", []),
                    })
            finally:
                srv.terminate()
                try:
                    srv.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    srv.kill()
                    srv.wait(timeout=5)
                stop_ollama_only()

    (out_dir / "matrix_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nMatrix complete -> {out_dir / 'matrix_summary.json'}")


if __name__ == "__main__":
    main()
