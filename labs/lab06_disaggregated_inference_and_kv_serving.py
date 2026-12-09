#!/usr/bin/env python3
"""Zero-GPU Lab 06: Disaggregated Prefill-Decode Serving, RDMA KV Transfer & Host-CPU Bottleneck."""
from __future__ import annotations


def simulate() -> dict:
    # Decode step baseline on active batch: 18 ms/token ITL
    base_decode_itl_ms = 18.0
    # Incoming long-context prompt (16K tokens) prefill time on a shared GPU: 320 ms
    long_prefill_ms = 320.0

    # 1. Colocated serving: long prefill stalls active decode stream once every 20 decode steps -> p99 ITL spikes
    colocated_p99_itl_ms = base_decode_itl_ms + long_prefill_ms

    # 2. Disaggregated serving (Dynamo): prefill runs on dedicated pool, KV transferred via RDMA
    # KV size for 16K tokens (GQA-8, 60 layers, d=128, BF16): ~3.75 GiB -> 4.02 GB
    kv_gb = (2 * 60 * 8 * 128 * 16384 * 2) / 1e9
    rdma_bw_gb_s = 50.0     # 400 Gbps InfiniBand/RoCE
    eth_bw_gb_s = 1.25      # 10 Gbps Ethernet
    rdma_transfer_ms = (kv_gb / rdma_bw_gb_s) * 1e3
    eth_transfer_ms = (kv_gb / eth_bw_gb_s) * 1e3
    disagg_p99_itl_ms = base_decode_itl_ms  # decode pool never preempted by prefill

    # 3. Host-CPU router bottleneck (modeled directly on sglang#21061 finding)
    # GPU pool can serve 400 req/s, but single-core Python GIL router caps at 150 req/s vs multi-core 364 req/s
    gpu_capacity_rps = 400.0
    gil_capped_rps = 150.0
    multicore_router_rps = 363.8
    gpu_starvation_pct = 100.0 * (1.0 - gil_capped_rps / gpu_capacity_rps)

    return {
        "lab_id": "lab06_disaggregated_inference_and_kv_serving",
        "topic": "Disaggregated Prefill-Decode Serving, RDMA KV Transfer & Host-CPU Router Bottleneck",
        "fundamental_limit": "waiting_or_movement",
        "metrics": {
            "colocated_p99_itl_ms": round(colocated_p99_itl_ms, 1),
            "disaggregated_p99_itl_ms": round(disagg_p99_itl_ms, 1),
            "p99_itl_reduction_x": round(colocated_p99_itl_ms / disagg_p99_itl_ms, 1),
            "kv_16k_size_gb": round(kv_gb, 2),
            "rdma_400g_kv_transfer_ms": round(rdma_transfer_ms, 1),
            "eth_10g_kv_transfer_ms": round(eth_transfer_ms, 1),
            "rdma_beats_recompute_prefill": rdma_transfer_ms < long_prefill_ms,
            "eth_10g_breaks_disaggregation": eth_transfer_ms > long_prefill_ms,
            "gil_router_gpu_starvation_pct": round(gpu_starvation_pct, 1),
            "multicore_vs_gil_throughput_x": round(multicore_router_rps / gil_capped_rps, 2),
        },
        "takeaway": (
            f"Disaggregating prefill from decode slashes p99 decode ITL by {colocated_p99_itl_ms/disagg_p99_itl_ms:.1f}x "
            f"({colocated_p99_itl_ms:.0f} ms -> {disagg_p99_itl_ms:.0f} ms) because 400G RDMA transfers a {kv_gb:.2f} GB 16K KV cache in "
            f"{rdma_transfer_ms:.1f} ms (< {long_prefill_ms:.0f} ms prefill), whereas 10G Ethernet ({eth_transfer_ms:.0f} ms) breaks disaggregation. "
            f"Even with fast GPUs, a single-core Python GIL router leaves {gpu_starvation_pct:.1f}% of GPU serving capacity starved."
        ),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
