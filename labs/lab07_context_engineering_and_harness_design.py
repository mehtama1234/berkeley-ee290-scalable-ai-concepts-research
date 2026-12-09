#!/usr/bin/env python3
"""Zero-GPU Lab 07: Multi-Step Open-Loop Collapse vs. Verified Harness & Context Compaction."""
from __future__ import annotations


def simulate() -> dict:
    steps = 20
    p_step = 0.90  # single-step accuracy without verification

    # 1. Open-loop survival probability: p^T
    p_open_loop = p_step**steps

    # 2. Closed-loop harness with deterministic verifier (catch recall=0.95) and up to 3 attempts/step
    # Effective per-step success when verifier catches failures and retries locally:
    # Succeeds on attempt 1 (p), or fails & caught (1-p)*v then retries up to 2 more times
    v_recall = 0.95
    p_fail_uncaught = (1.0 - p_step) * (1.0 - v_recall)
    p_fail_after_3 = ((1.0 - p_step) * v_recall) ** 3 + p_fail_uncaught * (1.0 + (1.0 - p_step) * v_recall + ((1.0 - p_step) * v_recall) ** 2)
    p_step_verified = 1.0 - p_fail_after_3
    p_closed_loop = p_step_verified**steps

    # 3. Context token accumulation over 20 steps: raw append (+1500 tok/step) vs compacted state (fixed 2500 tok)
    raw_prompt_tokens = sum(2000 + 1500 * t for t in range(steps))
    compacted_prompt_tokens = sum(2500 for _ in range(steps))
    # Expected tokens per *successful* trajectory (accounting for retries: ~1.11x attempts/step on verified)
    expected_open_tokens_per_success = raw_prompt_tokens / p_open_loop
    expected_harness_tokens_per_success = (compacted_prompt_tokens * 1.15) / p_closed_loop

    return {
        "lab_id": "lab07_context_engineering_and_harness_design",
        "topic": "Open-Loop Error Compounding vs. Verified Harness & Context Compaction",
        "fundamental_limit": "feedback_or_delay",
        "metrics": {
            "steps": steps,
            "single_step_reliability": p_step,
            "open_loop_success_pct": round(100.0 * p_open_loop, 1),
            "verified_harness_success_pct": round(100.0 * p_closed_loop, 1),
            "reliability_gain_x": round(p_closed_loop / p_open_loop, 2),
            "raw_20step_prompt_tokens": raw_prompt_tokens,
            "compacted_20step_prompt_tokens": compacted_prompt_tokens,
            "compaction_token_reduction_x": round(raw_prompt_tokens / compacted_prompt_tokens, 2),
            "cost_per_success_reduction_x": round(expected_open_tokens_per_success / expected_harness_tokens_per_success, 1),
        },
        "takeaway": (
            f"Over {steps} steps at 90% per-step reliability, an open-loop agent succeeds only {100*p_open_loop:.1f}% of the time, "
            f"whereas a step-verified harness with local retries lifts end-to-end success to {100*p_closed_loop:.1f}% ({p_closed_loop/p_open_loop:.2f}x). "
            f"Combining verification with state compaction cuts total prompt tokens per successful task by {expected_open_tokens_per_success/expected_harness_tokens_per_success:.1f}x."
        ),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
