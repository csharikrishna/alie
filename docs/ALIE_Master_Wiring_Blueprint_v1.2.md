---
title: "ALIE | Master Wiring Blueprint"
subtitle: "RTX 3060-first • v1.2 integration companion to v1.0 and v1.1"
---

# 01 / Architecture decision

**Purpose.** A reproducible, plug-and-play local coding inference platform that obtains the best verified engineering quality from an RTX 3060 12 GiB, 16 GB RAM, 13th-generation Intel i5 and Windows. ZCode remains the agent interface. This document translates the functional specification v1.0 and upstream-first implementation specification v1.1 into integration work packages. It does not supersede their acceptance gates or authorize promotion without tests.

**Decision:** build an integration distribution, not a merged inference engine. Start with stock llama.cpp and llama-swap; add only measured missing capabilities. Keep upstream source checkouts intact and independently pinned. A narrow patch is preferable to a permanent fork, and a configuration is preferable to a patch. ALIE's value is qualification, system-wide policy, safe packaging and agent-aware profiles, not copied CUDA kernels.

**Initial scope:** one desktop, one GPU, one loaded model, one active generation; native Windows CUDA, optional WSL2 for remote project tools; no training, distributed tensor execution, second GPU tier, hosted fallback, or new IDE. Multiple logical agents can submit queued work, but they do not imply concurrent GPU execution.

**Evidence status:** v1.0 and v1.1 PDFs reopened and extracted; v0.1 ZIP's core.py and api.py inspected; selected current public upstream source/docs reviewed on 13 Dec 2026. Git remote probes failed with DNS errors. No upstream repositories cloned, commits pinned, production code changed, GPU tests performed or performance certified in this turn. All proposed profiles remain unqualified.

# 02 / The LEGO wiring map

```
Windows laptop: ZCode UI
    | SSH (project / terminal / subagents)
    v
Desktop WSL2: ZCode remote agent + Git worktrees
    | authenticated OpenAI Chat Completions
    v
Desktop Windows: loopback 127.0.0.1:8090
    | stock llama-swap OR conditional thin admission edge
    | if edge enabled: private swap endpoint :8091
    v
llama-swap: single model lifecycle authority
    | private, authenticated runtime ports (e.g. :8101, :8102)
    v
One direct llama-server process (or qualified challenger)
    | CUDA / native tensor placement / KV / expert cache
    v
RTX 3060 + host RAM + local SSD

ALIE CLI / control plane (off request path by default)
    Doctor -> manifests -> qualification -> generated config
    -> staged activation -> runtime observations -> rollback
    Optional live policy hook / edge checks admission and drain.
    Never independently spawns or evicts managed model processes.
```

| Block | Owner | Wire / interface | Explicit exclusion |
|---|---|---|---|
| B01 Client & agent | ZCode | Chat Completions; SSH; explicit model assignments | No new IDE or agent loop |
| B02 API entry | llama-swap; optional ALIE edge | GET /v1/models, POST /v1/chat/completions | No public admin or arbitrary proxy |
| B03 Lifecycle | llama-swap | Pinned config, documented management interface, process containment | No nested llama.cpp router; no duplicate supervisor |
| B04 Inference | llama.cpp first | Direct runtime HTTP; engine-specific flags | No Python tensor allocator or copied kernels |
| B05 Qualification | ALIE CLI | Runtime/model manifests, benchmark results, approved profiles | No speculative claims of best model |
| B06 Resource policy | ALIE + supported upstream hook/edge | Fresh hardware snapshots, bounded generation lease, pressure state | No competing eviction loop |
| B07 Distribution | ALIE installer | Verified artifacts, config renderer, atomic activation | No weights/binaries committed to Git |
| B08 State | ZCode/Git; ALIE operational records | Task handoff files; local SQLite or JSON records | No replay of tool side effects |

**Two deployment modes:** A is stock swap at :8090 with a CLI outside the request path. B is an admission edge at :8090 and swap at :8091. Choose A only if it proves all API, isolation, resource and cancellation invariants. B is likely necessary for live host-wide admission unless an audited upstream hook provides the equivalent. It must not recreate lifecycle management. In both modes restrict runtime endpoints to trusted local callers. Port numbers are proposed, not installed. Loopback alone is not a security boundary against other local users.

# 03 / Upstream source acquisition and integration rules

| Upstream | What to inspect / integrate | Disposition |
|---|---|---|
| mostlygeek/llama-swap | Entry point, internal/process, internal/server, config schema, Windows cleanup and tests | Required; executable plus generated config; patch only demonstrated gaps |
| ggml-org/llama.cpp | tools/server, ggml CUDA, model loader, tokenizer/template, MoE cache and tuner, benchmark tools | Required; native CUDA build / pinned binary |
| w512/GridCore | Scheduler, admission, cancellation and memory estimation | Research; borrow patterns or licensed narrow component only if gap remains |
| mudler/LocalAI | Watchdog, model lifecycle, backend discovery | Competitive alternative; not stacked with swap |
| ewhacc/tandem.cpp | Disk-backed experts, supported model/OS/build/stream protocol | Challenger only after baseline shortfall |
| RustingStudio/RustingStrata | Windows hybrid inference, expert cache, quant compatibility | Challenger; audit license and artifact integrity first |
| Betelgeuse-AI/Betelgeuse; moe-cache; ik_llama.cpp | Specialized paging, cache patches and kernels | Deferred research; no default dependency |
| huggingface/huggingface_hub | Revision-pinned downloads, artifact cache | Reuse standard downloader |

**M0 acquisition procedure:** clone the two required repositories into a separate research workspace, then fetch tags and select exact commits from tested releases. Record commit SHA, release artifact SHA-256, license, dependency lockfiles, build flags, toolchain and supported Windows/CUDA versions. Inspect diffs between candidate and previous stable releases. Compile/test the relevant Windows paths; inspect source and verify that published binaries correspond to chosen releases where possible. Record every finding in `audit/UPSTREAM.md` with path, symbol, commit, evidence and decision. Clone challengers only on demand; review their license before any code transfer. Use clean upstream checkouts and a separate patch queue. Never delete upstream tests, build files, kernel variants, notices or source needed by supported targets merely to reduce repository size.

**Integration modes:** (1) configure stock release; (2) external adapter around documented interfaces; (3) small licensed patch with regression test and upstream issue/PR; (4) isolated fork only if essential and maintainable. Avoid copying internal packages across incompatible languages. Record third-party notices and SBOM for distributed dependencies. No unreviewed remote code or arbitrary installer scripts.

**Current source findings:** llama-swap documents exclusive groups and newer capacity routing with operator-defined pools. Static capacity is useful but is not proof of dynamic Windows RAM/commit/GPU-budget admission. Its serialized readiness path is preferable to a second supervisor. Its auth defaults allow requests without credentials unless configured; use restricted grants or a deny-by-default edge. The v1.1 containment finding (warning then continue on setup failure) requires an exact-build test and, if still present, fail-closed patch or proven external containment. llama.cpp exposes template application and tokenization endpoints; validate them against actual chat rendering and tools before relying on them.

# 04 / Repository ownership and module contracts

```
alie/
  docs/                 v1.0, v1.1, wiring ADRs, runbooks
  audit/                upstream decisions, source evidence
  manifests/
    runtimes/           pinned artifacts and capabilities
    models/             exact model lineage and files
    schemas/            versioned manifest schema
  profiles/rtx3060/     approved combinations + rollback pointer
  alie/
    doctor/             Windows + CUDA + storage probes
    registry/           validation, hashes, local inventory
    adapters/           config rendering, probes, normalize metrics
    calibration/        benchmark search, experiment runner
    qualification/      promotion gate, scoring, evidence
    policy/             conditional admission / pressure state
    edge/               conditional thin API boundary
    deploy/             stage, activate, rollback
  integrations/zcode/   provider + agent templates, setup guide
  tests/                contracts, fault, Windows, GPU, agent fixtures
  benchmarks/           scripts + reproducible task definitions
  scripts/              install/start/stop/diagnose (PowerShell)
  licenses/             third-party notices, SBOM
  upstream.lock         pinned dependency provenance
```

Outside Git: `research/upstream/` (clones); `%LOCALAPPDATA%/ALIE/` or user-chosen drive (models, runtimes, versioned configs, logs, secret references and operational DB). Store large models on verified local SSD, keep Git workspaces separate. Retain v0.1 as historical prototype; reuse only audited tests/validation helpers, not its lifecycle supervisor. Its current code bypasses the memory probe on warm reuse, checks individual output fields rather than rendered total context, uses parent-process termination rather than confirmed whole-tree containment, and treats normal stream EOF as finished without parsing terminal markers. Those are explicit regression fixtures.

| Contract | Input | Output / invariant |
|---|---|---|
| HardwareSnapshot | GPU UUID, timestamp, host probes | Dedicated free/budget, RAM available, commit headroom, disk, temp; source and age |
| RuntimeManifest | Revision, hashes, platform, capability set, allowed args | Validated artifact and config rendering adapter |
| ModelManifest | Source revision, variant, quantizer, complete shards + SHA-256, template/tokenizer, license | Immutable model identity; no filename guessing |
| ExecutionProfile | Hardware fingerprint + runtime/model manifests + settings | Measured peak incremental memory, context/output ceiling, compatibility status, evidence |
| AdmissionDecision | Request metadata + profile + fresh measurements + lease | Admit / queue / reject with reason; no silent substitution |
| QualificationResult | Fixtures, profile hashes, raw telemetry and results | Gate pass/fail, comparable metrics, approved or quarantined |
| DeploymentRecord | Old/new config hashes and approved artifact paths | Atomic activation or rollback; recovery after interruption |

Adapter surface (design, not existing API): `probe_capabilities()`, `validate_profile()`, `render_swap_config()`, `probe_readiness()`, `estimate_or_measure_tokens()`, `collect_metrics()`. Runtime launch/stop operations belong to swap, not adapters. Capability flags distinguish tool calls, streaming, template rendering, tokenization, cancellation, KV types, SSD experts, GPU offload and speculation. A missing capability is false/unknown, never assumed true. Reject arbitrary commands supplied by API clients; approved manifests are administrator-controlled data.

# 05 / Exact request, startup and switch flow

**Startup:** installer verifies hashes and OS permissions -> doctor resolves GPU UUID, WDDM budget, RAM/commit, SSD, CUDA and ports -> validate qualified active profile -> acquire single-instance host mutex -> verify strict containment -> start the chosen API/lifecycle configuration -> authenticate health/catalog -> first inference smoke test. Readiness is not the same as process liveness. Failed startup leaves service unavailable with diagnostics; never silently pick an unapproved model.

**Request:** authenticate and allowlist route -> validate JSON, body cap and model alias -> enqueue with deadline -> acquire single global generation lease -> check fresh resource snapshot -> if a switch is necessary, drain old runtime using its sole owner and confirm release -> check cold-load budget -> load via swap -> confirm expected model and readiness -> measure complete rendered input (messages, tool schemas, system template, reserved output/reasoning) -> reject or dispatch -> stream exact protocol events -> verify termination -> release lease only after upstream finished or cancellation/stop is confirmed. If stock swap cannot expose the control points safely, use an audited hook/patch, not a speculative undocumented call. No front door may acquire another generation lease held by a paused parent workflow.

**Switch:** do not evict a busy runtime. A switch must occur between completed inference requests; a client may execute tools while a model is unloaded. Preserve the logical task/model identity and tool history across a physical unload. Do not switch logical model halfway through a streamed response or structured tool call. A worker can run next only after the previous generation is confirmed finished. Preserve same-model prefix cache where supported and beneficial; KV state is never transferable across different checkpoints.

**Streaming contract:** preserve SSE choice indices, tool-call IDs and incremental arguments, reasoning fields supported by the client, finish reason and terminal signal. Test partial frames, malformed or truncated responses, disconnect during startup/prefill/decode, slow reader, timeout and load messages. Ignore or explicitly qualify upstream loading/status frames. Once any output has been sent, never retry, fabricate completion or silently fall back. Report stream interruption to client where protocol permits, otherwise close and record failure. Client agent owns reconciliation of tool effects.

**Initial operational limits (provisional):** one active generation, one resident model, bounded queue of 8 waiters, queue deadline 180 s initially (tune cold-start separately), 1 GiB dedicated GPU and 2 GiB host RAM safety reserves, 8K then 16K populated context, 2K then 4K output limit inside total context. Timeouts distinguish startup, queue, idle-stream and total request; use measured p99 and ZCode limits, not a single blanket timeout. Keep worker warm by default; idle unload only if verified useful. Start with FIFO; phase grouping is a client policy rather than queue starvation.

# 06 / Hardware, optimization and failure contracts

**Admission budget:** cold start uses current dedicated budget/free VRAM and available RAM/commit minus safety reserves, plus measured incremental peaks including prefill, host staging and WSL build load. Warm request uses measured incremental prefill/decode growth, not the cold model size again. Refresh after draining, before load, before dispatch, and continuously while busy. Fail closed if critical measurements are absent/stale. WDDM budgets must come from the relevant process/adapter context; a controller's DXGI budget is not automatically the runtime's budget. Use conservative GPU-wide observations and validate with runtime telemetry. Distinguish intentional SSD expert reads from OS paging or shared-GPU spill.

**Pressure response:** normal -> elevated (stop admitting, release idle caches where supported) -> high (drain and unload only through lifecycle owner) -> critical (cancel at safe boundary; confirm stop if needed) -> recover (fresh budget check; choose approved profile or reject). Never resize active context or silently discard prompt history. Do not kill unrelated Windows processes. Detect stale PID by creation identity and verify old tree exit; if cleanup cannot be confirmed, quarantine service until operator recovery.

| Failure | Action | Gate |
|---|---|---|
| Invalid auth/model/body/context | Reject before inference; 401/404/400 or 413 | G2/G6 |
| Queue full / deadline | 429/503 with clear retry indication | G2 |
| Stale probe or insufficient resources | 503; keep protected profile disabled | G1/G3 |
| Runtime load or readiness failure | Bounded retry for transient pre-output failure only; breaker after repeated failures | G5 |
| Stream truncation or client disconnect | Cancel; confirm idle or stop old process before releasing lease | G2/G5 |
| Crash during inference | Report failure, quarantine process, recover only after cleanup; no automatic replay | G5 |
| Model unsuitable | Try qualified same-model runtime/config at next explicit boundary; smaller model only by opt-in | G3/G4 |
| Broken update or partial install | Revert atomic active pointer to previous approved version | G0/G6 |

**Optimization order:** correctness-preserving optimizations first: native CUDA; correct template; model-specific context; GPU residency for dense worker; upstream flash attention when supported; mmap and lazy supported tensors; expert cache/direct disk reads for large MoE; calibrated CPU share; prefix reuse; batch tuning. Compare KV F16 vs Q8 (and lower precision only after quality gates). Speculative decoding is off until baseline and tool parity pass. Quantization and model behavior modifications are separate axes; alternative/modified weights require their own lineage, license, capability and quality tests. Experimental research profiles use isolated authorized workspaces and credentials, not additional tool authority. No claim that any optimization works on the target until measured.

# 07 / Model portfolio and ZCode wiring

| Alias | Initial candidate | Status / purpose |
|---|---|---|
| local-worker | Ornith-1.5-9B Q6_K | First dense baseline; enable only after G1 |
| local-architect | Qwen4-35B-A3B UD-IQ4_XS | Disabled until G3; complete auxiliary tensors included |
| internal alternate architect | Ornith-1.5-35B-A3B Q4_K_M | Challenger if Qwen memory/quality fails |
| internal alternate quant | MACaQ/GSQ-RCO or another compatible candidate | Test only after exact lineage, full files, runtime support verified |
| local-research | Separately qualified variant | Optional, not default; isolated lab permissions |

Model catalog names are stable public aliases, not assurances of equivalence. Record and report actual model revision, quant, runtime and profile. No automatic cloud fallback. Pin all GGUF shards and any auxiliary table or draft weights, account for total storage/RAM, use model-specific templates. Do not download every candidate at installation.

ZCode provider: OpenAI Chat Completions; actual execution host endpoint (candidate `http://127.0.0.1:8090/v1`); locally generated bearer key; explicit context and output limit; text/tools enabled only if verified. Test from both laptop UI/provider validation and WSL agent. Supported Windows 11 mirrored networking can be evaluated; otherwise use a reviewed restricted interface or SSH tunnel. SSH project connectivity does not prove inference connectivity. Restrict inference to loopback/tunnel, no public exposure. ZCode defaults for unknown models can be far larger than physical capacity: override them.

**Workflow:** worker explores -> architect plans only when complexity warrants -> worker implements and tests -> architect audits difficult changes -> worker finalizes. Set each subagent's model explicitly; start workflow concurrency at one, with independent CPU/tool operations only when memory allows. Prefer batches of same-model tasks. A generic HTTP gateway cannot know phase boundaries; use native ZCode workflows or manual phase selection if BYOK delegation fails. Avoid dispatching a worker from a blocked chief generation. Use one writer per workspace or isolated worktrees; no unreviewed merging. Tool execution stays in ZCode.

Handoff artifact (owned by client): task ID, objective, base commit, scoped paths, evidence, plan/constraints, attempted changes, actual test logs/exit codes, remaining problems and review criteria. Escalate after two evidence-based repair failures, tool-format instability or cross-system complexity. Deterministic tools handle search, hashes, diff and indexing. No extra routing LLM, vector DB or custom agent framework in MVP.

# 08 / Deployment, security and rollback

Deliver a Windows-first bootstrapper with proposed commands `alie doctor`, `alie install`, `alie qualify`, `alie render-config`, `alie activate`, `alie start`, `alie stop`, `alie status`, `alie rollback`, `alie diagnose`. These are proposed CLI contracts, not implemented commands. Installer uses a locked artifact manifest, atomic staging directories, integrity checks before executing, no automatic driver/security changes, no mandatory Docker or admin rights for routine serving. A user must approve privileged setup separately. Keep runtime and model caches outside source and share immutable artifacts across profiles.

Keys: generate locally with cryptographically secure randomness; separate client and upstream credentials; store with protected Windows ACL/credential storage where supported; redact headers, commands, logs and diagnostics. Never embed key in source or print in routine logs. Default deny for admin routes and arbitrary upstream paths; verify port and process ownership. Trust boundary is a single-user workstation, not secure multi-tenant isolation. Use a non-admin account and restricted network/lab for experimental agent actions. Store no prompt bodies by default. Persist config version, request ID, model identity, timings, token counts, peak memory, error class and gate evidence. Rotate logs and bound disk usage.

Activation transaction: stage new artifacts/config -> schema/hash validation -> drain -> test on candidate -> approve -> atomic version pointer -> start -> readiness and compatibility smoke test -> if failed, restore old pointer and verify known-good service. Never overwrite the only known-good binaries/configs. Update upstream components independently; requalification invalidates affected evidence when model, runtime, driver, OS, memory, context, tokenizer or settings change. Keep rollback artifacts until next stable release. Offline runtime after installation; no unsolicited updates or internet inference.

# 09 / Test matrix and benchmark protocol

| Gate (from v1.0) | Required evidence |
|---|---|
| G0 Install | Clean Windows install, hashes, doctor, repeat install, rollback |
| G1 Worker | 8K/16K populated context; 30 prompts; no OOM; provisional sustained decode >=15 tok/s |
| G2 API | 100 streaming/nonstreaming/tool cases; >=98% valid tool arguments; zero duplicate actions or fabricated success |
| G3 Architect | Safe 16K alongside real development workload, no sustained OS paging/thermal throttle; demonstrable difficult-task advantage or remain disabled |
| G4 Coding | >=12 reproducible repository tasks; compare worker-only, architect-only and combined; actual regression tests |
| G5 Reliability | 8-hour mixed-workload soak; zero uncontrolled OOM/orphan/corrupted state; fault injection |
| G6 Security | Unauthorized routes rejected; redaction, no arbitrary launch, network boundary, rollback |

**Baseline order:** direct llama.cpp -> its native router -> stock llama-swap + direct runtime -> add ALIE only for proven gap -> challengers when required. Run equivalent workloads and repeat performance tests >=3 times. Use same weights, template, prompt, context, sampling and seed where supported; document differences, cold/warm and populated context. Quant comparison is a separate experiment. Collect TTFT, prefill, ordinary decode (not speculative acceptance rate), task wall time, switch latency, memory peaks, hard faults, SSD IO, temperature, tool validity, correctness and regression count. Include WSL idle and representative build pressure. Report variance and failed runs.

**Fault fixtures:** invalid key, stale resource snapshot, startup timeout, busy-model eviction attempt, two simultaneous requests, queue cancellation, hung child, child spawning grandchildren, controller crash/restart, truncated SSE, invalid tool arguments, stalled network, occupied port, low disk, corrupted artifact, changed template, unexpected runtime update, interrupted install. Include state transition assertions, resource recovery and no duplicate tool side effects. Use simulated runtime in CI for deterministic faults; run separate Windows-native and RTX 3060 suites on target. CI green is not GPU qualification.

**Competitive criterion:** no correctness/security regression; demonstrate at least one material gain over strongest stock baseline (safer resource admission, better difficult-task success, lower switching/task time or less manual setup). Provisional warm-path overhead <5% median end-to-end on identical workload. If stock meets all requirements, ship curated profiles and qualification toolkit rather than a redundant permanent service.

# 10 / Implementation work packages (dependency order)

| ID / owner | What to build or integrate | Depends / acceptance |
|---|---|---|
| M0.1 Source audit | Required upstream clones, pins, licenses, inspect Windows paths; document exact gaps | First; no production code until audit evidence |
| M0.2 Build audit | Reproducible Windows build and release checks, toolchain and source-to-binary evidence | M0.1; containment and auth probes |
| M1.1 Baseline | Direct worker runtime, hardware measurements and smoke tests | M0; G0/G1 |
| M1.2 Lifecycle | Stock swap exclusive group, compare native router, cancellation/security tests | M1.1; identify concrete gaps |
| M2.1 Core | Schemas, lock manifest, artifact registry, doctor, result store | M1; unit/contract tests |
| M2.2 Policy | Minimal hook/edge only if needed; leases, token accounting, fresh budgets, strict containment | M2.1; G2/G6 |
| M2.3 Deployment | Verified install, config rendering, atomic rollback, logs/runbooks | M2.1–2; G0/G6 |
| M3.1 Architect | Qualify complete 35B files and 8K/16K profiles, baseline before speculation | M2; G3 or disabled |
| M3.2 Challengers | Compare tandem/RustingStrata and alternative quant only for measured gap | M3.1; parity, licensing and regression tests |
| M4.1 ZCode | Verify SSH, BYOK, tools, per-agent model assignment and handoffs | M2; G2/G4 |
| M4.2 Workflow | Phase grouping, scoped worktrees, escalation and combined-task comparison | M3/M4.1; G4 |
| M5 Release | Eight-hour soak, induced pressure, crash recovery, security and reproducible installer | All applicable gates; G5/G6 |

Each package needs a scoped diff, upstream attribution, tests, measured evidence, known blockers and rollback plan. Keep PRs small and reviewable; no feature declared done merely because mocked tests pass. The user need not write the code; implementation work should be done by the coding agent in subsequent execution sessions. Actual target Windows/CUDA runs require access to the desktop; do not invent measurements or mark gates passed remotely.

**Stop rules:** if M1 proves stock meets requirements, do not build edge; if 35B fails G3, retain qualified worker and report why; if upstream patch changes API/quality, reject until parity; if both candidate backends fail, stop rather than silently swap to cloud. Freeze RTX 3060 before expanding hardware tiers.

# 11 / Source register and open decisions

Prior documents: ALIE_RTX3060_Revised_Architecture_v1.0.pdf (functional requirements and G0–G6); ALIE_RTX3060_Implementation_Architecture_v1.1.pdf (reuse decisions and source audit); local-ai-engine-v0.1.zip (historical prototype, code inspected). Keep originals unchanged.

Current public source references (reviewed 13 Dec 2026; mutable branches, not frozen releases):

- llama-swap repository: https://github.com/mostlygeek/llama-swap
- Config, group/capacity routing and auth: https://github.com/mostlygeek/llama-swap/blob/main/docs/config.example.yaml
- Lifecycle source: https://github.com/mostlygeek/llama-swap/blob/main/internal/process/process_command.go
- Startup source: https://github.com/mostlygeek/llama-swap/blob/main/llama-swap.go
- llama.cpp server and template/token APIs: https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md
- MoE cache docs: https://github.com/ggml-org/llama.cpp/blob/master/docs/moe-cache.md
- GridCore: https://github.com/w512/GridCore
- ZCode model settings: https://zcode.z.ai/en/docs/configuration
- ZCode remote development: https://zcode.z.ai/en/docs/remote-development
- ZCode subagents: https://zcode.z.ai/en/docs/subagents
- ZCode workflows: https://zcode.z.ai/en/docs/workflow

Open gates: exact Windows version, SSD type/free capacity, CUDA driver and GPU UUID; pinned source retrieval and compile; strict containment and restricted routes; runtime hooks and complete context accounting; actual model files, licenses and hashes; actual ZCode compatibility; target-hardware benchmark. The proposed architecture is an integration blueprint, not a claim of superiority, production readiness or successful installation. No project repository has been created or modified here.
