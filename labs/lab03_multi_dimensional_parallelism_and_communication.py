#!/usr/bin/env python3
"""Zero-GPU Lab 03: 5D Parallelism Memory Sharding, NVLink vs IB TP Stall & Pipeline Bubbles."""
from __future__ import annotations


def simulate() -> dict:
    # 70B parameter model in mixed precision + AdamW: 16 bytes/param static state
    params_b = 70.0
    static_state_gib = (params_b * 1e9 * 16) / (1024**3)  # ~1043 GiB
    gpu_hbm_gib = 80.0

    # Per-GPU static memory under DP vs FSDP/ZeRO-3 across 64 GPUs
    n_gpus = 64
    dp_mem_per_gpu_gib = static_state_gib
    fsdp_mem_per_gpu_gib = static_state_gib / n_gpus

    # TP=8 AllReduce per layer: activation tensor B*L*H BF16 (B=4, L=4096, H=8192 -> 256 MiB)
    # 2 AllReduces per layer forward, ring volume = 2*(tp-1)/tp * tensor_bytes
    tp = 8
    tensor_gb = (4 * 4096 * 8192 * 2) / 1e9  # 0.2684 GB
    allreduce_vol_gb = 2.0 * (tp - 1) / tp * tensor_gb  # per AllReduce
    layer_comm_gb = 2.0 * allreduce_vol_gb  # 2 AllReduces/layer
    # Compute time per layer on TP=8 (80 layers, 70B -> ~0.875B params/layer -> 6*P_layer*tokens FLOPs / 8 GPUs)
    layer_flops_per_gpu = (2.0 * 0.875e9 * (4 * 4096)) / tp  # forward FLOPs per GPU
    compute_ms = (layer_flops_per_gpu / (500e12)) * 1e3  # at 500 TFLOP/s effective

    nvlink_bw_gb_s = 450.0  # unidirectional effective NVLink per GPU
    ib_bw_gb_s = 50.0       # inter-node InfiniBand per GPU
    tp_nvlink_comm_ms = (layer_comm_gb / nvlink_bw_gb_s) * 1e3
    tp_ib_comm_ms = (layer_comm_gb / ib_bw_gb_s) * 1e3

    # Pipeline parallelism 1F1B bubble fraction: (PP - 1) / (M + PP - 1)
    pp = 8
    bubble_m8_pct = 100.0 * (pp - 1) / (8 + pp - 1)
    bubble_m64_pct = 100.0 * (pp - 1) / (64 + pp - 1)

    return {
        "lab_id": "lab03_multi_dimensional_parallelism_and_communication",
        "topic": "5D Parallelism Memory Sharding, Interconnect Cliffs & Pipeline Bubbles",
        "fundamental_limit": "waiting_or_movement",
        "metrics": {
            "model_70b_static_state_gib": round(static_state_gib, 1),
            "dp_per_gpu_gib": round(dp_mem_per_gpu_gib, 1),
            "fsdp64_per_gpu_gib": round(fsdp_mem_per_gpu_gib, 1),
            "fits_80gib_gpu_with_fsdp64": fsdp_mem_per_gpu_gib < gpu_hbm_gib,
            "layer_compute_ms": round(compute_ms, 2),
            "tp8_nvlink_comm_ms": round(tp_nvlink_comm_ms, 2),
            "tp8_infiniband_comm_ms": round(tp_ib_comm_ms, 2),
            "tp8_ib_vs_compute_stall_ratio": round(tp_ib_comm_ms / compute_ms, 2),
            "pp8_bubble_M8_pct": round(bubble_m8_pct, 1),
            "pp8_bubble_M64_pct": round(bubble_m64_pct, 1),
        },
        "takeaway": (
            f"A 70B model requires {static_state_gib:.0f} GiB of static state (impossible under pure DP on 80 GiB GPUs, "
            f"reduced to {fsdp_mem_per_gpu_gib:.1f} GiB/GPU under 64-way FSDP). Running TP=8 across inter-node InfiniBand takes "
            f"{tp_ib_comm_ms:.2f} ms vs {compute_ms:.2f} ms of layer compute ({tp_ib_comm_ms/compute_ms:.2f}x stall), "
            f"while increasing PP=8 microbatches from M=8 to M=64 cuts pipeline bubbles from {bubble_m8_pct:.1f}% to {bubble_m64_pct:.1f}%."
        ),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
