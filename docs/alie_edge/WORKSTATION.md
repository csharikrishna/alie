# ALIE Edge — adaptive local workstation

> [Live research and OpenCode Web activity panel](LIVE_RESEARCH.md): the next branch adds parallel discovery, optional anonymous Parallel MCP and SearXNG, retrieved source excerpts, and visible research.

## Why use the gateway?

ALIE does not change GPU kernels, accelerate decode, or allocate another model.
It improves the *work* sent to the runtime: fewer avoidable prompt bytes,
optional bounded search/memory, single-flight backpressure, context admission,
and privacy-safe measurements. Direct Ollama is still the control and fallback.

```text
OpenCode Web (native tools + approval rules)
    └── ALIE Edge (one CPU process, localhost)
        ├── context guard + optional tool-description compaction
        ├── admission + pressure-aware deterministic routing
        ├── opt-in public snippets / explicit project SQLite FTS5 memory
        ├── transparent SSE, native usage, dashboard
        └── local OpenAI-compatible endpoint (one resident model)
```

The default gateway is transparent. Tool optimization is opt-in; it only
replaces long top-level descriptions of six known OpenCode function shapes
(read/edit/write/bash/glob/grep). All parameters, required fields, permissions,
history, instructions, tools, tool calls and completion bytes are preserved.
Other tools and unfamiliar schema shapes are left alone. Shorter instructions
can change model behavior; compare tool-call success on real tasks before
making this configuration your default. It is not a way to bypass approvals.
System messages and AGENTS.md are deliberately never trimmed by the gateway. Optionally, the generated OpenCode v1 profile uses `--lean-agent` to replace its own provider base prompt, leaving project instructions and runtime metadata intact. Start a fresh Build chat.

## Plug and use (Windows / OpenCode v1 profile)

From a fresh clone of this branch:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m alie.edge.setup --workspace "C:\Users\cshar\Documents\Test_ALIE" --model "qwen3.5-4b-salieri:q4_k_m" --context 16384 --output 1024 --compact-tools --lean-agent --memory
```

Start the existing Ollama runtime first with its verified 16k-q8 script.
Setup prints two launch commands: run Edge in one terminal (use the venv
Python executable) and set OPENCODE_CONFIG_CONTENT and start OpenCode Web in another.
It creates two files in `~/.alie/workstations/ws-.../`, outside the workspace,
and does not change existing files. Repeat with a different `--state-dir` for
another profile. Omit `--model` only when exactly one model appears in
`GET /v1/models`; this is passive discovery, not model acquisition.

The generated profile is based on the repository's existing OpenCode v1
profiles. OpenCode config merging may retain globally configured plugins,
MCP servers or permissions. Check effective configuration, turn off unrelated
tools/MCP manually, and verify all edit/write/bash actions still require
approval. This is a local single-user setup, not a multi-tenant service.
The current generated profile is not a guarantee of compatibility with
arbitrary OpenCode releases. If installed client rejects the profile, keep
your known-good config and change only its provider URL to Edge.

The dedicated project ID is derived from normalized workspace path, locked to
this gateway. Project memory is enabled only with `--memory`. Memory is not
automatically extracted from chats; explicitly store approved facts via
`POST /v1/memory`. Session IDs are not guessed: generated locked-project profiles accept OpenCode v1.19.6's native `x-opencode-session-id` header, falling back to no reuse if absent. Explicit `x-alie-session-id` takes precedence. A dedicated one-conversation gateway can use
`--session-id` instead; do not share that config across conversations. The project
ID is a scope label, not authorization for untrusted users. Set
`ALIE_EDGE_API_KEY` and pass `--auth` for Bearer protection. The key lives in
the environment, not generated files (set it in both launch terminals).

The default is offline. Add `--online` to enable public search of short,
screened queries (not fully offline and not a general-purpose web browser).
Tool continuations and ordinary coding tasks bypass retrieval. A near-full
request receives only whole evidence records that fit; optional retrieval
is skipped when less than 96 estimated tokens remain. No extra LLM call.

## Observe and compare

Visit `http://127.0.0.1:8000/dashboard` or query `/metrics`, `/status`,
`/routing/stats`. No external assets and no background polling.
The dashboard reports:
- estimated system/history/tool footprint, before/forwarded/remaining estimates;
- saved estimated tokens, tool count and compacted tool count;
- native prompt/completion/total tokens when the upstream emits usage;
- resource-pressure bypasses and routing counters;
- reasoning-only stopped completions (diagnostic, never reveal or repurpose
  hidden reasoning as the final answer).

Response headers `x-alie-route`, `x-alie-pressure-bypass`,
`x-alie-context-remaining-est`, `x-alie-prompt-saved-est` are available
even for streaming requests. `x-alie-reasoning-only-final` is nonstream only;
stream outcomes appear in metrics after completion. Set `default_reasoning_effort`
or `--reasoning-effort` only after verifying your model/server supports that
OpenAI-compatible option; explicit request settings win. No automatic retries,
since a retry can repeat expensive prefill or change tool behavior.

```powershell
# CPU-only repeatable synthetic test (no model/network)
.\.venv\Scripts\python.exe -m alie.edge.benchmark --synthetic --runs 1000

# Warmup + alternating direct/Edge live SSE pairs, no tools
.\.venv\Scripts\python.exe -m alie.edge.benchmark --model "qwen3.5-4b-salieri:q4_k_m" --runs 5

# Same benchmark with synthetic verbose tool schemas
.\.venv\Scripts\python.exe -m alie.edge.benchmark --model "qwen3.5-4b-salieri:q4_k_m" --runs 5 --tools
```

The live test records first content/reasoning/tool token latency, total latency,
native usage if supplied, expected-answer success and [DONE]. It does not
execute tools. Both paths must target the same resident model and context
settings, and background load should be stable. This controls for runtime
differences but does not eliminate prefix-cache or thermal effects; repeat
with fresh chats and cold/warm runs. A failed expected answer is reported
rather than counted as a successful speedup. To compare actual OpenCode
footprint, start new chats with the same prompts and compare native usage from
the live dashboard/HTTP responses; do not send private prompts to telemetry.

### Acceptance on physical hardware

1. GTX 1650: original 16,384 context and 1,024 output; compare fresh-chat native
   usage (previous reported baseline 13,639); no silent truncation.
2. Use a disposable Git workspace: read a file, make an approved one-line edit,
   inspect the diff, run an approved test, reject another command. Compare
   successful tasks and total latency for default and compacted profiles.
3. Confirm 100% GPU placement and VRAM headroom using the runtime's own
   telemetry. Monitor RAM and GPU temperature; optional retrieval may be skipped.
4. Trigger a latest-version question with online mode, then a code change;
   confirm WEB → DIRECT, scoped memory and no accidental extra search.
5. Compare reasoning-only-final count and no-think settings if the server supports
   them. Do not promote a configuration that yields empty final answers more often.
6. Repeat on the higher-VRAM GPU with the exact installed model ID, its actual
   context limit and an appropriate output reserve. Keep one model loaded until
   measured VRAM/RAM budgets justify increasing concurrency. No model size,
   context, throughput or all-GPU claims are made without measurement.
7. Direct rollback: stop Edge and unset OPENCODE_CONFIG_CONTENT (or restore previous
   profile); Ollama and project files are unaffected.

See [known limitations](KNOWN_LIMITATIONS.md). The legacy managed runtime
archive and release manifest are independent of this source-only gateway.


## Source-level context evidence (not native token counts)

Exact upstream OpenCode tag `v1.19.6` (commit
`f4e363c8295fa90a03dddc451882fffe8fbce357`) was inspected:
`packages/opencode/src/session/llm/request.ts` selects the agent prompt
instead of the provider base prompt, appends other system inputs, and sends
`x-opencode-session-id` for every provider. Its config loader applies
`OPENCODE_CONFIG_CONTENT` after project config. The exposed shell tool is
`bash`, including on Windows; the optional compactor preserves detected shell
syntax and skips unrecognized modern shell layouts.

A local reconstruction using the exact default provider prompt and five static
tool descriptions from that tag, reconstructed parameter schemas, tiny user
prompt, excluding dynamic shell/environment/project/MCP/history, had 3,614
estimated tokens before, 2,763 with tool-description compaction, and 782
with the lean agent plus compaction (2,832 estimated tokens saved).
This is a source-component estimate, not a captured full OpenCode request or
GPU inference. Do not subtract it from a native tokenizer count as a guarantee.

## Measured development results

Linux CPU runner; no NVIDIA model or Windows OpenCode process in this environment.

| Check | Result |
| --- | --- |
| Full isolated regression, `python -m alie.test_runner -j 2` | 54 modules; 940 passed, 9 skipped, 0 failed |
| New workstation tests | 14 passed |
| Synthetic six-tool fixture, 1,000 iterations | 2,511 → 798 estimated tokens; saved 1,713 (68.2%); compaction + estimate median 22.98 µs |
| Static OpenCode v1 source component reconstruction | 3,614 → 782 estimated tokens with lean agent and five compacted tools; saved 2,832 (78.4%) |
| 100 alternating in-process mock pairs, 10 warmups | direct mock median 0.157 ms; Edge ASGI median 0.896 ms; Edge p95 1.215 ms; all 200 measured responses correct |

Reproduce CPU results with `python -m alie.edge.benchmark --synthetic --runs 1000`,
`python -m alie.edge.benchmark --mock --runs 100` and
`python -m alie.edge.benchmark --opencode-source <local-v1.19.6-checkout>`.
The mock case uses a simulated upstream and in-process HTTP transports: no TCP,
no GPU, no real generation or model quality evaluation. The 0.739 ms median
difference is local measurement only, not an inference-speed claim. Native
token savings and model correctness must be measured on the target GPU.
Skipped optional capabilities are not certified by this report.
