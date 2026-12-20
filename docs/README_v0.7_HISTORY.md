# ALIE v0.7.0 — M4 hardening & M5 release acceptance

Upstream-first Windows RTX 3060 adaptive inference lab. llama-swap remains sole model lifecycle owner, llama.cpp the candidate native engine, ZCode the agent/tool execution owner. This release is **not production-qualified**. No model weights, native runtime binaries, actual GPU or live ZCode evidence are bundled.

## What's new

- M4 corrections: queued work expires while another request owns the lease; Windows case-insensitive duplicate scope paths and `.git` edits rejected; single-model containment checks aligned with dual lab; duplicate authorization and compressed request rejection.
- Authenticated health includes plan/host/epoch and unique service instance ID. Soak refuses restart, stale identity, missing usage and interrupted execution.
- M5 actual loopback security probe, checkpointed sequential dual-model soak runner, verified source release staging and offline selection/rollback, and hash-bound acceptance record assessment. No production promotion, automatic retries, tool execution or runtime startup through release selection.
- Regression tests include live TCP disconnect and follow-up rejection, negative HTTP route/auth checks, restart and identity mismatch, artifact tampering, stale release selection and rollback. Physical gates remain outstanding.

## Documentation and usage

- [M5 release, security, soak and acceptance runbook](docs/M5_RELEASE_ACCEPTANCE.md)
- [M4 multi-agent lab and ZCode integration](docs/M4_MULTI_AGENT.md)
- [M1–M3 live lab and upstream build](docs/M1_M2_M3_LIVE_LAB.md)
- [M3 architect qualification](docs/M3_ARCHITECT_QUALIFICATION.md)
- [v1.2 wiring](docs/ALIE_Master_Wiring_Blueprint_v1.2.md) and [v1.3 interface audit](docs/ALIE_Interface_and_Dataflow_Audit_v1.3.md)
- [M5 engineering audit](audit/M5_REVIEW.md) and [test results](audit/test-result-v0.7.txt)

```sh
python -m pip install -e '.[test]'
python -m pytest -q
python -m alie.cli --help
```

On Windows use `scripts/prepare-v05.ps1` for environment and pinned source preparation; read the existing build and lab instructions. It does not launch inference or download model weights automatically. The candidate pins and physical builds have not been qualified here. Use M5 runbook after real single and dual trials; retain one exclusive generation lease. The exact model files and context settings are still subject to measured resource qualification. Do not expose the lab publicly or advertise fake context sizes to ZCode. No default cloud fallback.

**Outstanding:** actual acquisition/compilation, physical Windows process containment, WDDM/shared-memory telemetry and admission, model fit and optimization on the RTX 3060, alternative runtime adapters, actual ZCode remote/context/tool behavior, physical failure injection and eight-hour soak, coding benchmarks, real update/rollback and final independent security review. M5 software tools do not clear these gates.
