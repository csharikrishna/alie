# M6 — Source review and upstream integration corrections

## Scope and provenance

Input: `ALIE_Upstreams_20261213_133408_lightweight.zip`. 15 snapshots, 13 repositories, 62,028 regular files belonging to snapshots, 1,348,327,385 bytes. See `config/upstream-snapshots.json` for all reported commits, per-tree content SHA-256, license file hashes and known gaps. The original upload is separately retained; this release does not redistribute the 473 MB source archive. Content hash checks do not independently authenticate commit identity. No attempt to reconstruct absent files from a different revision was made. This is a targeted review of architectural seams, not a line-by-line audit of 62,028 files.

## Source review and reuse decisions

| Snapshot(s) | Source inspected | Finding and disposition |
|---|---|---|
| llama.cpp-pinned | `tools/server/server.cpp`, `server-context.cpp`, `server-http.cpp`, `server-task.cpp`; `common/arg.cpp`; `src/llama-moe-cache.cpp`; `tools/mtmd/CMakeLists.txt` | Chat counting uses the OAI chat parser and tokenization. Health intentionally public; models/slots protected by API middleware. Stream finish, usage chunk and DONE are distinct. Native CPU MoE/cache options present. Keep baseline. Missing source prevents build. |
| llama.cpp-current | Same route/argument files; `src/llama-moe-cache.cpp`; `docs/moe-cache.md` | Windows `ReOpenFile` unbuffered overlapped reads plus env override `LLAMA_MOE_CACHE_DIRECT_IO`. First same-weight challenger, no foreign kernel patch. The control is for unpinned mapped experts; not guaranteed active on every model. |
| llama-swap-pinned | `internal/server/{server,api,apigroup,auth,metrics}.go`; `internal/process/{process_command,treecleanup_windows,runtime_windows}.go`; `internal/config/{commands,load,security}.go`; `internal/auth/grant/` | Reuse model-routed passthrough, serialized lifecycle, exact unload, Windows job and taskkill. `captureBuffer=0` disables capture; `metricsMaxInMemory=0` actually means 1000, not disabled. Source-level check corrected. Internal credentials restricted to inference/upstream/operator/exact aliases. `operator` remains broad on management routes, so private boundary essential. No duplicate supervisor. |
| llama-swap-current | `internal/process/process_command.go`, `internal/server/{server,api}.go`, route/config marker inspection | Relevant seams still present; no reason to move lifecycle pin until native integration passes. |
| tandem.cpp | `src/llama-moe-cache.cpp`, `README.md`, build files | Native cache fork; docs explicitly distinguish Windows page-cache misses from Linux fast SSD path. Upstream reported benchmarks are not our measured results. Second-line challenger, particularly if native current loses. |
| Betelgeuse | `README.md`, `docs/build.md`, `src/llama-model.cpp` | Qwen4 host-backed NVFP4/BasinKV path; README reports reference 3060/16GB results. Separate executable/profile, do not transplant KV implementation. Specialized native Inkling path Linux-only; Windows GGUF availability does not establish parity. |
| RustingStrata | `src/expert_cache.rs`, CUDA source layout, `README.md`, `LICENSE.md` | Expert placement, resize and eviction mechanisms; distinct Rust runtime. Custom license restricts resale of substantially the engine and requires attribution and same-license redistribution of substantial portions. Use separate reviewed binary only after legal/technical qualification; no source copying. |
| moe-cache | `patches/llama.cpp/README.md`, patch inventory, launcher layout | Plugin and patches target a different baseline (`b12969` / `74e7f...`). Patches require exact base verification. Existing native caching reduces need to merge; compare plugin only after stock measurements. |
| Strata | `engine/src/core/expert_cache.cpp` | Segmented CUDA VMM expert cache with allocation-retry controls. Separate runtime; native current challenger first. |
| PolyStrata | `engine/src/poly/cold_lut_cache.cpp`, `README.md` | File-backed cold LUT cache, atomic temporary-file publication and disk reserve checks. Separate runtime and quantization ecosystem; no incompatible format mixing. |
| ik_llama.cpp | `ggml/src/ggml-quants.c`, `ggml/src/iqk`, MoE prefetch source layout | Distinct quantization and kernel implementation. Candidate only for supported checkpoints, not a patch pool. |
| GridCore | `internal/scheduler/pressure.go`, scheduler/model/runtime source layout | Pressure hysteresis, load holds, eviction and workload priorities. Policies described in code are not Windows WDDM evidence. Keep one lifecycle owner and single initial lease; compare standalone if measured needs justify. |
| Plinth | `crates/plinth-engines/src/fit.rs`, `crates/plinth-hub/src/probe.rs`, engine adapter layout | Fit distinguishes mapped file-backed weights from private RAM; free-RAM unavailable may be warning rather than rejection. Useful advisory comparator; ALIE must fail closed for mandatory telemetry. Do not replace actual physical qualification with estimates or duplicate full runtime selection UI. |
| LocalAI | `pkg/model/watchdog.go`, README | Request tracking, LRU/size/group eviction, lifecycle methods. Not needed as a second lifecycle owner. Reference for recovery; consider standalone comparison if scope grows. |
| huggingface_hub | `src/huggingface_hub/{file_download,hf_api,_snapshot_download}.py` | Existing revision-aware library APIs used by `model_fetch.py`. Retain dependency; do not copy downloader. |

`audit/source-contracts-v08.json` binds inspected route/flag marker checks to file hashes. The 72 marker checks passed; this is corroboration of source presence, not API behavior testing.

## M6 implementation changes

- Offline `m6-import` verifies exact reviewed archive SHA-256 and manifest digest, safely extracts selected snapshots, validates entire file tree; actual uploaded ZIP imported for both pinned dependencies. `m6-check` detects source modifications. Source import is **not** Git verification and cannot activate a build.
- Corrected llama-swap license audit path (`LICENSE.md`). Added exact-commit checkout support for the current llama.cpp challenger and separate lockfile/build selection.
- Source-confirmed native current direct-IO recipe: current-only, cache enabled, `io=mmap` maps to `LLAMA_MOE_CACHE_DIRECT_IO=0`, `io=direct` maps to `1`; auto inherits runtime choice. Baseline refuses explicit overrides. The same model, cache and other settings must be used for paired experiments. Speculation and lazy loading remain gated.
- Private llama-swap grants replace root, exact aliases in dual trial, explicit slot flag, zero capture, small metric retention, one upstream concurrent request, restricted CORS, bounded body. Gateway still owns real admission and credentials; the legacy isolated direct diagnostic uses a native key file and must not be used for ordinary IDE access.
- Recomputed execution recipe identity so older profile evidence cannot silently authorize changed configurations. Recheck final normalized body size.
- M5 staged source-release verification now rejects extra files including executable extensions/bytecode and symlinks. Acceptance validates exact soak payload hashes and full required security case/status inventory plus usage/timing bounds. Evidence still requires independent physical review.

## Actual build attempts and missing input

- `cmake -S llama.cpp-pinned -B ... -G Ninja -DGGML_CUDA=OFF ... -DLLAMA_BUILD_SERVER=ON`: configuration reached generation; failed because `tools/mtmd/models/models.h` and other model sources absent. `src/models/` also absent. No model-named directories exist in any of the 15 snapshots. This is a source-removal problem, not absence of weights. See `audit/upstream-cmake-v08.txt`.
- Standalone ggml configure also failed at `ggml/ggml.pc.in` (`audit/upstream-ggml-cmake-v08.txt`).
- `GOTOOLCHAIN=local go test ./internal/config ./internal/process ./internal/server` on pinned swap: module requires Go >=1.27.3; installed 1.23.2. No Go tests executed. See `audit/upstream-go-v08.txt`.
- No CUDA device/toolchain, Windows process validation, model download, real inference or ZCode session. No upstream binaries compiled. No foreign code merged. The actual source access blocker is resolved, but build inputs/toolchain/hardware are not.

## Next execution order

1. Restore complete tracked source trees for the three core snapshots using the included collector (no generic folder-name deletion). For desktop build use verified Git checkouts; archive import is review only. Do not edit/mix missing source across commits. Resolve required Go/MSVC/CUDA/CMake/Node toolchain on native Windows. Verify original pins first.
2. Build pinned llama.cpp and llama-swap, run upstream native tests, then run Ornith 9B 8K/16K native and ALIE-supervised parity tests. Validate nested job/process shutdown, private native auth, WDDM and shared memory.
3. Compare native current vs baseline with identical architect GGUF files; only then compare native auto/mmap/direct IO. Confirm actual cache statistics and SSD behavior. Betelgeuse and tandem are the next competitive runtime candidates, not immediate source merges. Select using completed engineering tasks and hardware traces.
4. Complete the previously documented M4/M5 ZCode, eight-hour soak, repository, physical security, rollback and acceptance gates. Do not call this production-ready until measurements exist.
