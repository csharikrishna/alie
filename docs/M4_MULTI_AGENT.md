# M4 — Dual-model lab and ZCode integration contracts (v0.6.0)

**Scope:** RTX 3060 Windows host, one exclusive generation lease, one llama-swap instance, one llama.cpp runtime process at a time. This release extends the lab, not the production activation gate. All previous M0–M3 physical gates remain mandatory. No GPU, ZCode desktop, SSH/WSL session or pinned upstream executable was available here; all new network tests use simulated upstream HTTP servers. No cloud fallback or tool execution is implemented by ALIE.

## Wiring and ownership

| Boundary | Owner / contract |
|---|---|
| ZCode → ALIE `GET /v1/models` | Only aliases configured in this immutable isolated trial; production approval remains false. |
| ZCode → ALIE `POST /v1/chat/completions` | Text-only closed request schema, bearer auth, exact model alias. No phase inferred from prompt. |
| ALIE → SQLite | One FIFO lease for both aliases, plan digest bound to both immutable profile IDs, request binding recorded separately; no prompt stored. |
| ALIE → swap `POST /api/models/unload/:model_id` | Only while holding the lease; prior model must be idle. ACK is not proof. |
| ALIE → Windows Job Object | For physical dual lab require one owned manager and no native listener before cold-load; require exactly manager plus native server after prepare and completion. Any unproven state stops the entire supervised trial. |
| ALIE → swap `POST /upstream/:model_id/v1/chat/completions/input_tokens` | Under exclusive lease; route owns cold loading; no alternative model loader. |
| ALIE → native `GET /health`, `/v1/models`, `/slots` | Confirm alias, authentication, readiness, actual context and idle; check global headroom before load and before dispatch. |
| ALIE → swap `POST /v1/chat/completions` | Preserve exact requested alias and validated output; no replay, no automatic model replacement. |
| ALIE → client SSE | Hold tool/finish fragments until complete validation, native idle and ledger reconciliation. Failure does not send `[DONE]`. |
| ZCode → workspace | Owns actual tools, approvals, Git worktrees, phase execution, task state. ALIE does not run agent-generated shell commands. |

Both native model definitions use the same fixed private port and common runtime credential, the same exact pinned runtime/swap artifact set and one exclusive group. On a transition, ALIE asks llama-swap to unload the prior model, waits for process-tree proof, rechecks cold headroom, then uses the existing token-counting preparation seam. A warm request reuses its resident model and rechecks warm/decode budgets. A global watchdog observes active and idle periods. On failure, quarantine the lease and stop the contained lab; do not attempt a new load, replay or recovery behind the client's back. The Windows process-count policy is deliberately conservative and must be checked against pinned launcher behavior. It may reject a valid wrapper process topology; don't bypass it. It is not an adversarial local-process security boundary.

## 1. Preflight and dual lab launch

First finish individual worker and architect trials using `docs/M1_M2_M3_LIVE_LAB.md`. Obtain exact verified manifests, host-specific profiles with measured incremental peaks, source/build provenance, tool parity and containment evidence. Both profiles must use the same host fingerprint and runtime artifacts. WDDM and physical qualification remain incomplete, so this is explicitly an isolated lab only; the confirmation flags are operator attestations, not proof or automated certification. If either model cannot fit with reserve, do not run the dual trial. Never substitute smaller weights under the architect alias.

Use a new private directory, under appropriate Windows ACLs; no public/LAN access. Create a `dual-spec.json` containing the two previously prepared complete records (not filename strings). Example structure in `config/dual-spec.example.json` uses intentional null placeholders and cannot start a server. `settings` and `candidate` must be null for worker; architect uses exact `m3-catalog` candidate and settings used to create its profile. Ensure both manifests refer to the same reviewed runtime binaries and DLLs. The renderer rechecks all hashes/paths. Staging subfolders are not independent launch configurations.

```powershell
$py = '.venv\Scripts\python.exe'
& $py -m alie.cli serve-dual-lab --root C:/ALIE/artifacts --spec C:/ALIE/dual-spec.json --state C:/ALIE/dual-lab-001 --gpu GPU-YOUR-UUID --isolated-lab --reviewed-upstream --reviewed-single-model-trials
```

The command prints a freshly generated private API key. Use another terminal to run:

```powershell
& $py -m alie.cli m4-probe --port 8090 --report C:/ALIE/dual-lab-001/m4-probe.json --isolated-lab
```

The sequential protocol probe requests worker text, worker tool, architect text, architect tool and worker text. It stops on the first failure. The test tool is synthetic; no generated tool is executed. Wall times include all switching, prefill, generation and reconciliation. This is not proof of engineering quality, GPU provenance, or a speedup. Reported model identities and the ledger's execution-profile binding allow independent reconciliation. Inspect global telemetry, process counts, actual NVIDIA memory and exact runtime logs using privacy-preserving configuration. Confirm no unmanaged processes or listeners remain after termination. Use existing M3 evaluators on actual matched repository results, not these protocol probes.

## 2. Native ZCode role export

Only after the isolated API passes on the target PC, validate the remote client boundary. Official ZCode docs support custom Chat Completions providers and model-fixed Markdown subagents. Create a local provider via Settings, with the lab endpoint (after approved secure connectivity verification) and both model aliases. Keep the private key out of Git. The Windows lab binds only `127.0.0.1`; use an appropriately authenticated tunnel or verified WSL mirrored networking after testing the actual client/server direction. Do not forward private swap/native ports. Do not enable permissive firewall rules. Verify actual remote `pwd`, host, Git and tool execution on a disposable repository.

**Context compatibility warning:** the current ZCode documentation describes a roughly 13K compaction buffer plus output reserve. A nominal 8K context can be too small even before tools; 16K with 1K output may leave only roughly 2K before compaction. Do not inflate the advertised context or silently truncate prompts. Turn off smart configuration, set each model's actual context/output, disable unsupported inputs/parameters, inspect tool schemas and reasoning mapping. Determine if this installed ZCode release supports practical compact-context use; if not, stop and qualify a larger context or use an alternative client/manual phase selection. A live ZCode connection remains unverified.

Save one temporary custom agent per model in ZCode and inspect the actual `model` field in its Markdown frontmatter. Use those exact values in a private bindings JSON. The exporter expects both IDs to share a prefix and end in their exact local aliases; if the installed release uses different encoding, stop and qualify the exporter rather than guessing. Check the tool identifiers in the installed client. The current generator only accepts the explicitly reviewed canonical Read, Grep, Glob, Edit and Write IDs. No terminal, network, MCP or nested dispatch is granted to these role definitions. Actual enforcement is the client's responsibility; prompts are not a sandbox. Primary agent may execute approved tests through its own permissions.

```powershell
& $py -m alie.cli m4-export-agents --bindings C:/ALIE/zcode-bindings.json --tools config/zcode-tools.example.json --out C:/ALIE/zcode-export
```

Review the output (especially provider IDs and tool allowlists), then install the seven generated `.md` files into a disposable project's `.zcode/agents/` folder without overwriting existing agents. Keep project instructions in root `AGENTS.md`; append the reviewed workflow rules rather than replacing user instructions. Start a new session or use ZCode's `/reload` as documented. Verify each agent actually uses its configured provider/model. Dynamic workflows must be tested on the installed version; the generated JSON plans are ALIE advisory contracts, **not native ZCode executable workflow scripts**. Use explicit foreground dispatch initially. No parallel dispatch or two writers sharing a workspace.

| Role | Fixed alias | Permissions in exported definition |
|---|---|---|
| alie-explorer | local-worker | read/search |
| alie-architect | local-architect | read/search |
| alie-implementer | local-worker | read/search/edit/write; limited to approved scope by primary agent and worktree policy |
| alie-tester | local-worker | read/search; primary runs authorized tests |
| alie-debugger | local-architect | read/search |
| alie-reviewer | local-worker | read/search |
| alie-auditor | local-architect | read/search |

## 3. Phase and handoff contract

Routine: discover → implement → test → review, all worker. Complex: discover (worker) → plan (architect) → implement + test (worker) → audit (architect). Primary agent should remain worker, group same-model tasks and avoid frequent switching. Native orchestration can add primary turns; actual switch counts must be measured, not assumed. On an evidence-backed implementation/test failure: one bounded worker repair, then a single architect diagnosis and final worker implementation/test attempt. Unknown or blocked outcomes require manual reconciliation. If architect unavailable, stop or request an explicitly approved simpler workflow; no silent downgrade or cloud route. Complete review requires human/primary verification, not just a JSON field.

`m4-next` validates a bounded ordered history and returns the next recommended phase. It never invokes ZCode, executes commands, retries mutations, runs models or writes project files. Save the handoff array in a private client workspace, not in gateway telemetry. A successful handoff must cite evidence; hashes establish chain integrity only if independently anchored and actual artifacts verified. No claim made by an agent is automatically trusted. Record the exact base commit once, preserve objective/scope/constraints/review criteria across the chain, and maintain one writer or separate worktrees. The allowed path checks are lexical validation, not filesystem sandboxing. Reconcile actual Git diff and observed test logs before advancing. Example first handoff in `config/handoff.example.json` is synthetic and not test evidence.

```powershell
& $py -m alie.cli m4-next --kind complex --history C:/ALIE/task-handoffs.json --architect-available
```

Schema fields: `schema`, `task`, `phase`, `alias`, `base_commit`, `parent_hash`, `status`, `summary`, `files`, `evidence` (kind + SHA256), `attempt`, `objective`, `constraints`, `allowed_paths`, `attempted_changes`, `test_commands`, `observed_exit_codes`, `remaining_issues`, `review_criteria`. `parent_hash` is SHA256 of the prior canonical JSON handoff (`alie.common.digest`), null at first step. `attempt` starts at 0; planner controls bounded repair transitions. `passed`, `failed`, `blocked`, `unknown` are the only statuses. Test success needs a test-log reference and zero observed exit codes for each command. Read-only phases cannot claim writes; attempted changes must be within allowed paths. Evidence content and exit code claims remain subject to actual independent verification. Do not include credentials, PII, or raw proprietary prompts in shared reports.

## 4. Acceptance gates

- M0/M1/M2/M3 physical qualification, including true WDDM budget and shared-memory/SSD metrics, remains outstanding. No production promotion.
- Build and run exact upstream releases on Windows, validate unload route, process topology, key forwarding, native token count and real tool stream formats. Physical cold/warm/switch times and context budgets must be measured.
- Prove ZCode custom provider handshake, actual API request schema, configured aliases, subagent tool allowlists, remote workspace and execution locality, context/compaction compatibility, approval behavior, and no hidden cloud fallback. Inspect actual local requests with redacted metadata only; don't enable persistent captures.
- Use a disposable repo and identical revision for worker-only, architect-only and multi-agent evaluations. Verify tests, actual diffs, valid tool calls, duplicate tool operations, context endurance, total completion time, model reloads and actual peak memory. Simulated fixtures are not enough.
- Complete physical failure injection (interrupted SSE, disconnect, failed eviction, memory pressure, stale process, incorrect alias), and M5 soak, rollback and installation before production use.

References reviewed 13 December 2026:
- ZCode custom providers and compaction: https://zcode.z.ai/en/docs/configuration
- Subagent model and tool configuration: https://zcode.z.ai/en/docs/subagents
- Dynamic workflows: https://zcode.z.ai/en/docs/workflow
- Tagged llama-swap management routes: https://github.com/mostlygeek/llama-swap/blob/v282/README.md
- Tagged llama.cpp server contracts: https://github.com/ggml-org/llama.cpp/blob/v1.1.1/tools/server/README.md
