#!/usr/bin/env python3
"""Zero-GPU Lab 08: Layered Guardrail Defense (Garak + NeMo) & Open-Weight Tamper Decay."""
from __future__ import annotations

import math


def simulate() -> dict:
    # 1. Hosted application attack vectors: bypass probabilities for base RLHF refusal vs layered guardrails
    # (direct jailbreak, encoding obfuscation, indirect RAG injection, unauthorized tool call)
    vectors = {
        "direct_jailbreak": {"base_bypass": 0.18, "rail_catch": 0.85, "tool_sandbox_catch": 0.50},
        "encoding_bypass": {"base_bypass": 0.42, "rail_catch": 0.80, "tool_sandbox_catch": 0.60},
        "indirect_rag_injection": {"base_bypass": 0.55, "rail_catch": 0.75, "tool_sandbox_catch": 0.85},
        "tool_escalation": {"base_bypass": 0.35, "rail_catch": 0.70, "tool_sandbox_catch": 0.95},
    }
    base_avg_bypass = sum(v["base_bypass"] for v in vectors.values()) / len(vectors)
    layered_avg_bypass = sum(
        v["base_bypass"] * (1.0 - v["rail_catch"]) * (1.0 - v["tool_sandbox_catch"])
        for v in vectors.values()
    ) / len(vectors)

    # 2. Open-weight safeguard survival over adversarial fine-tuning steps (t=0..200)
    # Standard RLHF refusal decays rapidly (half-life ~15 steps); TAR decays far slower (half-life ~450 steps)
    # with TAR's empirically reported 10.6% benign retain-accuracy drop (arXiv:2408.00761)
    rlhf_survival_50_steps = math.exp(-50.0 / 15.0)
    tar_survival_200_steps = math.exp(-200.0 / 450.0)
    tar_retain_tax_pct = 10.6

    return {
        "lab_id": "lab08_deployment_guardrails_and_open_weight_safety",
        "topic": "Layered Runtime Guardrails vs. Open-Weight Fine-Tuning Safeguard Decay",
        "fundamental_limit": "incentive_or_proxy_gap",
        "metrics": {
            "hosted_base_refusal_avg_bypass_pct": round(100.0 * base_avg_bypass, 1),
            "hosted_layered_stack_avg_bypass_pct": round(100.0 * layered_avg_bypass, 1),
            "hosted_risk_reduction_x": round(base_avg_bypass / layered_avg_bypass, 1),
            "open_weight_rlhf_survival_at_50_ft_steps_pct": round(100.0 * rlhf_survival_50_steps, 1),
            "open_weight_tar_survival_at_200_ft_steps_pct": round(100.0 * tar_survival_200_steps, 1),
            "tar_benign_retain_accuracy_tax_pct": tar_retain_tax_pct,
        },
        "takeaway": (
            f"Across 4 attack vectors, relying on base-model refusal alone leaves a {100*base_avg_bypass:.1f}% average bypass rate, "
            f"whereas layering runtime guardrails and tool sandboxing cuts residual bypass by {base_avg_bypass/layered_avg_bypass:.1f}x to {100*layered_avg_bypass:.1f}%. "
            f"For open weights, standard refusal drops to {100*rlhf_survival_50_steps:.1f}% survival after 50 fine-tuning steps; "
            f"tamper-resistant training (TAR) holds {100*tar_survival_200_steps:.1f}% at 200 steps at a {tar_retain_tax_pct:.1f}% benign retain-accuracy cost."
        ),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
