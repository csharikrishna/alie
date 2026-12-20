# Performance runtime and cache profile (experimental hardware acceptance)

Prefer the [same-machine split rehearsal](SAME_MACHINE_REHEARSAL.md) before physical migration. It exercises real SSE, strict model/output caps, native context, scoped cache, cancellation and a real read-only OpenCode session on isolated ports.

## Architecture
OpenCode on the laptop retains file tools, approval gates and repository authority. The
desktop Edge owns one admitted inference request, scoped FTS memory, deterministic
routing and bounded public research. Keep inference loopback-only. No extra GPU
embedding/reranking model, background model warmup, model swapping, answer caching,
or remote copy of the laptop workspace is required. Direct Ollama rollback remains
unchanged. No reserve is lowered to squeeze in a model.

### What this changes

* **Native runtime selection:** Ollama remains the default. A single-slot llama.cpp
  server is supported explicitly via `--backend llamacpp --model <exact-id>`.
  Edge probes `/health`, `/v1/models` and `/props`: exact single model, native
  `default_generation_settings.n_ctx`, and `total_slots=1`. It refuses admission
  when native context is missing/insufficient, rather than loading another model.
  Successful admission metadata is cached for 10 seconds; authenticated readiness
  refreshes immediately. Stop Edge before changing server options/model. This is
  not a router/multi-model adapter. No Ollama context healing on this path.
* **Reasoning:** `--reasoning-profile qwen4` exposes `off/low/high/xhigh` and
  translates internal `none` to `off`. Other values are rejected; legacy
  profiles retain their existing behavior. Reasoning-only recovery is skipped
  under soft pressure or if the follow-up cannot fit, and strips conflicting
  output caps. Verify the chosen model template/runtime actually supports native
  reasoning and tool calls. Never assume an arbitrary OpenAI-compatible API is
  semantically compatible.
* **Web-RAG:** `--fast-research` allows early discovery completion only after
  configured broad providers finish and enough query-overlapping, distinct URLs
  across at least two hosts exist, plus a short settle interval. The existing
  bounded executor, deadlines, DNS-pinned public fetches and breaker remain.
  A scoped TTL/LRU cache (64 entries default) makes identical public queries in
  the same project/session network-free during soft pressure. New evidence is
  fetched only on normal-pressure automatic turns. Fresh/current queries expire
  after 60 s; other evidence after 300 s by default. No cross-session reuse,
  stale-on-error, or caching arbitrary completions. Visible native tool mode
  keeps its existing explicit-approval semantics. The cutoff is a heuristic,
  not a source-quality guarantee: disable it for exhaustive research.
* **Observability:** `/metrics` records true first upstream content/reasoning/tool
  delta latency rather than role-only SSE frames. Native cached-token count and
  timings are exposed only when the backend supplies them. Research stats expose
  scoped cache-only hits/misses and expired entries. Auto mode still emits the
  existing ALIE research trace into OpenCode's Thinking view where supported;
  the authenticated dashboard/activity endpoints remain available on the host.
  No raw prompts/reasoning/tool content is logged in the metrics.

## Choosing a 35B candidate

Qwen4-35B-A3B is a sparse MoE, not a 3.8B-size model. Its released architecture
also has ~20.5B PLE parameters. Active parameters describe computation, not all
storage. Quantized GGUF files can remain much larger than 12 GiB VRAM. On Windows
with 16 GiB installed RAM and other apps open, the combined **available** memory
is much smaller than 28 GiB. SSD-mapped expert/PLE paging can make some builds
launch but may cripple interactive prefill and decode. Never equate a successful
load with a usable agent.

Use a known good smaller 9B–14B candidate as a control, then compare the exact
35B quantization and runtime build you select. Investigate native Qwen4 support,
separate PLE file, mmap, quantizer license, tool template, quality and PLE
implementation before downloading. Strata and experimental low-RAM formats are
challenger candidates, not certified Edge backends. Some require nonstandard
server APIs; add an adapter only after verifying native context and tool contracts.

First measure available RAM (Task Manager), free VRAM (`nvidia-smi`) **before**
loading the model; read the exact sizes of the selected files and KV estimate from
runtime documentation/startup diagnostics. Example (numbers illustrative only):

```powershell
python -m alie.edge.performance --model D:\models\candidate.gguf --ple D:\models\candidate-ple.gguf --available-vram-mib 11000 --available-ram-mib 10000 --kv-mib 768 --context 16384
```

Omit `--ple` when it is contained in the main GGUF. `--cpu-only-mib` may
describe main-model CPU-only tensors. The planner accounts for entire separate
PLE on host, 1 GiB VRAM reserve, 3 GiB RAM reserve, explicit KV, runtime buffers
on each side and a bounded host prefix cache. Exit 2 means resident fit was not
established; even exit 0 is only an optimistic split candidate, not a fit
guarantee. No actual allocation is attempted. Measure process private bytes,
working set, GPU allocation and page faults under load.

## Starting llama.cpp on the RTX host

Use a CUDA build supporting the exact GGUF/architecture. Inspect
`llama-server.exe --help` for pinned build options. Start at 8K or 16K, no
vision projector unless needed, one slot, Flash Attention when supported, Q8_0
KV when supported, moderate batch sizes, and a bounded RAM cache. Example for a
GGUF known to support these flags (not a universal 35B launcher):

```powershell
llama-server.exe -m "D:\models\candidate.gguf" --alias candidate --host 127.0.0.1 --port 8080 --ctx-size 16384 --parallel 1 --flash-attn on --cache-type-k q8_0 --cache-type-v q8_0 --fit on --fit-target 1024 --fit-ctx 16384 --batch-size 512 --ubatch-size 128 --cache-ram 256 --ctx-checkpoints 4 --jinja
```

Do not assume `--ple` or experimental expert-cache flags exist in your build;
follow the quantizer and runtime's exact instructions. Verify logs after load:
no unexpected context reduction, margin preserved, KV type supported, temperature
normal; use smaller model/context if paging or pressure occurs. Compare
`--cache-ram 0` against 256 MiB and measure native cached tokens; retaining a
stable prefix and native slot cache can reduce warm prefill, not cold model
load or decode cost. Do not enable unbounded RAM cache or persist private KV
snapshots. Avoid reasoning `xhigh` by default; test higher effort explicitly.

Generate the usual paired private workstation profile, replacing the host IP
with your own Tailscale IP. Set the gateway key in the process as described in
[REMOTE_WORKSTATION.md](REMOTE_WORKSTATION.md). No change on the laptop except
copying the generated profile and launcher.

```powershell
python -m alie.edge.setup --workspace . --state-dir "$HOME\.alie\perf" --bind-host 100.64.0.10 --auth --online --parallel-search --backend llamacpp --upstream http://127.0.0.1:8080/v1 --model candidate --context 16384 --output 1024 --fast-research --reasoning-profile qwen4
.\scripts\edge\Start-ALIE-Host.ps1 -Config "<generated edge.yaml>" -UpstreamPort 8080
```

Use `--reasoning-profile legacy` for existing non-Qwen4 templates. For Ollama
simply omit backend, upstream and reasoning-profile options, and keep the
previous context-checked Modelfile. Bind only Tailscale/private LAN IP; scope the
firewall to the intended client, never publish 8080/11434 or Edge on the public
internet. Tailscale is preferred over unencrypted LAN HTTP.

## Evidence required before switching the daily driver

1. Run the same exact model/quant/runtime build at 8K/16K/32K; try 64K only if
   steady headroom and useful prompt lengths are demonstrated. Record cold and
   warm separately. For Ollama use `scripts/edge/sweep_context.py` (native token
   counts and thermal guards) with locally configured profile aliases. For
   llama.cpp use its native logs/bench plus paired host benchmark below.
2. Keep the model resident, no other inference clients. Compare direct vs Edge
   on the same prompt and same runtime; the benchmark warms both paths before
   reporting. Run without tools and with `--tools` separately.

   ```powershell
   python -m alie.edge.benchmark --model candidate --direct http://127.0.0.1:8080/v1 --runs 5 --tools
   ```

   Capture native prompt/completion/cached tokens and timing only when provided.
   Note actual temperature, VRAM and available RAM throughout; host test fixtures
   do not measure GPU throughput. Baseline cold TTFT independently after restarting
   the runtime once per configuration (never reload automatically from Edge).
3. Run enough real OpenCode coding turns (read/edit/write/bash with approval,
   diffs, multi-turn compaction) to test actual schema and template, not just
   text completion. Record p50/p95 TTFT, decode tokens/s, tool success rate,
   context overflow rate, cancellation and peak temp/VRAM/RAM. Check no paging
   spiral/CPU spill unless measured acceptable. Test 35B vs smaller control.
4. Compare cold live RAG, same-session fresh cache, distinct project/session,
   and soft pressure bypass. Check attribution, source usefulness, evidence
   freshness, refusal of private paths/secrets, and no extra research for file
   editing. Run offline `python -m alie.edge.research_benchmark --help` for
   synthetic retrieval checks. For actual upstream tests, network provider
   availability differs; no paid API is required.
5. For repo retrieval, keep native grep/glob/read on the thin laptop. Existing
   ALIE knowledge/index tooling can be used on a trusted machine that holds
   the repository, but don't install Python/embeddings on the laptop by default
   or silently transfer source code to public search. No second GPU model and
   no new heavyweight vector DB. Explicitly scope memory to the project.

## References (upstream, verify against selected build)

- [llama.cpp server options and native /props](https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md)
- [Qwen4-35B-A3B model card](https://huggingface.co/Qwen/Qwen4-35B-A3B)
- [Hugging Face Qwen4 architecture overview](https://huggingface.co/blog/qwen4)
- [GSQ-RCO quantization experiment](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF)
- [Strata Qwen4 runner notes](https://github.com/Niko1221/Strata/blob/main/docs/QWEN4_35B.md)

## CPU-only engineering evidence

The following measurements are from the development container, not the GTX 1650
or RTX 3060. The synthetic broad search returns five different sources at 30 ms
and has a 500 ms empty fallback; early cutoff waits 120 ms after qualifying
evidence. This fixture demonstrates the mechanism, not real internet latency or
retrieval recall.

| Test | Baseline | Optimized |
|---|---:|---:|
| Synthetic broad search (5 runs, identical sources) | 502.72 ms median | 151.27 ms median (-69.9%) |
| Same-session cache-only lookup after discovery | network would be required on miss | 0.020 ms median |
| Existing synthetic 11-tool schema (estimated, not native tokenization) | 4,534 tokens | 798 tokens with strict + compact |
| Existing mock ASGI benchmark (50 pairs, no TCP or GPU) | 0.265 ms direct | 1.678 ms Edge median; 100/100 correct |

Reproduce with `python -m alie.edge.research_benchmark --cutoff-synthetic --runs 5`,
`python -m alie.edge.benchmark --strict-synthetic --runs 100`, and
`python -m alie.edge.benchmark --mock --runs 50`. Actual search coverage,
TTFT and model quality remain hardware/live-provider acceptance items.

The legacy managed release manifest is intentionally not recertified: the
external `upstream-core.zip` is not in this checkout. This PR changes the
external-inference Edge path, not the archived managed release.
