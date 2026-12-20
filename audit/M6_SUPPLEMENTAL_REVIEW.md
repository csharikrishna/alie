# Supplemental source audit

- Actual two-archive restoration via new CLI passed for all five snapshots (`source-restore-v081.json`). The source catalogs record exact hashes. No conflicting original files or overwrites. Archive CRC checked during the initial restoration.
- Four native top-level CMake CPU configurations passed. Baseline `ggml` target completed after resuming bounded compilation; `ggml-base`, `ggml-cpu`, and `ggml` shared libraries linked. Server target was stopped by an explicit local time limit, not by an observed compiler diagnostic. See `native-v081/` logs.
- `ggml/ggml.pc.in` remains missing for standalone packaging; top-level configuration and GGML target build did not require it. Do not claim full Git completeness.
- Go test for pinned llama-swap stopped at version check (1.23.2 installed, >=1.27.3 required).
- Qwen4 architecture and its chat template now present in both llama.cpp snapshots. No model weights executed. No WDDM/CUDA or ZCode tests performed. RustingStrata and Plinth unchanged from original source archive.
- Six added restore tests cover exact reconstruction, existing destination, overwrite, mismatched manifest, altered archive, wrong tree hash and wrong commit. 244 passed, one Windows-only skipped. No production approval.
