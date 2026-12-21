# ALIE Benchmarks Index

Unified index for hardware sweeps, model setup references, and synthetic Edge benchmarks.

> Always distinguish **physical GPU measurements** from **CPU-only / mocked synthetic benchmarks**. Never extrapolate synthetic token-count reductions directly to live OpenCode payloads without native `prompt_eval_count` verification.

---

## 1. Checked-In Hardware Evidence

| Artifact | Target | Summary |
|---|---|---|
| [`LOCAL_MODEL_BENCHMARK.md`](../LOCAL_MODEL_BENCHMARK.md) | GTX 1650 (4 GB VRAM, Win11) | Full `Qwen3.5-4B-Salieri` (`Q4_K_M`) benchmark report: `LLAMA_ARG_FIT_TARGET=256` unlocks **100% GPU (`34/34` layers, ~38–40 t/s)** vs default `fit=1024` (`65%`, ~15 t/s). |
| [`gtx1650_sweep/sweep_results.md`](./gtx1650_sweep/sweep_results.md) | GTX 1650 (4 GB VRAM) | Context/input/output sweep matrix (`8K`, `16K`, `32K`) with TTFT, prefill/decode t/s, VRAM, RAM, and peak temp. Raw rows in [`gtx1650_sweep/`](./gtx1650_sweep/). |
| [`qwen35-salieri-bench/CONFIG_REFERENCE.md`](../qwen35-salieri-bench/CONFIG_REFERENCE.md) | GTX 1650 / Ollama | Tuned `OLLAMA_*` and `LLAMA_ARG_FIT_*` env vars, profile comparison (`8k-q8`, `16k-q8`, `32k-q4`), and the Ollama Desktop auto-start warning. |

---

## 2. Reproducible Benchmark Commands

### Context Sweep (Direct Ollama — Stop Edge First)
```powershell
.\.venv\Scripts\python.exe scripts\edge\sweep_context.py `
  --model qwen3.5-4b-salieri:q4_k_m `
  --matrix '16384:4096:512,16384:12288:1024' `
  --restore-ctx 16384 `
  --out-dir benchmarks/rtx3060_sweep   # created on run; not pre-checked-in
```
See [REMOTE_WORKSTATION.md](../docs/alie_edge/REMOTE_WORKSTATION.md#6-tune-the-rtx-3060-12-gib-vram) for tokenizer calibration (`--tokens-per-line`, `--prompt-overhead-tokens`) and safety rules.

### Synthetic / CPU-Only Edge Benchmarks
```powershell
# Strict six-tool + compact description token reduction estimate (no GPU/network)
.\.venv\Scripts\python.exe -m alie.edge.benchmark --strict-synthetic --runs 100

# Mocked ASGI proxy overhead benchmark (no TCP/GPU)
.\.venv\Scripts\python.exe -m alie.edge.benchmark --mock --runs 50

# Synthetic parallel research early-cutoff benchmark (no internet)
.\.venv\Scripts\python.exe -m alie.edge.research_benchmark --cutoff-synthetic --runs 5
```
CPU-only results and methodology are recorded in [docs/alie_edge/PERFORMANCE_RUNTIME.md](../docs/alie_edge/PERFORMANCE_RUNTIME.md#cpu-only-engineering-evidence) and [docs/alie_edge/RUNTIME_EFFICIENCY.md](../docs/alie_edge/RUNTIME_EFFICIENCY.md).

---

## 3. Legacy Core Note
The historical stub [docs/BENCHMARKS.md](../docs/BENCHMARKS.md) references pre-Edge managed-core benchmark modules (`phase3_bench.py`, `phase4_bench.py`, `phase5_compare.py`). For active Edge workloads, use the artifacts and commands above.
