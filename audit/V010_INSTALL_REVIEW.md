# v0.10 installation and final integration review

## Scope and evidence

The v0.9 source package was extracted and re-opened. Its full baseline suite passed 257 tests with one Windows-only skip. The original native CPU evidence remains in `audit/native-v09/` and was not reclassified as Windows inference. The actual restored core trees from the two supplied archives were verified against the reviewed catalog, packed into a compact archive, extracted again and checked against the exact final tree hashes. Core inventory: 4,895 llama.cpp files and 1,162 llama-swap files (6,057 total), 217,642,839 uncompressed bytes. The nested archive contains 52,119,056 bytes; see `config/core-pack.json` for SHA-256. This is a selected source copy with upstream licenses, not a fully authenticated Git checkout or downloadable model pack.

## Findings and fixes

| Finding | Correction | Verification boundary |
|---|---|---|
| No single setup command; several manual manifests and builds | `Setup-ALIE.ps1` and `alie.install` automate dependency checks, build/restore, artifact acquisition and manifests | Python orchestration and synthetic install tests; PowerShell not executed here |
| Both previous source archives needed for reproducible restore | Compact locked core pack; original two-archive fallback retained | Actual compact archive reconstruction passed |
| CUDA DLLs might fail under intentionally restricted process PATH | Stage the three linked CUDA library families from the selected toolkit, include in artifact inventory | Source-grounded and unit-tested; real Windows loader pending |
| Installer could accept an unverified executable/config without checking native CLI | Restricted-environment device query, swap version and `-validate` before setup receipt | Implemented; native Windows execution pending |
| Re-running setup could overwrite or re-download artifacts | Completed receipts and installed binary inventory verified, cached model hash verified offline, failed attempts retained | Synthetic resume and tamper tests |
| Setup and launch can interfere | Cooperating wrapper locks and Python setup/launch lock | Python lock test; Windows wrapper path untested |
| Model fetch could download another shard before checking cached bytes | Verify existing artifacts first, use official HF endpoint | Existing pointer tests plus regression suite |
| Go builds could inherit unwanted module settings | Explicit local toolchain, go.sum/sumdb and allowed public module proxy, no implicit upgrades | Source-reviewed; actual Go build blocked here |
| Manual dependency setup had broad version ranges | Common candidate constraints from tested environment and Windows-specific candidate pins; resolved versions recorded | Linux tests only; Windows resolution and vendor installs pending |
| Historical docs spread across phases | Current install guide, repository module map, README and explicit physical gates | Reviewed for consistency; historical docs retained |

## Still blocked / not claimed

This environment is Linux Python 3.13 with Go 1.23.2, without Windows PowerShell, MSVC/CUDA, RTX 3060 or actual model files. The Windows wrapper, WinGet package acquisition, Windows Python 3.12 dependency resolution, native Go build, CUDA build, actual binary precheck and real model acquisition/inference were not executed. The real ZCode integration, WDDM/shared GPU budget monitoring and eight-hour physical soak remain mandatory acceptance gates. No performance superiority or production approval is claimed. An installation receipt is not an execution qualification. The installer only downloads the worker by default; architect download is explicit and no inference is started until reviewed resource budgets are provided. Source commit labels are manifest claims. A separate Windows installation may require vendor restart, additional system-drive space or compatible CUDA/MSVC versions. No remote repo was modified.
