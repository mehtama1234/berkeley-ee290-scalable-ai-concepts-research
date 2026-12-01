#!/usr/bin/env python3
"""Zero-GPU Lab 01: Roofline Ceilings, FlashAttention Tiling & SonicMoE Token Rounding."""
from __future__ import annotations

import math


def simulate() -> dict:
    # H100-class reference ceilings: 989 TFLOP/s BF16 dense, 3.35 TB/s HBM3 bandwidth
    peak_tflops = 989.0
    hbm_tb_s = 3.35
    ridge_point = (peak_tflops * 1e12) / (hbm_tb_s * 1e12)  # ~295.2 FLOP/byte

    # 1. GEMM roofline across batch sizes M (K=4096, N=4096, BF16=2 bytes)
    K, N, bpe = 4096, 4096, 2
    gemm_profile = {}
    for M in (1, 16, 128, 1024, 4096):
        flops = 2.0 * M * K * N
        bytes_moved = bpe * (M * K + K * N + M * N)
        intensity = flops / bytes_moved
        attainable = min(peak_tflops, hbm_tb_s * intensity)
        gemm_profile[f"M={M}"] = {
            "arithmetic_intensity": round(intensity, 2),
            "attainable_tflops": round(attainable, 1),
            "utilization_pct": round(100.0 * attainable / peak_tflops, 1),
            "regime": "memory_bound" if intensity < ridge_point else "compute_bound",
        }

    # 2. Attention HBM traffic at L=32768, d=128, BF16 (matches Berkeley L6 Slide 3)
    L, d = 32768, 128
    # Naive materializes S (L x L) and P (L x L) in HBM: write S, read S, write P, read P
    naive_score_gib = (L * L * bpe) / (1024**3)  # exactly 2.0 GiB per head
    naive_hbm_gib = 4.0 * naive_score_gib + (4.0 * L * d * bpe) / (1024**3)
    # SRAM-tiled FlashAttention (block Bc=128, Br=128): reads Q,K,V, writes O without materializing LxL
    sram_tile_k = 128
    # K,V scanned once per Q-block: total HBM traffic ~ (2*L*d + 2*(L/Br)*L*d) -> in exact FlashAttention O(L^2 d / M_sram)
    # Using M_sram = 128 KiB -> blocks of 256 rows/cols
    flash_hbm_gib = (4.0 * L * d * bpe + 2.0 * L * d * bpe * (L / (sram_tile_k * 16))) / (1024**3)

    # 3. Grouped GEMM tile-padding waste vs SonicMoE tile-aware token rounding (tile=128)
    tile = 128
    # Deterministic sparse expert token counts across 16 experts
    expert_tokens = [17, 135, 42, 260, 89, 13, 198, 67, 145, 31, 210, 54, 112, 25, 179, 93]
    total_tokens = sum(expert_tokens)
    padded_tokens = sum(math.ceil(t / tile) * tile for t in expert_tokens)
    padding_waste_pct = 100.0 * (padded_tokens - total_tokens) / padded_tokens
    # Tile-aware rounding snaps each bucket to nearest multiple of tile (min 0 or tile)
    rounded_tokens = sum(max(tile, round(t / tile) * tile) if t >= tile // 2 else 0 for t in expert_tokens)
    # Zero padding waste on rounded buckets
    compute_ratio = padded_tokens / max(1, rounded_tokens)

    return {
        "lab_id": "lab01_roofline_io_and_kernel_tiling",
        "topic": "Roofline Ceilings, FlashAttention Tiling & SonicMoE Token Rounding",
        "fundamental_limit": "waiting_or_movement",
        "metrics": {
            "h100_ridge_point_flop_per_byte": round(ridge_point, 1),
            "gemm_M1_utilization_pct": gemm_profile["M=1"]["utilization_pct"],
            "gemm_M1024_utilization_pct": gemm_profile["M=1024"]["utilization_pct"],
            "naive_single_head_score_matrix_gib_at_32k": round(naive_score_gib, 2),
            "naive_vs_flash_hbm_reduction_x": round(naive_hbm_gib / flash_hbm_gib, 1),
            "grouped_gemm_padding_waste_pct": round(padding_waste_pct, 1),
            "tile_aware_rounding_compute_reduction_x": round(compute_ratio, 2),
        },
        "takeaway": (
            f"At M=1, a 4096x4096 BF16 GEMM reaches only {gemm_profile['M=1']['utilization_pct']}% of peak H100 FLOP/s "
            f"(ridge point {ridge_point:.1f} FLOP/byte). At L=32768, naive attention writes a {naive_score_gib:.1f} GiB score matrix per head; "
            f"SRAM tiling cuts HBM traffic by {naive_hbm_gib / flash_hbm_gib:.1f}x, and tile-aware MoE rounding removes {padding_waste_pct:.1f}% padding waste."
        ),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
