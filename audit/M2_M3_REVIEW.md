# v0.4 audit and evidence status

## M2 findings fixed

- A race allowed two `run_granted` callers to observe `ADMITTED` simultaneously and both execute `prepare`. A transaction now claims `PREPARING` before adapter calls; losers cannot reconcile or release the winner's lease. Direct dispatch requires preparation; cancel and restart include the new state.
- A cancelled request could race into preparation or generation. The simulator checks before prepare and the atomic dispatch refuses cancellation; actual in-flight cancellation still requires the live lifecycle seam.
- Derived dataclass fields could diverge from the canonical profile record; policy checks now validate identity before applying context or request constraints.
- Nonfinite/negative/oversized times in ledger admission were not rejected consistently. Monotonic inputs are validated; very large integers no longer reach `math.isfinite` before range checks.
- Noncritical pressure previously triggered the same exception as critical pressure despite a distinct drain verdict. The simulator now lets the current generation finish while the lease blocks the next request; independent live resource monitoring is still required.

## M3 source review (13 Dec 2026)

Candidate publisher files and exact bytes/hash are in `alie/architect.py`. Current-main pointer observations are not a substitute for pinned retrieval; revision-specific raw URLs were unavailable in this session. Source URLs:
- https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/tree/main/UD-IQ4_XS
- https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/tree/main/UD-IQ3_XXS
- https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF/commit/9bf175881f7277a5721b020e78d42b0983b07cb1
- https://huggingface.co/ornith-ai/Ornith-1.5-35B-A3B-GGUF/tree/main
- https://huggingface.co/ornith-ai/Ornith-1.5-35B-A3B-GGUF/commit/12393612fd4f730ff5aadc23e9b8f9648aa49ceb
- https://github.com/ggml-org/llama.cpp/blob/v1.1.1/docs/moe-cache.md (tagged cache and tuner documentation)
- https://github.com/ggml-org/llama.cpp/blob/master/docs/moe-cache.md (newer direct I/O feature; not evidence of tagged binary capability)
- https://github.com/ewhacc/tandem.cpp (alternative; not compiled or selected)

The existing source lock is preserved. Both source acquisition attempts in v0.4 failed (`acquisition-v0.4.json`). No binary builds or model files have been acquired. New artifact checks, tuning plans, ranking and evidence gates use local records; tests are synthetic, including any simulated fixture labeled physical to exercise positive assessment logic. These are NOT physical measurements. No live runtime admission path is enabled. No new agent framework or second lifecycle owner has been added.

## Remaining risk

M2 live execution remains blocked on pinned source/build, actual Windows telemetry, Job Object proof, host-wide singleton, authenticated native seam, cancellation/reconciliation, atomic deploy/rollback. M3 additionally needs physical populated-context trials, real coding fixtures, raw evidence review and a stable 16K architect advantage. All result objects remain advisory and production approval false. No quantization superiority, speed or model viability is asserted.
