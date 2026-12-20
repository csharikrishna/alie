# M6 supplemental restoration — v0.8.1

Two exact uploads are now locked: the original lightweight source archive and `ALIE_Core_Missing_Files.zip`. The supplemental archive is a delta, not a standalone checkout. Its manifest matches the original canonical manifest; 2,016 new files across five snapshots were restored without overwrites. Archive hashes and final tree inventories are in `config/upstream-restored.json`. Content hashes establish consistency with the supplied bytes, not independent authentication of Git commits or completeness of Git tracked trees.

## Reproduce the restoration (PowerShell)

From the ALIE project directory, with both ZIPs in the current directory:

```powershell
python -m alie.cli m6-restore --archive .\ALIE_Upstreams_20261213_133408_lightweight.zip --supplement .\ALIE_Core_Missing_Files.zip --destination .\restored-source --snapshot llama.cpp-pinned --snapshot llama.cpp-current --snapshot llama-swap-pinned --snapshot Betelgeuse --snapshot tandem.cpp --report .\state\restored.json
python -m alie.cli m6-check --root .\restored-source --catalog config/upstream-restored.json --snapshot llama.cpp-pinned --snapshot llama-swap-pinned
```

The restore requires a new destination; no overwrite or automatic source substitutions. The restored catalog can be used with `m6-check`. Do not treat this as Git authentication or binary provenance. Keep review trees immutable; use isolated working copies for builds that modify source directories. All four C++ trees passed top-level CPU CMake configuration. The pinned GGML CPU target compiled and linked. The native server compilation was time-limited and remains incomplete. Standalone GGML package metadata `ggml/ggml.pc.in` is still absent but is not needed by the observed top-level GGML build. Do not invent a replacement file or mix commits. Pinned swap requires Go >=1.27.3; available Go 1.23.2 failed before tests. CUDA/Windows hardware and actual inference remain untested.

## Native build validation (reviewed source only)

The existing `build-reviewed.ps1` still intentionally requires verified Git checkouts. Archive reconstruction is separate. For isolated CPU configuration, reproduce the command below using an absolute or relative path to the verified restored tree. For Windows CUDA, install compatible MSVC/CMake/CUDA tooling and use `-DGGML_CUDA=ON -DCMAKE_CUDA_ARCHITECTURES=86`; compilation and all physical gates must succeed before deployment.

```powershell
cmake -S restored-source/llama.cpp-pinned -B state/build-pinned -DGGML_CUDA=OFF -DLLAMA_BUILD_SERVER=ON -DLLAMA_BUILD_TESTS=ON -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_TOOLS=ON -DGGML_NATIVE=OFF -DCMAKE_BUILD_TYPE=Release
cmake --build state/build-pinned --config Release --target ggml -j 2
cmake --build state/build-pinned --config Release --target llama-server -j 2
```

Do not run the server before checking the exact binary, DLL and model artifact manifests. Betelgeuse and tandem.cpp are challenger source candidates only; no code transplant, production adapter, or performance claim. The restored baseline `src/models/qwen4exp.cpp` includes `build_moe_ffn`; `models/templates/Qwen4-35B-A3B.jinja` handles tool-call formatting and reasoning and expects dict function arguments at the template boundary. Verify the native server transforms OpenAI wire-format argument strings appropriately using real endpoint parity tests before enabling architect use. This is a source observation, not a demonstrated runtime behavior.
