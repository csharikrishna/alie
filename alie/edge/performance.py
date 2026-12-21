"""Read-only fit planning for local GGUF runtimes, not a GPU allocator."""
from __future__ import annotations

import argparse
import json
import math
from pathlib import Path


def plan_fit(*, weights_mib: float, ple_mib: float = 0, cpu_only_mib: float = 0,
             available_vram_mib: int, available_ram_mib: int, kv_mib: int,
             context: int, runtime_buffer_mib: int = 512, cache_ram_mib: int = 256) -> dict:
    """Conservative resident budget: all PLE bytes counted as host resources.

    Mmap can lower RSS by paging from SSD, but that does not make a model fit
    resident memory. Never promise allocation, throughput or GPU tensor split.
    """
    numbers = (weights_mib, ple_mib, cpu_only_mib, available_vram_mib, available_ram_mib,
               kv_mib, context, runtime_buffer_mib, cache_ram_mib)
    if not all(math.isfinite(n) and n >= 0 for n in numbers):
        raise ValueError("all memory budgets must be finite and nonnegative")
    if weights_mib <= 0 or cpu_only_mib > weights_mib or context < 512 or cache_ram_mib > 512:
        raise ValueError("invalid weights/CPU-only/context/cache budget")
    # Honor at least 1 GiB VRAM and 3 GiB RAM slack, not the installed capacity.
    gpu_budget = max(0, available_vram_mib - 1024 - kv_mib - runtime_buffer_mib)
    ram_budget = max(0, available_ram_mib - 3072 - cache_ram_mib - runtime_buffer_mib)
    estimated_gpu_weights = min(gpu_budget, weights_mib - cpu_only_mib)
    host_weights = weights_mib - estimated_gpu_weights + ple_mib
    remaining = ram_budget - host_weights
    fit = (remaining >= 0 and available_vram_mib >= 1024 + kv_mib + runtime_buffer_mib
           and available_ram_mib >= 3072 + cache_ram_mib + runtime_buffer_mib)
    return {
        "kind": "optimistic_tensor_split_with_conservative_resident_ple",
        "context": context, "weights_mib": round(weights_mib, 2), "ple_mib": round(ple_mib, 2),
        "kv_mib_operator_estimate": kv_mib, "runtime_buffer_mib_each": runtime_buffer_mib,
        "reserve_vram_mib": 1024, "reserve_ram_mib": 3072, "cache_ram_mib": cache_ram_mib,
        "gpu_weight_budget_mib": round(gpu_budget, 2),
        "minimum_host_weights_mib": round(host_weights, 2),
        "remaining_host_budget_mib": round(remaining, 2),
        "resident_fit_candidate": fit,
        "warning": ("Only a candidate; tensor granularity, runtime architecture and allocation overhead can invalidate this estimate."
                    if fit else "Resident budget exceeded. Choose a smaller quant/model or lower context; mmap paging may be slow."),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, required=True, help="Existing GGUF file; no download.")
    parser.add_argument("--ple", type=Path, help="Optional separate PLE GGUF file.")
    parser.add_argument("--cpu-only-mib", type=float, default=0, help="CPU-only bytes within main GGUF.")
    parser.add_argument("--available-vram-mib", type=int, required=True, help="Measured free VRAM before load.")
    parser.add_argument("--available-ram-mib", type=int, required=True, help="Measured available RAM before load.")
    parser.add_argument("--kv-mib", type=int, required=True, help="Measured or conservatively estimated KV for proposed context.")
    parser.add_argument("--context", type=int, required=True)
    parser.add_argument("--runtime-buffer-mib", type=int, default=512)
    parser.add_argument("--cache-ram-mib", type=int, default=256)
    args = parser.parse_args()
    try:
        def size(path: Path) -> float:
            if not path.is_file():
                raise ValueError("GGUF path is not a file")
            return path.stat().st_size / 1048576
        if args.ple and args.ple.resolve() == args.model.resolve():
            raise ValueError("PLE and main GGUF must be different files")
        result = plan_fit(weights_mib=size(args.model), ple_mib=size(args.ple) if args.ple else 0,
                          cpu_only_mib=args.cpu_only_mib, available_vram_mib=args.available_vram_mib,
                          available_ram_mib=args.available_ram_mib, kv_mib=args.kv_mib,
                          context=args.context, runtime_buffer_mib=args.runtime_buffer_mib,
                          cache_ram_mib=args.cache_ram_mib)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))
    return 0 if result["resident_fit_candidate"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
