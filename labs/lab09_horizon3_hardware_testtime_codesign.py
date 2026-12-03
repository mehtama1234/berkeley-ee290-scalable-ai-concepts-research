#!/usr/bin/env python3
"""Zero-GPU Lab 09 (Horizon 3 Greenfields): Hardware-Precision-Test-Time Compute Co-Design.

Combines verified roofline & precision scaling from UC Berkeley Scalable AI (L26-L28)
and Google DeepMind's Scaling Book (H100 BF16 vs GB200 NVL72 / Ironwood W4A16 & FP4)
with T2 test-time repeated sampling (pass@k) to compute total $/accepted-solution.
"""
from __future__ import annotations

import math


def pass_at_k(p_single: float, k: int) -> float:
    return 1.0 - (1.0 - p_single) ** k


def simulate() -> dict:
    # 1. Hardware roofline critical batch size (B_crit = Peak FLOP/s / (2 * HBM_BW / bytes_per_weight))
    # Comparing H100 BF16 (989 TFLOP/s, 3.35 TB/s, 2B), GB200 FP4 (symmetric 0.5B), and W4A16 weight-only (0.5B weight, 2B act)
    h100_bf16_bcrit = (989e12) / (3.35e12)  # ~295.2 FLOP/byte -> ~295 tokens
    # Weight-only W4A16 cuts weight bytes 4x at identical BF16/FP16 compute -> 4x lower critical batch
    w4a16_bcrit = h100_bf16_bcrit / 4.0  # ~73.8 tokens
    # At interactive batch B=64, W4A16 reaches ~86.7% of compute ceiling vs ~21.7% for BF16
    b_interactive = 64.0
    bf16_util_at_b64_pct = min(100.0, 100.0 * b_interactive / h100_bf16_bcrit)
    w4a16_util_at_b64_pct = min(100.0, 100.0 * b_interactive / w4a16_bcrit)

    # 2. Joint Model-Size x Test-Time Search (T2 Co-Design) on a verifiable coding task
    # Large monolithic dense 70B BF16 (1 shot, p1=0.62, relative cost per attempt = 70.0)
    # vs. Overtrained compact 7B W4A16 (k=8 verified samples, p1=0.28, relative cost per attempt = 7.0 * 0.35 = 2.45)
    large_p1 = 0.62
    large_cost_per_attempt = 70.0
    large_cost_per_success = large_cost_per_attempt / large_p1

    small_p1 = 0.28
    k_samples = 8
    small_pass_at_8 = pass_at_k(small_p1, k_samples)  # 1 - 0.72^8 = 92.8%
    # W4A16 + high utilization cuts per-attempt serving cost to ~0.35x of BF16 per param
    small_cost_per_attempt = 7.0 * 0.35
    # With an exact deterministic verifier (stop on first pass? Expected attempts = (1 - (1-p)^k)/p)
    expected_attempts = (1.0 - (1.0 - small_p1) ** k_samples) / small_p1
    small_cost_per_success = (small_cost_per_attempt * expected_attempts) / small_pass_at_8

    # 3. Verifier noise sensitivity: if verifier has false-positive rate 0.25 (verifier-free / noisy proxy),
    # effective precision drops sharply compared to exact unit-test verification.
    noisy_verifier_success = small_pass_at_8 * 0.65

    return {
        "lab_id": "lab09_horizon3_hardware_testtime_codesign",
        "topic": "Horizon 3 Greenfields: W4A16/FP4 Accelerator Roofline x T2 Test-Time Co-Design",
        "fundamental_limit": "waiting_or_movement",
        "metrics": {
            "h100_bf16_critical_batch": round(h100_bf16_bcrit, 1),
            "w4a16_critical_batch": round(w4a16_bcrit, 1),
            "bf16_util_at_B64_pct": round(bf16_util_at_b64_pct, 1),
            "w4a16_util_at_B64_pct": round(w4a16_util_at_b64_pct, 1),
            "large_70b_1shot_success_pct": round(100.0 * large_p1, 1),
            "small_7b_w4a16_pass_at_8_pct": round(100.0 * small_pass_at_8, 1),
            "cost_per_success_70b_vs_7b_t2_x": round(large_cost_per_success / small_cost_per_success, 2),
            "noisy_verifier_success_pct": round(100.0 * noisy_verifier_success, 1),
        },
        "takeaway": (
            f"Weight-only W4A16 cuts interactive critical batch 4x ({h100_bf16_bcrit:.1f} -> {w4a16_bcrit:.1f} tokens), "
            f"lifting B=64 utilization from {bf16_util_at_b64_pct:.1f}% to {w4a16_util_at_b64_pct:.1f}%. "
            f"Pairing a compact overtrained 7B W4A16 model with k=8 verified test-time samples beats a 1-shot 70B BF16 model "
            f"in accuracy ({100*small_pass_at_8:.1f}% vs {100*large_p1:.1f}%) while cutting cost per accepted solution by "
            f"{large_cost_per_success / small_cost_per_success:.2f}x — provided a deterministic verifier exists."
        ),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
