# ALIE | Interface and Dataflow Audit

**Revision 1.3 / RTX 3060-first / 13 December 2026**

Implementation contract addendum to v1.0 (functional specification), v1.1 (upstream-first decisions) and v1.2 (master wiring). All three originals remain unchanged. This document fixes the intended interfaces and acceptance tests; it is not an audit of a deployed production service.

## 01 / Decision record and audit boundaries

**Freeze the ownership model, not an untested implementation.** ZCode owns agent and tool execution. llama-swap owns runtime lifecycle. Native inference engines own tensor placement and generation. ALIE owns configuration, qualification and the missing system-wide safety policy. No competing model loader, nested model router or new agent framework.

| ID | Finding and decision |
|---|---|
| A01 | Stock llama-swap is the baseline. Its public API is broader than ALIE needs. Default-deny routes and validate client/admin separation. |
| A02 | Current llama.cpp exposes a full chat-body token-counting route [S1, S2]. Prefer it to manual prompt estimation, after parity testing. |
| A03 | Cold-load preflight must precede *any* operation capable of waking or loading a model, including token-counting requests. |
| A04 | Swap HTTP in-flight count is not proof of GPU idle [S3]. Hold the generation lease through confirmed upstream completion/cancellation. |
| A05 | Upstream capture buffers can hold prompts even with persistent capture disabled [S4]. Explicitly disable capture and verify. |
| A06 | Only startup hooks are documented in the current swap config [S4]. Do not assume a per-request admission hook exists. |
| A07 | Gateway may expose only qualified aliases. A successful model listing or proxy health check is not model readiness. |
| A08 | Prefer stock deployment if every invariant passes. Otherwise use a thin admission edge, and only patch lifecycle where no safe documented seam exists. |

**Evidence status:** read the existing v1.0/v1.1 PDFs and v1.2 Markdown; inspected historical v0.1 `engine/api.py` and `engine/core.py`; checked current public llama.cpp server documentation and route registration, llama-swap documentation/configuration and lifecycle source, and ZCode/WSL documentation. Public branches are mutable; the exact release commits, source-to-binary verification, exhaustive route enumeration and Windows execution remain M0 work. No production code changed; no GPU or ZCode session exercised. The proposed routes, schemas and limits below are specifications, not deployed endpoints.

## 02 / Network, wire and ownership map

```text
Laptop / Windows          Desktop / WSL2                 Desktop / Windows
ZCode UI -- SSH -------> ZCode agent + Git/tools
                          | HTTP via verified localhost/tunnel
                          v
                   :8090 client entry (stock OR thin edge)
                          | restricted bearer credential [B only]
                   :8091 llama-swap [B only; A uses :8090]
                          | private authenticated loopback HTTP
                   :8101 or :8102 single direct runtime
                          | native CUDA kernels / CPU / SSD
                   RTX 3060 12 GiB + 16 GB host RAM

Local operator CLI -> validated config + state + admin API
Host telemetry -> admission decision / qualification evidence
```

| Boundary | Bytes / identity crossing | Owner and rule |
|---|---|---|
| UI to agent | SSH session, workspace selection, tool output | ZCode; prove remote execution with host/path checks. |
| Agent to entry | UTF-8 JSON over HTTP, bearer key; JSON or SSE response | ZCode is client. No raw file mounts or terminal RPC through ALIE. |
| Entry to swap | Original approved request, internal auth, request correlation | Only in mode B. No public bearer forwarding. |
| Swap to runtime | Approved alias mapped to pinned runtime model ID, generation body | Swap sole launcher. Direct child, no nested router. |
| Runtime to GPU/host | Tensor data, KV state, CUDA allocations, mapped model files | Native runtime only; ALIE never copies tensors. |
| Operator to control | CLI and protected local admin routes | No client key grants to management routes. |

Mode A = stock swap plus off-path ALIE CLI; qualify all invariants first. Mode B = single admission boundary at 8090 plus private swap at 8091. Ports are provisional and configurable. Prevent direct-client bypass using restrictive grants, private credentials and loopback bindings; this is single-user workstation isolation, not hostile same-user sandboxing. No public internet listener. Validate laptop provider setup and remote agent reachability separately. WSL NAT localhost is not Windows localhost; mirrored networking or an approved tunnel is required [S5-S7]. Disable automatic model launch until doctor, containment and resource preflight pass.

## 03 / Client endpoint inventory (closed by default)

Only the following routes are in the MVP client contract. The chosen implementation must expose equivalent behavior; a stock server's broader feature set is not an ALIE requirement.

| Method and path | Request / success | Validation and failure |
|---|---|---|
| GET /v1/models | Bearer; 200 OpenAI-style list of approved aliases | No generation or implicit load. Unknown/unapproved aliases omitted. 401 invalid credentials. |
| POST /v1/chat/completions | Bearer, JSON; 200 completion JSON or SSE according to stream | Schema, capability, model, queue, memory and context checks; see sections 05-09. |
| GET /health | Optional authenticated readiness summary in mode B | 200 if control service can admit requests, 503 if draining/quarantined/unavailable; no model load. Stock swap health only checks proxy liveness. |

Any additional endpoint observed in ZCode must be captured in a lab trace, justified and tested before exposure. No universal API compatibility promise. Initial client allowlist excludes legacy `/completion`, `/v1/completions`, `/v1/responses`, `/v1/messages`, `/v1/embeddings`, image/audio/reranking, `/tokenize`, `/apply-template`, `/slots`, `/metrics`, `/logs`, `/ui`, `/upstream/*`, `/api/*`, stream-resume and reasoning-control routes. CORS deny by default unless verified UI origin requires it. Exact method/path normalization; disallow encoded separators, traversal, method overrides, external destinations and request smuggling. Unknown routes return 404; wrong method on supported route returns 405. No arbitrary reverse proxy.

**Catalog example (illustrative):**

```json
{"object":"list","data":[{"id":"local-worker","object":"model",
 "owned_by":"local"}]}
```

Architect is omitted until G3 passes. A catalog can be available with no loaded model. Disabled aliases cannot be reached using native runtime names or alternate paths. Resolve alias to immutable profile ID and config epoch when admitted; queued requests tied to an invalidated epoch fail cleanly rather than silently using new weights. No cloud model identifiers or automatic cloud fallback.

## 04 / Private upstream and administrative endpoint map

These are documented upstream routes from [S1-S4]; only the permitted subset is used. Exact schemas and status semantics must be captured from the pinned versions. None are exposed to the client unless independently qualified as a client requirement.

| Owner / route | Caller and purpose | Contract / limitation |
|---|---|---|
| swap GET /v1/models | Entry catalog baseline | Compare with approved registry; never use as readiness proof. |
| swap POST /v1/chat/completions | Entry / client in A; generation | Maps requested model to direct runtime; prove exact model and parameters after routing. |
| swap GET /health | Operator | Proxy liveness only, not loaded model or admission readiness. |
| swap GET /running | Controller | Observe resident model identities. Prove schema and reconcile with OS/slot state. |
| swap POST /api/models/unload/:model_id | Controller | Drain first, request unload via lifecycle owner; verify tree exit and memory return. |
| swap POST /api/models/pause; /resume | Operator/controller | Maintenance only; pause/unload semantics and response verified before use. |
| swap POST /api/models/unload | Operator | Emergency/maintenance after admission closed and work drained. |
| swap GET /api/profiles; PUT /api/profiles/active | Operator | Optional inspection only; disable dynamic changes in MVP to avoid hidden model remaps. |
| swap /upstream/:model_id/... | Controller, only exact allowlisted path if needed | Prove routing/autoload and cancellation semantics. No unrestricted proxy. |
| swap GET /metrics | Local diagnostics | Reuse when sufficient; never prompt capture. |
| runtime GET /health; GET /v1/models | Swap / controller | Readiness and identity; require expected process and profile. |
| runtime POST /v1/chat/completions/input_tokens | Controller | Preferred token count using generation-equivalent body; verify parity. |
| runtime POST /apply-template; /tokenize | Controller | Conditional fallback only if exact rendered token count is proven. |
| runtime POST /v1/chat/completions | Swap | Direct native inference; no ALIE execution of tool calls. |
| runtime GET /slots; /props; /metrics | Controller | Qualified read-only state and metrics; disable unnecessary slot mutation. |

**Missing seam:** no verified public swap API in reviewed material that guarantees atomic prepare-model + pre-dispatch resource admission + token check under a held lease. Do not invent a `/load` endpoint. M0 must test a narrow existing upstream route for prepare/token-count; if it cannot guarantee readiness, identity and no hidden load, add a minimal audited lifecycle hook/patch. No independent spawning or direct inference bypass.

## 05 / Request schema and byte flow

Accept only the text Chat Completions subset qualified for ZCode. Parse bounded UTF-8 JSON; reject duplicate keys, malformed input, non-finite numeric values, decompression abuse and unsupported content types. Bound body while reading (initial 4 MiB), not only Content-Length. One active generation, eight waiters; also cap aggregate queued bytes (initial 16 MiB), ingress readers and read duration. Do not buffer unlimited request bodies or output streams.

| Field | Contract |
|---|---|
| model | Required string, exact approved public alias. No path, URL or executable. |
| messages | Nonempty ordered array; role/content rules and tool-call history validated against qualified template. Text only initially; null content allowed for valid assistant tool-call turns. |
| tools | Optional function schemas; bounded size/depth/count. Unique names; never invoke from gateway. |
| tool_choice | Omitted or qualified auto/none/required/named function forms. Validate referenced tool. |
| stream | Boolean, default false; optional qualified stream_options.include_usage. |
| max_tokens / max_completion_tokens | Positive integer; normalize one qualified upstream field; reject conflicting pair. If omitted, profile output cap applies. |
| temperature / top_p / seed / stop | Only supported fields/ranges recorded in profile. Preserve approved values; no hidden sampling changes. |
| n / parallel_tool_calls | n=1; parallel_tool_calls=false initially unless client-specific parity permits otherwise. Not GPU concurrency. |
| other fields | Explicit capability policy: validated pass-through or documented rejection. No unchecked extension parameters. |

Canonical request retains user message text, tool descriptions and ordered turns. Strip transport-only headers (hop-by-hop, client auth, host); use fixed upstream address, TLS for any non-loopback connection and separate scoped credential. Generate request ID locally; optional session labels are opaque and untrusted. Map model field once using profile; avoid filtering that changes prompt after counting. Disable proxy environment inheritance where applicable. Response alias and actual runtime identity must be reconcilable; do not leak local paths. Log only metadata.

Example: `model=local-worker`, `messages=[{role:user,content:...}]`, `stream=true`, output cap 2048. Initial supported context 8192 or 16384 after qualification. Request caps and sampling are configurable per profile, not universal model claims. Unknown ZCode request fields are captured using sanitized lab fixtures before finalizing the allowlist.

## 06 / Startup, cold switch and warm request sequence

```text
START: doctor -> verify hashes/ACL/ports -> singleton lock
       -> validate containment -> launch swap -> readiness probe
       -> admit only approved profiles; no unqualified preload
REQUEST: auth -> allowlist -> bounded parse -> resolve profile
       -> queue -> acquire generation lease (epoch + owner ID)
       -> fresh host snapshot -> choose warm or cold path
COLD:  if old resident: confirm idle -> swap unload -> confirm exit
       -> refresh snapshot -> check incremental cold-load budget
       -> prepare via swap-owned qualified seam -> readiness/identity
WARM:  verify resident identity + process + actual idle state
BOTH:  refresh budget -> count full rendered request -> context gate
       -> recheck budget -> dispatch exact approved chat body
       -> relay / validate result -> confirm runtime finished
       -> persist metadata -> release lease once -> next request
```

One scheduler authority controls generation admission. Swap serializes runtime lifecycle; ALIE edge, if required, owns the generation lease only. No lease held while waiting for a subagent or while ZCode executes tools. State transitions are observed, never invented. Startup health, model identity and token count cannot be deferred until after GPU generation begins. If token counting itself can wake a model, it is behind the cold-load gate. At most one resident runtime and one generation; prefill counts as busy. No background warming of a second model.

**Atomicity:** Acquire before checking/switching. An admission decision records profile, epoch, snapshot time and owner. No config reload, manual unload or untrusted call can race with this lease. Fresh measurements are necessary but cannot guarantee other applications will not allocate memory later; monitor continuously and leave reserves. On failure before dispatch, return error; on failure after dispatch, reconcile before admitting another generation. If lease owner dies, restart in RECOVERING, not READY. Confirm prior owned process tree and GPU work ended, or quarantine. No automatic replay of pending or partial requests.

M0 probe: determine whether swap's approved prepare/token-count route reserves residency without performing inference; verify exact pinned release. If unavailable, implement a small upstream-compatible hook under swap ownership. Do not use a dummy completion as a production loader or rely on undocumented endpoints. Disable upstream idle sleep and TTL until their interaction with lease/count/cancel is proven; later enable only if measured beneficial.

## 07 / Context, tokenization and memory accounting

Prefer runtime `POST /v1/chat/completions/input_tokens` using the same final transformed request that will reach generation. It is documented and registered in current llama.cpp [S1, S2]. Verify identical chat template, tools, tool choice, system/developer messages, special tokens, assistant prefix and reasoning options. Test predicted count vs actual uncached prompt usage on fixtures; if parity fails, reject profile or patch. `/apply-template` then `/tokenize` is an alternative only if BOS/EOS and all schema inputs are demonstrably identical. No heuristic characters-per-token limit as a correctness substitute.

**Context invariant:** input_tokens + reserved_total_output_tokens + any separately allocated special/reasoning overhead <= effective per-slot context. Count reasoning within total output when the engine does; never double-count. No context shift, silently discarded tool history or hidden prompt truncation. Effective slot capacity is runtime-measured, not marketing context. On excess return 400 `context_length_exceeded` with safe counts; ZCode compacts and resubmits explicitly. Completion at length limit remains a length finish, not successful tool execution.

**Memory admission:** all capacities in bytes internally, MiB/GiB only for display. For each resource r, admit only if measured available headroom minus reserve >= measured incremental peak for selected phase. Separate cold load, warm prefill, decode, host staging and context. Do not sum VRAM + RAM as interchangeable storage. Avoid charging resident weights again on warm request. GPU global free, process-specific WDDM budget/current usage (if obtainable), physical RAM available and commit headroom must be considered independently. NVML and host telemetry alone are not proof of an individual WDDM budget. Reject unknown/stale mandatory probes; calibrate fallback telemetry before use.

| Initial tuning (not measured) | Policy |
|---|---|
| VRAM reserve | 1 GiB minimum, increase if display/other processes require. |
| RAM reserve | 2 GiB minimum; account for Windows + WSL + build workload via live headroom and representative peaks. |
| Snapshot | Refresh immediately before load/dispatch; provisional maximum age 2 s. Poll busy state at 1-2 s if overhead acceptable. |
| Storage | Hash complete GGUF shards/auxiliary weights; reserve space for staging + known-good version. Track disk latency and intentional expert reads separately from OS paging. |
| Tuning | GPU-resident worker, native KV/cache/offloading first; advanced SSD/quant/speculation only after quality qualification. |

For 35B, benchmark populated 8K then 16K under realistic build load; keep disabled if unsafe. Native runtime owns VRAM/KV/expert eviction, not ALIE. Requalification required for runtime, model, template, hardware, context or significant configuration changes.

## 08 / Streaming and tool-call wire protocol

Nonstreaming: verify status, expected JSON content type, bounded response, schema, model identity, exactly one choice, valid finish reason and coherent tool calls. Forward qualified result and preserve usage when supplied; do not manufacture tokens or success. Stream: validate status/content type before forwarding first byte. Use an incremental SSE decoder (bounded frame/argument sizes) with backpressure, correct UTF-8 boundaries, multiline data, CRLF/LF handling and partial network reads. Transport chunks are not tokens, tool calls or SSE events. Preserve choice indices, completion ID, role, content, reasoning and incremental tool-call arguments. Ignore qualified comments/keepalives; do not treat loading progress as generated text.

```text
SSE example (illustrative, not actual inference output)
data: {"id":"c1","choices":[{"index":0,"delta":{"role":"assistant"}}]}

data: {"id":"c1","choices":[{"index":0,"delta":{"tool_calls":[{"index":0,"id":"t1","type":"function","function":{"name":"read_file","arguments":"{\"path\":"}}]}}]}

[additional frames complete the arguments]
[finish_reason=tool_calls; optional usage chunk; then data: [DONE]]
```

A valid tool-call response requires complete arguments, known tool and schema-valid JSON; the client owns execution and permission checks. Preserve call IDs for the subsequent `role=tool` message with `tool_call_id`. Never execute partially received arguments, never synthesize missing fragments, never merge two different completion IDs. A tool-call finish is a model response, not evidence that the tool ran. Client may need to buffer/validate before action; qualify actual ZCode behavior. No hidden repair of tool calls at proxy. Mark invalid output as failure; client can explicitly re-prompt with evidence.

**End-of-stream invariant:** valid protocol terminal signal (typically `[DONE]` plus expected finish) AND confirmed runtime quiescence. EOF alone is failure; a terminal event alone does not prove hardware idle. Verify slot/owner state, or stop via swap and confirm tree exit. For a partial stream, HTTP status may already be committed: emit only a qualified protocol error if supported, otherwise close, log failure, and never fabricate `[DONE]`. Backpressure limits memory; slow reader timeout triggers cancellation and reconciliation. No automatic retry after dispatch unless a proven pre-generation, no-output/no-effect failure; never retry after any output. Resumable stream routes are deferred.

## 09 / Errors, cancellation and resource pressure

| Condition | Intended HTTP / error code before response starts | Required recovery |
|---|---|---|
| Missing/invalid key | 401 invalid_api_key | No model load, no sensitive detail. |
| Unauthorized operation | 403 forbidden (or 404 for hidden routes) | No state change. |
| Unknown or disabled alias | 404 model_not_found | No substitution. |
| Invalid JSON/schema/context | 400 invalid_request_error / context_length_exceeded | No generation; release only after confirmed idle. |
| Oversized input | 413 request_too_large | Stop reading safely; no unbounded buffer. |
| Unsupported media type | 415 unsupported_media_type | Reject before queue. |
| Queue full | 429 queue_full | Bounded queue; Retry-After when defensible. |
| Queue deadline, pressure, draining | 503 unavailable | Explicit retry by client; no replay. |
| Upstream load/transport/protocol failure | 502 upstream_error or 503 not_ready | Quarantine if cleanup unverified; bounded recovery. |
| Upstream deadline | 504 upstream_timeout | Cancel/drain, reconcile GPU state. |

Use OpenAI-style `error: {message,type,code,param}` and request ID header in B; normalize only where needed for client parity. A stock baseline's actual errors may differ; test and document any adapter mapping. After streaming begins use section 08 failure rule, not a second HTTP response.

Separate body read, queue (180 s initial), model startup, TTFT, idle-stream, total and cancellation-cleanup deadlines. Tune to observed P99 and actual ZCode limits; no indefinite reset by progress messages. Cancellation before queue grant removes waiter. Cancellation after grant leaves lease in CLEANING until upstream idle or confirmed process exit. Model switch while busy is forbidden. Under elevated pressure stop admission; high pressure drain; critical pressure cancel owned request and ask swap to stop if needed. Never kill unrelated user processes. If cleanup fails, quarantine and retain gate; operator recovery only. Circuit breaker tracks failures per profile; do not thrash repeated OOM starts. Smaller-model fallback requires an explicit subsequent request or pre-approved client workflow; never silently change an explicit model. Same-model runtime/config changes also require qualification and an approved epoch boundary.

## 10 / Control-plane data contracts and durable storage

Control plane is local CLI/library first, not an extra public REST service. These are internal typed records to implement, with schema version and deterministic validation. Hash immutable records using canonical serialization; keys are local secret references, never stored in records.

| Record | Required fields and invariants |
|---|---|
| HardwareSnapshot | GPU UUID/LUID mapping, driver/OS/CPU fingerprint, timestamps + probe status; dedicated free/budget/usage, RAM available, commit headroom, storage, temp, paging; bytes and monotonic age. |
| ModelManifest | Stable ID, source/revision, base lineage, quantization, tokenizer/template hashes, complete shard list/hash/size, license and capability flags. |
| RuntimeManifest | ID, commit/version, artifact hashes, platform/arch, build flags, supported capabilities, allowed launch arguments and endpoint adapter version. |
| ExecutionProfile | Immutable model/runtime/host hashes, parameters, measured cold/warm peaks and context/output ceilings, benchmark IDs, qualification status. |
| RequestRecord | ID, alias, resolved profile/epoch, state, time and deadline, outcome/error; no prompt or tool arguments by default. |
| Lease / Decision | Unique owner and generation ID, epoch, state, snapshot ID, reason, resource estimates. No second owner. |
| QualificationResult | Fixture revisions, exact parameters, metrics, test outcomes, artifacts, gate evidence and promotion decision. |
| DeploymentRecord | Staged and active version, old/new hashes, journal state, approval and rollback outcome. |

Store immutable manifests and generated configuration in versioned directories; optional SQLite WAL for bounded operational metadata and benchmark indices. No separate DB service. Schema migrations transactional; single writer; retention and disk cap; crash-safe journal. Persist request terminal state and uncertain state, not replayable prompt bodies. On restart mark interrupted requests abandoned/unknown; reconcile actual processes rather than trusting stale PIDs. PID plus creation identity and containment ownership required. Keep at least one known-good configuration/artifact set.

**Activation:** verify staged hashes, schema and qualification; close admission, drain, stop via lifecycle owner, write durable intent, activate pointer atomically on same volume, start and probe, commit record. If failure or interrupted activation, recover to previous verified version and recheck health before reopening. Avoid in-place live config changes; avoid starting two generations of service. Use local administrator-approved manifest inputs; no commands or filesystem paths from inference requests.

## 11 / Agent dataflow and security boundaries

```text
ZCode Explorer (worker) -> scoped evidence + file references
    -> architect request (only complex tasks) -> plan + acceptance tests
    -> worker implementation -> Git diff + actual build/test exit codes
    -> optional architect audit -> explicit correction or acceptance
    -> ZCode final report / approval / merge
```

One generation lease per HTTP request, not per task. Between model calls, ZCode executes approved tools in WSL2; no inference lease remains held after confirmed completion. Distinct logical agents share one physical worker; same-model grouped phases reduce reloads. Client owns conversation, task ID, subagent delegation, Git worktrees and reconciliation. ALIE can correlate opaque IDs if provided; it cannot infer phase boundaries from arbitrary chat payloads. No hidden extra routing model. No nested agent dispatch while blocked on an active generation.

Handoff schema: `task_id, base_commit, objective, constraints, allowed_paths, evidence_refs, attempted_changes, test_commands, observed_exit_codes, remaining_issues, review_criteria`. Store in client workspace with access controls, not gateway telemetry. One writer per workspace or isolated worktrees. Model tool output is untrusted proposal; execute only approved scope. No automatic re-execution of uncertain mutations after disconnect. Validate ZCode actual per-agent custom-provider assignment and client-side tool behavior [S5, S6]. If unavailable, use manual phase selection rather than building an unneeded second orchestrator.

**Threat review:** reject untrusted executable URLs, arbitrary flags, unknown model aliases, path traversal, inbound management access, credentials embedded in commands, outbound auto-updates, hidden cloud fallback, and unapproved network destinations. Use separate client/admin/runtime keys, generated locally and stored under restrictive ACLs; never echo in logs. Protect upstream even from a direct local network client. If a runtime health route cannot be authenticated, keep it private and do not leak diagnostics. Disable swap request captures (`captureBuffer: 0` documented [S4], verify effective setting), persistent captures, verbose prompt logging and upstream telemetry containing content. Rotate redacted metadata only. Experimental/modified models have separate qualification and isolated authorized lab permissions; no extra execution privileges. Retain Defender/firewall. ZCode account/offline behavior and tool sandboxing must be tested independently.

## 12 / Legacy prototype source findings and regression mapping

Reopened actual v0.1 ZIP. This is historical code, not the new production base. Source-level findings below apply only to the named prototype symbols.

| Source / symbol | Observed gap | Required regression |
|---|---|---|
| core.py Supervisor.ensure | Early return on warm resident bypasses resource snapshot. | R01 warm memory pressure denies dispatch. |
| api.py create_app.chat | Validates output field separately against context, not rendered input plus output. | R02 oversized tools/history and combined budget rejected. |
| core.py Supervisor.stop | Parent terminate/kill; no job-tree containment proof. | R03 grandchild + parent crash cleanup; fail closed. |
| api.py OwnedStream.relay | EOF sets finished without terminal parsing. | R04 truncated SSE/UTF-8/arguments never reported complete. |
| api.py OwnedStream.__call__ | Finally releases gate even if upstream cleanup raises. | R05 failed stop leaves admission quarantined. |
| core.py Admission | Process-local lock and waiter count only; no cross-process fence. | R06 two service instances cannot start conflicting GPU work. |
| api.py create_app.chat | Arbitrary extra request fields forwarded; nonstream response parsed without explicit bound. | R07 allowed fields, response cap and unsupported upstream options. |
| core.py Supervisor.ensure | Model list alone marks active; port check is not a process ownership guarantee. | R08 false readiness, port race, wrong model/child. |
| core.py memory_snapshot | Only free VRAM and available RAM; no commit, pressure history, device UUID or age. | R09 stale/unknown probe, paging and WSL build load. |
| api.py create_app health | Always reports ready via supervisor.health regardless of quarantine. | R10 health reflects actual readiness, no implicit generation. |

Do not copy the old supervisor or stream class into the new runtime owner. Reuse compatible tests only after review. Add regression tests for swap default auth, prompt capture, idle sleep/wakeup, TTL, profile remap, conflicting automatic loaders, direct upstream bypass and incomplete model artifacts. The current swap process source has a serialized lifecycle path and in-flight HTTP counter [S3]; neither establishes all these end-to-end invariants on its own.

## 13 / State transitions and operator command wiring

These are ALIE logical states and proposed CLI contracts, not upstream enum names or new public endpoints. Map observed upstream states explicitly; unknown states are not READY.

| State machine | Legal path and invariant |
|---|---|
| Service | STOPPED -> STARTING -> READY -> DRAINING -> STOPPED. Any uncertain ownership or failed cleanup -> QUARANTINED. Restart -> RECOVERING -> READY only after reconciliation. |
| Request | RECEIVED -> VALIDATED -> QUEUED -> ADMITTED -> PREPARING -> CONTEXT_CHECKED -> GENERATING -> CLEANING -> SUCCEEDED. Any stage can fail/cancel; terminal state only after cleanup if admitted. |
| Runtime observation | ABSENT -> STARTING -> READY_IDLE -> BUSY -> READY_IDLE -> STOPPING -> ABSENT. Unknown/failed state blocks switch. Only swap mutates actual lifecycle. |
| Deployment | STAGED -> VERIFIED -> DRAINED -> ACTIVATING -> SMOKE_TESTED -> COMMITTED. On fault -> ROLLING_BACK -> RESTORED or QUARANTINED. |

Every transition records prior/new state, monotonic timestamp, request/profile/config epoch and reason. Lease transitions and runtime observation are serialized; records are observational, not a second process manager. Before declaring success, require the applicable protocol completion, verified idle, and durable outcome. Do not convert unknown outcomes into completed tool actions.

| CLI command | Input -> operation -> output |
|---|---|
| doctor / status | Host and active pointer -> read-only probes -> structured diagnostic + exit status. No load. |
| install | Approved lockfile and model manifest -> download/stage/hash/license -> immutable artifacts. No implicit activation. |
| qualify | Profile candidate and fixture set -> exclusive maintenance lease -> controlled benchmarks -> signed-off evidence. |
| render-config | Qualified profile IDs and runtime manifests -> deterministic generator -> validated config/hash. No process launch. |
| activate / rollback | Version ID -> drain and journaled deployment transaction -> verified active pointer or failure. |
| start / stop | Active config -> containment/mutex checks or drain -> service readiness or confirmed exit. |
| diagnose | Request ID or bounded time range -> redacted metadata, hardware snapshot and config versions -> support report. |

All commands return explicit nonzero exit status on failure; structured output versioned separately from human-readable messages. No secret values, prompts, arbitrary shell strings or implicit network installs. Operator maintenance shares the admission barrier, never races generation. In mode A, if stock controls cannot enforce these safety properties, mode B or a narrow upstream patch is required.

## 14 / Contract tests and implementation release gates

| Suite | Required scenarios / assertions |
|---|---|
| T01 API ingress | Missing/invalid/valid client keys, route traversal, admin bypass, duplicate JSON, huge/slow body, unknown fields, disabled aliases; no unintended startup. |
| T02 Catalog/readiness | Proxy alive/runtime down; catalog cold no load; wrong process/port/model; unqualified alias excluded. |
| T03 Context | 8K/16K populated prompt; large schema, tool history, special tokens, overflow by one token, omitted/conflicting output caps; actual prompt-count parity. |
| T04 SSE | Split UTF-8/frame/JSON, fragmented arguments, usage, finish reasons, `[DONE]`, premature EOF, invalid tool JSON, huge frame, slow client. |
| T05 Scheduler | Two concurrent calls, eight waiters, queue bytes cap, timeout, cancel race, switch while busy, stale epoch, duplicate process instance. |
| T06 Recovery | Cancel in queue/load/prefill/decode, upstream crash/hang, runtime continues after disconnect, cleanup error, orphan grandchildren, restart after interrupted request. |
| T07 Resource | Cold/warm admission, fresh snapshots, commit/paging pressure, disk full, WSL build, thermal/VRAM pressure; no unrelated process killed. |
| T08 Install/security | Wrong hash, partial shard, denied license, config injection, key redaction, capture off, failed upgrade and interrupted activation/rollback. |
| T09 Agent | Remote host proof, explicit model selection, 100 tool/API cases, 12 reproducible repo tasks; no duplicate tool action or fabricated test success. |
| T10 Competitive | Direct llama.cpp vs native router vs stock swap vs ALIE only if needed; same weights/template/workload; at least three repetitions; 8-hour mixed soak. |

Gate order: M0 pinned-source audit and Windows build -> M1 stock worker baseline -> M2 only missing policy/qualification/deployment -> M3 35B qualification -> M4 ZCode multi-agent -> M5 competitive release. Preserve v1.0 G0-G6: worker 8K/16K, 30 prompts, provisional >=15 tok/s; >=98% valid tool arguments over 100 API cases, zero duplicate/fabricated actions; architect safe 16K + difficult-task advantage or disabled; 12 task comparison; 8-hour soak; security/rollback. Record actual p50/p95 TTFT, task wall time, memory peak, switches, ordinary decode, tool success and failure data. Compare equivalent configurations. Mock tests establish contract behavior only, not GPU performance. No other hardware until RTX 3060 scope passes.

**Coding stop rules:** no guessed API, no copy of upstream internals without license and source revision, no feature without contract test, no production promotion with missing evidence. If stock meets requirements, deliver curated configuration and qualification tooling rather than a redundant service. If hardware fails 35B gate, keep worker as the qualified product.

## 15 / Source register and remaining decisions

Reviewed 13 December 2026. These are mutable documentation/source references; they establish documented capability or inspected source behavior, not proof that a specific binary or your desktop passes. Pin exact commit and reproduce on Windows at M0/M1.

- S1: llama.cpp server API reference (health, tokenization, chat, slots, input token count): https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md
- S2: llama.cpp route registration (`server_register_routes` area; chat token count handler binding): https://github.com/ggml-org/llama.cpp/blob/master/tools/server/server.cpp
- S3: llama-swap lifecycle source (`ProcessCommand.run`, `ServeHTTP`, readiness and in-flight state): https://github.com/mostlygeek/llama-swap/blob/main/internal/process/process_command.go
- S4: llama-swap API list, auth, capture, hooks and configuration: https://github.com/mostlygeek/llama-swap and https://github.com/mostlygeek/llama-swap/blob/main/docs/config.example.yaml
- S5: ZCode model connection: https://zcode.z.ai/en/docs/configuration ; subagents: https://zcode.z.ai/en/docs/subagents
- S6: ZCode remote development: https://zcode.z.ai/en/docs/remote-development
- S7: Microsoft WSL networking: https://learn.microsoft.com/en-us/windows/wsl/networking
- P1: Local v1.0, v1.1, v1.2 architecture documents. P2: `local-ai-engine-v0.1.zip`, `engine/api.py`, `engine/core.py`.

| Blocking verification | Required result before promotion |
|---|---|
| Exact upstream pins/builds and complete router table | Source paths, symbols, commit hashes, licenses, compiled route inventory; reject unexpected public routes. |
| Prepare/token-count seam | One lifecycle owner, no hidden autoload or uncounted generation, token-count parity. |
| Cancellation/containment | Confirm actual idle or whole-tree exit, including controller failure. |
| Windows hardware and WSL | Identify actual OS/driver/SSD, available RAM, supported transport and ZCode timeout behavior. |
| Model qualification | Complete artifacts/hashes; measured worker and architect profiles, API parity, real coding success. |

**Final status:** contract design ready for M0 source acquisition and baseline test implementation. Full endpoint-to-endpoint runtime audit remains outstanding because the production stack does not yet exist and no target machine is attached. This is a deliberately closed specification: every newly discovered route, state transition or capability must be justified and tested before inclusion.
