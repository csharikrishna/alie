# Edge runtime efficiency and GTX 1650 validation

This draft builds on main at `9ca5b7e` (including PR #4). It changes Edge
and test infrastructure only; no managed archive recertification, GPU reserve
reduction, new model weights, paid API, or OpenCode fork. The absent historical
`upstream-core.zip` prevents rebuilding the managed release manifest; do not
treat this branch as a managed-runtime release.

## Six-tool profile, without changing approval authority

Start the verified Ollama profile. Generate a **new** workstation state:
 
```powershell
python -m alie.edge.setup --workspace "C:\Users\cshar\Documents\Test_ALIE" --model "qwen3.5-4b-salieri:q4_k_m" --context 16384 --output 1024 --online --web-mode auto --parallel-search --memory --lean-agent --compact-tools --strict-core-tools --check-ollama-ctx --state-dir "$HOME\.alie\research-v2"
```

Follow the printed two terminal launch commands and browser panel instructions.
Strict mode limits the upstream tool offers to read, glob, grep, edit, write,
bash (and alie_web_search only in enabled visible mode). Retained schemas,
messages, parameter validation, client approval requests and existing project
permissions remain intact. Unknown offered tool definitions are omitted;
explicit named choices for omitted tools are rejected, not silently changed.
Strict mode is opt-in: it can remove intentionally installed specialized tool
offers. It is not a tool-execution sandbox; the client still owns execution.

In `/status` or `/metrics`, inspect `last_context.original_tool_costs`,
`tool_costs`, `system_message_costs`, `removed_tools` and native prompt usage.
This reports protocol identifiers and byte-based token estimates, not raw
system text. Existing project/global config and plugin merges must still be
audited in OpenCode. The typed disabled search MCP entry prevents the old
missing-type warning without activating a search MCP process. Any other
configured MCP servers may still initialize; disable them in their owning
config. A local OpenCode capture is necessary to identify the actual eleven
tools and source of all system-message tokens. No blind system truncation.

```powershell
python -m alie.edge.benchmark --strict-synthetic --runs 1000
```

Synthetic fixture: 11 supplied tools, five intentionally unused. Estimated
prompt 4,534 → 2,821 with descriptions only → 798 with strict + compaction
(82.4% reduction vs raw, 71.7% reduction vs compact-only); no real model or
network. Do not extrapolate these numbers directly to the observed 9,759-token
OpenCode prompt. Compare native cold prefill and warm cache on the same GPU,
same workspace, unchanged AGENTS.md, fresh sessions and paired tasks. Distinguish
research trace latency from first model delta; a synthetic trace is not TTFT.

## Context and reasoning

`--check-ollama-ctx` verifies explicitly configured Modelfile num_ctx through
local `/api/tags` and `/api/show`, without loading a model. Missing or too-low
context stops profile creation. For generic OpenAI-compatible servers omit
the Ollama-specific check. `--fix-ollama-ctx` is deliberately opt-in: it creates
and verifies a separate context alias from an installed model; does not replace
the current model tag or change the upstream address. Stop other clients and
avoid concurrent model administration while doing so. Verify alias model
identity, template, tool calls and actual `/api/ps` before using it. If the
alias exists, select and verify it explicitly; no overwrite is attempted.

PowerShell launcher accepts `-Model`, optional `-ContextWindow` and
`-FixOllamaCtx`; if a distinct alias is created it stops and requests updated
OpenCode configuration. Existing `-EnableMemory -MemoryDb` flags already
work. `auto_heal_context: false` is default; optional active heal now occurs
only inside normal-pressure admission with max_concurrent=1. Context mismatch
fails 503 rather than forcing repeated OpenCode compaction. Cold model loading
and actual runtime context remain separately verified by /api/ps.

`--web-reasoning-effort none` is an optional experiment only after the
upstream confirms support. The setting applies to factual auto WEB turns
with usable evidence, never coding/edit/tool continuations or explicit
client reasoning settings. Leave unset for models that reject the field.
`--no-research-thinking-trace` disables synthetic Thinking output while
the activity panel remains independent. For diagnosis keep the trace enabled.

## Research & health

Wikipedia search hits fetch a small MediaWiki plaintext extract under the
same pinned public HTTPS, shared deadline, size and no-redirect constraints.
If extraction fails, retain the existing snippet. Google News redirects are
reported as redirect_blocked and count toward the existing per-provider
breaker; no redirect is followed. Dashboard shows latest sampled pressure
reason and all reasons in governor data. No threshold reductions.

For scope verification confirm the provider header `x-alie-project-id`
matches the locked generated YAML and the actual OpenCode request includes
`x-opencode-session-id`. Query /v1/research/activity with the same project
header and `x-alie-session-id` set to the current chat ID; a second ID must
not return the first session's activity. Do not log auth keys or raw prompts.

## Windows regression

Test-only temporary LOCALAPPDATA per Windows module (descendants inherit it);
the production shared resource lock is unchanged. CI attempts parallel modules,
bounded default max four. Use `python -m alie.test_runner -j 1` for a low free
RAM laptop or as a diagnostic control. Compare the user's pre-existing
unstaged test_runner.py and ci.yml edits before applying this branch; preserve
local changes. Windows CI and physical parallel testing remain merge gates.

Do not claim acceptance until native prompt, tool-call, approval, RAM/VRAM,
temperature, cold TTFT, live research, cancellation, and rollback are
measured. Pause high-temperature loops; never lower critical thresholds
merely to pass tests.
