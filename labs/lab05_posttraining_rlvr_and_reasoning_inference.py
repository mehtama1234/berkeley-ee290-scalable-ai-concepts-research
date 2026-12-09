#!/usr/bin/env python3
"""Zero-GPU Lab 05: Reasoning RL Rollout Stragglers & Zero-Advantage GRPO Batch Waste."""
from __future__ import annotations

import math


def simulate() -> dict:
    # Deterministic heavy-tailed rollout lengths (tokens) for a 32-rollout synchronous RLVR batch
    rollout_lengths = [
        720, 840, 910, 980, 1050, 1120, 1180, 1240,
        1300, 1360, 1410, 1490, 1550, 1620, 1710, 1800,
        1920, 2040, 2180, 2350, 2500, 2720, 2980, 3250,
        3600, 4100, 4800, 5600, 6900, 8800, 11500, 16000,
    ]
    n = len(rollout_lengths)
    mean_len = sum(rollout_lengths) / n
    max_len = max(rollout_lengths)

    # 1. Synchronous batch GPU utilization during rollout generation: mean / max
    sync_rollout_util_pct = 100.0 * mean_len / max_len
    sync_idle_pct = 100.0 - sync_rollout_util_pct

    # 2. Capped / chunked async rollout (cap at 4096 tokens or continuous refill -> effective tail=4096)
    capped_lengths = [min(x, 4096) for x in rollout_lengths]
    capped_util_pct = 100.0 * (sum(capped_lengths) / n) / max(capped_lengths)
    step_speedup_x = max_len / max(capped_lengths)

    # 3. Rollout vs backward-update wall-clock share (at 60 tok/s decode vs 12000 tok/s training prefill)
    rollout_sec = max_len / 60.0
    update_sec = sum(rollout_lengths) / (12000.0 * 4.0)  # parallelized over 4-way batch
    rollout_time_share_pct = 100.0 * rollout_sec / (rollout_sec + update_sec)

    # 4. GRPO zero-advantage prompt waste for group size G=8: P(all fail) + P(all pass)
    G = 8
    p_hard = 0.05  # too hard -> mostly all-zero groups
    p_mid = 0.45   # sweet spot -> rich reward variance
    zero_adv_hard_pct = 100.0 * ((1.0 - p_hard) ** G + p_hard**G)
    zero_adv_mid_pct = 100.0 * ((1.0 - p_mid) ** G + p_mid**G)

    return {
        "lab_id": "lab05_posttraining_rlvr_and_reasoning_inference",
        "topic": "Reasoning RL Rollout Stragglers & GRPO Zero-Advantage Batch Waste",
        "fundamental_limit": "feedback_or_delay",
        "metrics": {
            "mean_rollout_tokens": round(mean_len, 1),
            "max_straggler_tokens": max_len,
            "sync_rollout_idle_pct": round(sync_idle_pct, 1),
            "capped_4k_rollout_util_pct": round(capped_util_pct, 1),
            "sync_vs_capped_step_speedup_x": round(step_speedup_x, 2),
            "rollout_wall_clock_share_pct": round(rollout_time_share_pct, 1),
            "grpo_G8_zero_advantage_waste_at_p005_pct": round(zero_adv_hard_pct, 1),
            "grpo_G8_zero_advantage_waste_at_p045_pct": round(zero_adv_mid_pct, 1),
        },
        "takeaway": (
            f"Under heavy-tailed reasoning lengths (mean {mean_len:.0f}, max {max_len} tokens), synchronous RLVR leaves GPUs "
            f"{sync_idle_pct:.1f}% idle waiting on stragglers, with rollout inference consuming {rollout_time_share_pct:.1f}% of step wall-clock time. "
            f"On overly hard prompts (p=0.05), {zero_adv_hard_pct:.1f}% of G=8 GRPO groups produce zero reward variance vs {zero_adv_mid_pct:.1f}% at p=0.45."
        ),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
