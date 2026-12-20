# ALIE v0.6.0 — M4 dual-model lab and ZCode integration

Windows RTX 3060-first adaptive inference platform. Reuses llama-swap as sole model lifecycle owner and llama.cpp as native inference runtime. This is an **isolated lab release**, not a qualified production deployment. No inference binaries, model weights, actual ZCode installation or physical CUDA evidence are included.

## New in v0.6

- Dual aliases in a single authenticated API, one immutable plan, one durable FIFO generation lease. Model-specific profile binding persists in SQLite without prompts.
- Explicit upstream unload followed by proof of eviction and cold admission; warm/decode headroom checks; exclusive native process proof for dual Windows trials. Unknown completion/eviction fails closed and quarantines the service.
- Seven native ZCode subagent definition exports with explicitly supplied provider model bindings, limited canonical tool IDs and foreground-only roles; no second agent framework or automatic installation.
- Routine/complex phase plans, bounded escalation, hash-chained structured handoffs, scope and observed test result validation. Advisory only; actual dispatch, tools and permissions remain ZCode's responsibility.
- Dual-model network smoke probe for both aliases and switching, plus tests over actual loopback HTTP with upstream doubles.
- All historical tests retained. M4 is not physically qualified. Source acquisition remains blocked here; no upstream checkout, actual CUDA run or native ZCode integration was completed.

## Documentation

- [M4 wiring, Windows runbook, ZCode setup and acceptance gates](docs/M4_MULTI_AGENT.md)
- [M1–M3 live lab and preparation instructions](docs/M1_M2_M3_LIVE_LAB.md)
- [M3 model qualification](docs/M3_ARCHITECT_QUALIFICATION.md)
- [v1.2 wiring specification](docs/ALIE_Master_Wiring_Blueprint_v1.2.md)
- [v1.3 interface and dataflow specification](docs/ALIE_Interface_and_Dataflow_Audit_v1.3.md)
- [M4 engineering audit](audit/M4_REVIEW.md)
- [Historical v0.5 README](docs/README_v0.5_HISTORY.md) (historical only)

## Test and inspect locally

```sh
python -m pip install -e '.[test]'
python -m pytest -q
python -m alie.cli --help
```

On native Windows, `scripts/prepare-v05.ps1` installs the test/Windows/download dependencies and attempts pinned source acquisition. Read the original lab runbook; no automated physical execution or model downloads happen in the preparation script.

New commands: `serve-dual-lab`, `m4-probe`, `m4-export-agents`, `m4-next`. The first requires explicit lab, upstream and single-model-review attestations. It remains LAB_ONLY, fails closed on global resource pressure, and does not authorize production. Follow M1–M3 prerequisites before attempting this on the RTX 3060. No public exposure, arbitrary execution, cloud fallback, or unsupported quantization flags are enabled.

**Important ZCode compatibility risk:** the currently documented automatic compaction buffer is approximately 13K tokens plus output reserve, larger than our 8K initial context. Qualify actual installed client behavior with measured context and exact tool schema before using the full agent workflow. Do not fake context sizes. See M4 runbook.
