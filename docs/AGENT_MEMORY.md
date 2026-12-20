> **v0.13 update:** See [current deployment guide](DEPLOYMENT_V013.md). Historical capability and pending-work statements below refer to earlier releases and are superseded where explicitly described.

# ALIE v0.11 — Managed agents and durable workflow memory

Status: local operator-owned lab, not production-qualified. Upstream llama.cpp performs inference; llama-swap owns residency; ZCode or an approved external client owns tools, repository permissions and orchestration. The optional managed client owns its own context and checkpoints. Never run both context managers on the same conversation. No automatic cloud fallback, shell execution, or multi-tenant security claim.

## Installation and startup

Use the same `scripts/Setup-ALIE.ps1 -InstallToolchains -ReviewedUpstream` as v0.10.2, from the new extracted source. The existing `%LOCALAPPDATA%\ALIE\v0.10` work directory is intentionally reused. The worker launch command remains unchanged. For the optional architect, first install with `-Architect qwen4-iq4xs` (or another catalog option), independently qualify both models and prepare measured `worker-peaks.json`, `architect-peaks.json` and reviewed `architect-settings.json`. See INSTALL.md and M3/M4 documents. The following is only for an operator who has actually performed those trials; it does not grant production permission:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\scripts\Start-ALIE.ps1 -Peaks .\worker-peaks.json -Context 8192 -ReviewedBudgets -Architect qwen4-iq4xs -ArchitectPeaks .\architect-peaks.json -ArchitectSettings .\architect-settings.json -ReviewedSingleModelTrials
```

The launcher checks the exact successful setup receipt, expected architect manifest, reviewed positive cold resource budgets for both models and current host preflight. It builds the existing dual lab spec, launches the existing llama-swap lifecycle manager and does not start a second runtime manager. The setup `-StartLab` convenience still starts only the worker. Do not invent resource measurements to pass the guard. Windows startup remains untested in this environment.

## Managed client: single agent or a team

In an isolated lab with a running gateway, set `ALIE_LAB_KEY` privately for this terminal, or let the client prompt. Invoke the installed venv Python from the repository directory (adjust `-Work` path if customized):

```powershell
$py = Join-Path $env:LOCALAPPDATA 'ALIE\v0.10\venv\Scripts\python.exe'
$db = Join-Path $env:LOCALAPPDATA 'ALIE\agent-memory\workflow.sqlite'
& $py -m alie.agent_cli --db $db --command .\config\agent-create.example.json
& $py -m alie.agent_cli --db $db --command .\config\agent-append.example.json
& $py -m alie.agent_cli --db $db --command .\config\agent-advance.example.json
```

Examples assume a NEW database and the exact revisions 0, 1; after each mutation use the returned revision. All commands take a JSON file and return JSON to stdout. The API key is not stored in the checkpoint DB. Store this DB in an operator-private directory, not a repository, synced folder, or shared drive. On Windows restrict the directory ACL to the operator. On POSIX new database files are created with mode 0600. SQLite payloads and JSON exports are **plaintext**, can contain proprietary code, tool results and personal data, and are not encrypted or safe to share. Do not include secrets in prompts or tool results. Backup only while no managed client is running, using SQLite's backup mechanism or a consistent offline database copy; do not copy only a live DB file. Archived messages remain in the database. This version does not implement secure deletion or multi-tenant ACLs.

### JSON commands

Common fields: `action`, `workflow`, `agent` (except overview), and `revision` for mutations. IDs are 1–64 ASCII letters/digits/underscore/hyphen. Names scope agents within a workflow, not across workspaces. Create config is immutable: model alias, system instruction, context limit, maximum output tokens, tool schemas and dependencies. Existing-only, same-workflow dependencies make the graph acyclic. Independent agents can run as concurrent local clients; the gateway serializes GPU work. Dependent agents only see explicitly approved completion summaries and artifact hash references, not other agents' private histories. Hashes are evidence references, not proof of a tool execution. Tools are not automatically executed by this client.

| Action | Extra fields | Semantics |
|---|---|---|
| create | config | New independent context, revision 0 |
| get | none | Current checkpoint; may contain sensitive data |
| append | revision, content | Append a user message only after previous answer |
| run | revision | One non-streaming inference, persists intent before network call |
| advance | revision | One safe step: run, propose compaction, or return waiting/recovery action |
| tool-start | revision | Persist approved external tool intent; no execution |
| tool-result | revision, operation, content | Record exact observed result; structured JSON encoded as tool content |
| uncertain | revision, operation | Mark interrupted inference/tool operation unknown |
| reconcile | revision, operation, note | Operator reconciles uncertain inference; cannot replay uncertain tools |
| complete | revision, completion (summary and evidence SHA-256 list) | Operator-completed task; permits downstream dependencies |
| compact-plan | revision, keep | Select complete older turns and return source IDs/digest |
| compact-propose | revision, keep | Ask local model to produce a JSON summary proposal without tools |
| compact-apply | revision, keep, source_hash, summary, reviewed:true | Atomically archive exact old messages and apply reviewed summary |
| export | none | Current checkpoint and verified archives |
| events | after, limit | Bounded journal of revisions, state hashes, intent/commit metadata |
| overview | workflow only | Dependency status, action hints, context usage and operations |

`run` and `advance` are non-streaming managed-client operations, deliberately separate from the ordinary streaming API. Model-generated reasoning traces are not persisted as hidden history. Assistant text and validated tool calls are stored. Tool execution is external: call `tool-start` only after approval; execute exactly once under the external client's permission controls, then record the actual result with the returned operation ID. If a process disappears after dispatch, `IN_FLIGHT`/`TOOL_IN_FLIGHT` remains durable. No automatic retry. Inspect actual tool/Git/OS state; only a verified external result resolves an uncertain tool. A failed request cannot be treated as a successful tool operation. External side effects are not transactionally atomic with SQLite; this is intentional conservative reconciliation, not exactly-once execution.

## Context and compression

The gateway accepts optional authenticated `X-ALIE-Context-Limit` (strict positive decimal) and `X-ALIE-Operation-ID` (32 lowercase hex). The limit may only reduce the profile context, and native rendered prompt count + reserved output must fit before generation. The operation ID is stored in the current service ledger; duplicate submissions are refused within that ledger. It is not a global replay key across fresh trial directories. Ordinary OpenAI requests need neither header. The managed client stores operation intent first and never blindly retries. Inspect the current checkpoint and `python -m alie.cli ledger-operation --db <trial>/lab.sqlite --operation <id>` for a matching service ledger record; don't infer external tool execution from a successful inference record.

Compression is intentionally reviewable and lossy only in *active* context. `advance` proposes compaction after prior token usage plus output reserve approaches 80% of configured context, if complete older turns exist. A known native context rejection instead advises compaction or an explicit context replan. No summarizer output is trusted automatically. The model returns a strict JSON object with `facts`, `decisions`, `open_tasks`, `risks` arrays of `{text,sources}` and `omitted` array of `{source,reason}`. All source IDs must be referenced or explicitly omitted, not both. This is structural coverage, not semantic truth; operator must review against raw source. Model output must finish normally and parse as JSON; no Markdown-fence stripping or fabricated fallback summary. If too much history exceeds the summarizer budget, increase `keep` to compact a smaller old prefix. If a single oversized input cannot fit, replan explicitly; do not truncate system/tools. `compact-apply` requires exact source digest, revision and smaller archive-replacement byte size; native token admission still applies on the next inference. Full original messages and previous summary are atomically retained, and exported archive hashes are checked against the event journal. Recent complete turns and pending tools are never split. System instruction and tool schemas remain unchanged. Memory is historical untrusted data merged into the first user turn; no summary acquires system-level authority.

Logical storage caps: 2 MiB current checkpoint, 64 MiB per workflow (including archives and event payloads), 256 MiB database logical payload, 10,000 events per workflow, 32 workflows, 64 agents per workflow. These are logical limits, not filesystem allocation guarantees; SQLite overhead can be larger. If reached, stop, export evidence and start a reviewed new workflow/database. Event metadata is hashed, not signed; it detects ordinary accidental changes, not a privileged attacker who modifies both DB and journal. No credentials or prompt text in gateway scheduling ledger. Agent database and runtime ledger are separate. Explicit `export` is not a full database restore/import utility.

## Scheduling, cache and concurrency

The resident exact execution profile is preferred only among queued requests that may safely be bypassed. A request may be bypassed at most twice; once queued for five seconds it cannot be skipped. Queue TTL remains 180 seconds and active work is not preempted. A long active inference can still make another request expire; this is not an absolute wall-time completion guarantee. No concurrent model residency is introduced. An interleaved worker/architect/worker socket-double test now executes worker/worker/architect with one rather than two unloads; old fairness/eviction/quarantine tests remain. `/health` adds resident alias, switch count, completion and context-rejection counters. No prompt cache is persisted on disk by ALIE. Native slot-local prefix reuse is used; host RAM prompt cache remains disabled (`--cache-ram 0`) to avoid consuming constrained host RAM. Stable system and tool prefixes help but do not guarantee reuse. Current native CPU experiment (see audit) demonstrated variable partial-prefix reuse, including zero Qwen4 reuse after changing a question. Exact-repeat reuse was observed. Physical throughput and memory benefits remain unmeasured.

The production-facing gateway retains one generation lease, one slot and one resident model. `native-parallel-probe` is a separate experiment against an operator-supervised isolated native server (not port 8090/8091). It checks two visible slots, authentication, per-slot token budgets, unique completions, actual overlap observation and final idle. Use `--isolated-lab --reviewed-budgets` and a JSON array of two distinct prompts. An isolated native two-slot CPU fixture passed. This cannot authorize RTX 3060 parallel inference; it lacks physical WDDM/shared GPU budget, workload quality and cancellation qualification. Do not open native ports to the network. No cross-agent KV isolation guarantee beyond the single trusted operator, and no disk slot saving. ZCode's native BYOK/subagent behavior, context compaction and actual full models still require physical validation.

## Research sources and reuse decisions

- https://docs.langchain.com/oss/javascript/deepagents/overview — isolated subagents and history summarization; adopted pattern, no new framework dependency.
- https://github.com/langchain-ai/docs/blob/main/src/oss/langgraph/functional-api.mdx — checkpoint boundaries and side-effect isolation; adopted conservative explicit reconciliation instead of auto-replay.
- https://docs.vllm.ai/en/latest/features/automatic_prefix_caching/ — prefix reuse principle; no vLLM runtime dependency.
- https://docs.vllm.ai/en/stable/usage/security/ — cache isolation is a separate security property.
- https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md — native slots and caching; exact supplied pinned source independently inspected, including server-context.cpp and server-task.cpp/h.
- https://zcode.z.ai/en/docs/subagents and https://www.zcode.network/en/docs/configuration/ — client owns subagent contexts; compaction thresholds version-dependent. No invented per-agent headers in ZCode.

## Acceptance

Run actual single-agent multi-turn coding, tool crash/reconciliation, restart from checkpoint, dependency work with verified Git artifacts, compression semantic retention tests, cache A/B on identical tasks, physical worker/architect switching, WDDM and shared GPU pressure, real ZCode compatibility and eight-hour soak. The upstream compiled CPU fixtures have random weights: they establish protocol/cache/slot behavior only, not quality. No model weights or personal data are included.

## v0.12.1 safety update

Do not reuse a knowledge or admission SQLite file as agent state. Tool-call identity checks include verified compacted archives. A response ending with `length` cannot be marked complete and cannot release dependent agents; supply an explicit continuation or replan. Archive checks are bounded by the existing storage quotas, not an unlimited-history performance guarantee. Managed knowledge execution records uncertainty if result persistence fails. The independent ZCode conversation path is unchanged.

## v0.13.1 audit corrections

The `tool-deny` operator action returns a structured denied tool result without creating an external execution intent. Include `workflow`, `agent`, current `revision`, and `reason`. Never use denial to clear an already-started action. Checkpoint loads now require the compaction event and archive revision inventories to agree, including the latest summary pointer; missing archive rows fail closed. Archive payloads are checked when read/exported or inspected for earlier tool-call identities. Preserve and restore the complete database together, not selected tables.
