# M0 evidence — 2026-12-13

Candidate commit identities confirmed from release pages, not built/tested:

- llama-swap v282: https://github.com/mostlygeek/llama-swap/commit/d7950a921be6863eb08fafd93bc9b410a1cdfa0e
- llama.cpp v1.1.1: https://github.com/ggml-org/llama.cpp/commit/1579b02545274244eb159d204218d8dfab37baf0
- Tagged swap config: https://github.com/mostlygeek/llama-swap/blob/v282/docs/config.example.yaml — authFile, captureBuffer, exclusive model groups, readiness path, TTL; used in lab renderer.
- Tagged auth guide: https://github.com/mostlygeek/llama-swap/blob/v282/docs/kb/guides/api-integration/api-keys-and-auth.md — SHA256 key records and inference+model grants. Inference grants broader than ALIE public route contract: stock baseline is NOT qualified as client entry.
- Tagged runtime API: https://github.com/ggml-org/llama.cpp/blob/v1.1.1/tools/server/README.md — native input token count, slots, context flags, no-agent and no-webui.
- Official worker file: https://huggingface.co/ornith-ai/Ornith-1.5-9B-GGUF/blob/main/Ornith-1.5-9B-Q6_K.gguf ; publisher upload commit https://huggingface.co/ornith-ai/Ornith-1.5-9B-GGUF/commit/2b651f39d00495eee09e0ff0e6aa6ad249526f01 ; main LFS pointer https://huggingface.co/ornith-ai/Ornith-1.5-9B-GGUF/raw/main/Ornith-1.5-9B-Q6_K.gguf — 7,558,901,696 bytes, SHA256 b6f76e74f86245b3caee014b797c10dca931c4dfdaabfb134eab655f81e4154a. Pinned-revision raw pointer could not be reopened; verify at acquisition. No model downloaded here.

## Blocked

Both actual git clone attempts failed; earlier `git ls-remote` returned DNS failure (`Could not resolve host: github.com`). No upstream source copied or merged; no source license files, full route table, dependency lockfiles, binaries, source-to-binary correspondence or Windows build results certified. On target host, acquire verified checkouts, audit licenses and source symbols, verify executable and every DLL against trusted release evidence, then run M1 direct/stock comparisons. No implementation of undocumented prepare/load seam.

No claimed support for new expert-paging flags in these pins; inspect/tag-pin and qualify later releases independently. No CUDA or WSL target access in this environment.
