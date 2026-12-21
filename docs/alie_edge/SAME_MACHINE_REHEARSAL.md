# Same-machine split workstation rehearsal

**Start here before the RTX 3060 migration.** This is a live acceptance lab on the
existing GTX 1650, not an installer or a production qualification. Use the
verified local Salieri 4B model first. No new model is downloaded, no model
settings are modified, no second inference server is started, and no firewall
rule is needed. This exercises the same strict gateway/client settings used by
the [private RTX host](REMOTE_WORKSTATION.md).

```text
One Windows PC
  OpenCode v1 Web / local coding tools     127.0.0.1:4097
       | authenticated OpenAI SSE, unique project/session
  ALIE Edge (CPU-only, isolated process)   127.0.0.1:8001
       | existing local inference runtime
  Ollama (already running)                 127.0.0.1:11434
       | GTX 1650, existing 16k-q8 Salieri profile
```

Existing daily-driver ports 4096 and 8000 are not used. Use unique alternate
ports if 4097/8001 are occupied. Do not run other inference workloads during the
trial: Edge's single-flight queue cannot govern calls sent directly to the
runtime by other clients. Close unnecessary browser tabs/other IDE processes
if RAM is tight. Do not lower the resource governor thresholds to pass a test.

## 1. Prerequisites

- Use a clean checkout of the review branch. Python 3.11+ with the Edge package
  installed; reuse the existing venv or create a dedicated one. From the repo:

  ```powershell
  python -m venv .venv
  .\.venv\Scripts\python.exe -m pip install -c config/python-constraints.txt -e '.[test,windows]'
  ```

- Existing Ollama server, loopback **only**, with installed exact model ID and
  explicit Modelfile `num_ctx` at least 16384. Keep your verified PowerShell
  Ollama startup profile (q8_0 KV, single parallel request, Flash Attention).
  Do not launch Ollama Desktop on top of it. Use `ollama list` only after the
  independently configured server is running.
- For the Web phase, Git and native OpenCode **v1** executable (the existing
  target is v1.19.6). `Get-Command opencode.exe -ErrorAction SilentlyContinue`
  checks PATH. If installed via an npm cmd/PowerShell shim, locate the actual
  installed native Windows executable and pass `-OpenCodeExe 'C:\...\opencode.exe'`.
  The supervisor deliberately does not invoke arbitrary shell shims. Smoke-only
  runs do not require OpenCode or Git.
- No browser extension, Docker, WSL, paid inference API, Redis, vector DB or
  GPU embedding model. OpenCode may need its own provider adapter dependency
  installed on first use; an empty client cache can make the first launch
  slower. Its normal config/session store is never overwritten.

## 2. Staged commands

### Stage A: prove the live server contract in isolation

Run from the branch's repo root:

```powershell
.\scripts\edge\Start-ALIE-Rehearsal.ps1 -Model 'qwen3.5-4b-salieri:q4_k_m' -SmokeOnly
```

This command creates a unique sandbox under `$HOME\.alie\rehearsals\run-*`,
checks local runtime/listeners/explicit context, starts Edge in a separate
owned process, runs actual inference and API witnesses, then shuts down its
own Edge process. It leaves Ollama and existing applications alone.

The default is **offline research**. No external search is attempted. For a
small paired performance comparison (optional; warm model/slot, same prompt
and capped output, alternating request order):

```powershell
.\scripts\edge\Start-ALIE-Rehearsal.ps1 -Model 'qwen3.5-4b-salieri:q4_k_m' -SmokeOnly -BenchmarkRuns 2
```

A direct comparison is still a shared runtime with possible prompt cache
reuse; these are warm end-to-end samples, not interleaved cold-load
measurements or exact GPU kernel timings.

### Stage B: exercise the online pipeline and real OpenCode client

```powershell
.\scripts\edge\Start-ALIE-Rehearsal.ps1 -Model 'qwen3.5-4b-salieri:q4_k_m' -Online -ParallelSearch
```

This explicitly opts into filtered public internet research, including the
anonymous Parallel search provider. The test sends only a fixed public Python
release question. If all providers return no evidence or the host is critically
constrained, report the failure rather than silently claiming retrieval works.
Repeat once providers/pressure are healthy. The service does not send local
file contents to the public search provider.

After API acceptance the launcher:
1. Makes an isolated local Git baseline in the disposable workspace (no remotes,
   no user Git config, hooks, signing or changes to the checkout).
2. Starts the installed OpenCode v1 Web process with isolated XDG client
   directories and an environment-only ephemeral Edge key. The lean profile
   uses the same strict six tool approvals as the remote client. External
   plugins and project config are disabled using v1 switches; verifies effective
   provider, endpoint, model, permissions, lean agent and disabled MCPs by API.
   These switches are not a sandbox; a different OpenCode version must be
   requalified. Only run the generated trusted test workspace.
3. Runs one real read-only OpenCode agent turn against `calculator.py`. It
   verifies a completed native read, a final answer identifying `add`, no
   unexpected tools or fixture modifications, and an actual session-scoped
   DIRECT request in Edge's structured metrics. **It never responds to an
   approval request.** A timeout/error aborts only the session it created.
4. Displays the Web URL and a temporary Web Basic-auth password in the terminal.
   User is `opencode`. The UI is loopback-only; the gateway key is separate,
   generated per run, and never printed or written to YAML/JSON. Do not paste
   either credential into an agent prompt. Web startup may open a browser
   before the read-only case completes; wait until the password is printed.

Cold OpenCode prompt prefill can be slow on GTX 1650; the read-only witness
waits up to four minutes. Actual OpenCode prompt counts, TTFT and cached-token
counters are reported when supplied by the runtime (not guessed). Automatic
Web-RAG traces are emitted in the Thinking stream; manually verify the UI
renders them. The isolated client does not rely on the normal browser add-on
or local MCP. Client flags are pinned to the v1 workflow documented at
[OpenCode v1 server API](https://github.com/anomalyco/opencode/blob/dev/services/site/src/docs/v1/content/server.mdx).

For offline Web testing omit `-Online -ParallelSearch`. Use `-ContextWindow 8192`
only after verifying the selected native backend actually has sufficient
context for the full agent harness; 16k is the verified starting point. A
llama.cpp challenger can use `-Backend llamacpp -UpstreamPort 8080 -Model <exact-id>`
and `-ReasoningProfile qwen4` only for the applicable template. It requires
native single-slot context metadata and a separately started CUDA runtime.

## 3. What the automated report proves

| Witness | Expected |
|---|---|
| Port collision/external runtime | Launch refuses; existing process untouched |
| Missing/wrong key, wrong project | 401/403 |
| Model substitution / conflicting or excessive output cap / oversized context | 400 before generation |
| Native context | Verified after real generation; no silent model/context repair |
| Basic SSE completion | Real first delta, exact READY, terminal DONE |
| Tool calling | Native read function, parseable expected arguments, terminal tool_calls, no local execution on raw API path |
| Cancellation and follow-up | Lease/queue empty; subsequent completion succeeds; cancelled counter observed when possible |
| Memory | Writes/reads isolated SQLite marker; cross-project denied |
| Offline policy | Explicit research endpoint denied |
| Online research (opt-in) | Real public evidence, identical scoped cache hit, automatic WEB route, visible trace and final content |
| OpenCode (Web stage) | Effective strict config, completed native read in correct sandbox, final answer, scoped gateway metrics |
| Native resource telemetry | Available RAM/VRAM/temperature at sampled stages; Ollama-reported resident byte ratio if advertised |

A fast completion can finish before the cancel reaches the server; the report
marks such a cancellation witness **inconclusive**, not a verified cancellation.
Do the manual cancellation below. If native counter/timing fields are absent
they remain absent. The resident VRAM byte fraction is not a direct layer-offload
percentage. For native Ollama prefill/decode and context tuning see
[`sweep_context.py`](../../scripts/edge/sweep_context.py) and
[PERFORMANCE_RUNTIME.md](PERFORMANCE_RUNTIME.md).

Run outputs are written incrementally to `acceptance.json`; inspect
`edge.log` and `metrics.jsonl` for request outcomes and latency/context
metadata. The generated sandbox, profiles and SQLite DB remain for audit.
The report does not include the reasoning text, generated text, tool
arguments, or actual keys. OpenCode's own isolated session data contains the
test conversation. Do not share raw client state without review.

## 4. Manual UI acceptance before proceeding to RTX

After the automated Web stage passes, open the printed URL, inspect the
read-only acceptance session, and use a fresh chat in the generated workspace.

- [ ] Ask: "Read calculator.py. Add a subtract(a, b) function. Add a small
  assertion and verify the file with Python." Review each requested write or
  shell action individually. Confirm no path outside the sandbox.
- [ ] Deny one proposed edit; verify file contents/Git diff did not change.
  Then approve only the intended edit and test command. Verify the diff and
  test result; do not allow arbitrary execution.
- [ ] Ask a purely coding question; confirm no outgoing web request.
- [ ] In the online run, ask the latest Python release question and check the
  Thinking trace/source links. Ask the same question again in **the same
  session** within TTL. Look for cache observations in metrics; new sessions
  must not inherit the web cache.
- [ ] Start a longer generation, press Stop after first output, and send a new
  short question. Confirm queue/lease release and no second model loaded.
- [ ] Test a long multi-turn coding session, context ring/compaction and manual
  approvals. Record actual elapsed time and system pressure. Stop if the
  GPU is hot or RAM/VRAM falls below limits.
- [ ] Ctrl+C in the launcher terminal: only its owned Web and Edge children
  should exit; existing Ollama and daily workspace/config remain unchanged.

Do not label the installation physically qualified until these checks pass.
The CPU-only regression test uses real loopback HTTP and deterministic
upstream responses; it proves protocol/dataflow, not GPU throughput, real
provider quality or actual third-party UI rendering. The process supervisor
does not control arbitrary programs initiated by approved shell tools or
independent inference clients.

## 5. Repository ownership and rollback

- `alie/edge/rehearsal.py`: setup, listener validation, temporary credentials,
  isolated child environment, lifecycle and evidence persistence.
- `alie/edge/rehearsal_checks.py`: end-to-end witnesses, native streaming,
  actual OpenCode session test and safe reporting; no startup side effects.
- `alie/edge/config.py`: shared strict remote/rehearsal settings; protected
  diagnostics and pinned model/output constraints. Older unpinned local
  profiles remain supported.
- `scripts/edge/Start-ALIE-Rehearsal.ps1`: Windows argument wrapper only.
- `tests/test_edge_rehearsal.py`: deterministic tests, including real TCP
  offline and simulated online retrieval with no external network/GPU.

The generated credentials are ephemeral: rerun the launcher rather than
copying its YAML to the normal workspace. There is no stop-by-port or broad
process-kill command. If a child fails, the other owned child is stopped
and reports remain in the isolated directory. If a test fails, inspect and
fix the specific cause; do not suppress it or weaken safety. To return to
normal operation simply use the unchanged direct Ollama/OpenCode profile.

Once validated, move to [REMOTE_WORKSTATION.md](REMOTE_WORKSTATION.md):
keep the explicit pinned model, context and resource margins, change only
the deployment addresses and provision a new private host/client key.

## 6. Development verification

At this checkpoint, the Linux development container passed 59 isolated software
regression modules (999 passed, 9 skipped, 0 failed); the seven rehearsal test
cases include real TCP with deterministic offline and online upstream fixtures.
The optional native/GPU capabilities skipped locally are not counted as passes.
A separate process-level smoke with a local fake Ollama HTTP server completed
`api_pass_client_not_tested`, witnessed disconnect recovery, removed its owned
Edge listener and left the fake upstream listening. No real model, GPU,
OpenCode executable, public search provider or LAN connection was used for
those engineering witnesses.

CPU-only rerun: 100 mock direct/Edge pairs returned 200/200 correct responses
(0.233 / 1.549 ms median; Edge p95 3.388 ms); the five-run deterministic research
cutoff returned the same five sources, 504.16 → 151.36 ms median (70.0%),
with 0.023 ms median cache-only lookup. These are fixture results, not a
hardware performance guarantee or a claim that gateway latency is zero.
