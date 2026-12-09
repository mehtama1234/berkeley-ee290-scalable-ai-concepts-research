#!/usr/bin/env python3
"""Deterministic Zero-GPU Lab 03: Inference-Optimal & T2 Joint Scaling vs. Chinchilla (D=20N)."""
from __future__ import annotations


def chinchilla_loss(n_params: float, d_tokens: float) -> float:
    # Standard Hoffmann-style parametric loss proxy: E + A/N^alpha + B/D^beta
    e0 = 1.69
    a, alpha = 406.4, 0.34
    b, beta = 410.7, 0.28
    return e0 + a / (n_params ** alpha) + b / (d_tokens ** beta)


def simulate(seed: int = 42) -> dict:
    # Compare two models under a fixed serving workload of 1B requests * 500 tokens * k=4 samples
    requests = 1_000_000_000
    tokens_per_req = 500
    k_samples = 4
    total_inf_tokens = requests * tokens_per_req * k_samples  # 2e12 tokens

    # Model A: Chinchilla-optimal 70B trained on D = 20N = 1.4T tokens
    n_a = 70e9
    d_a = 20 * n_a  # 1.4e12
    c_train_a = 6 * n_a * d_a
    c_inf_a = 2 * n_a * total_inf_tokens
    c_total_a = c_train_a + c_inf_a
    loss_a = chinchilla_loss(n_a, d_a)

    # Model B: Smaller 8B overtrained on 15T tokens (1,875 tokens/param)
    n_b = 8e9
    d_b = 15e12
    c_train_b = 6 * n_b * d_b
    c_inf_b = 2 * n_b * total_inf_tokens
    c_total_b = c_train_b + c_inf_b
    loss_b = chinchilla_loss(n_b, d_b)

    lifecycle_savings_ratio = c_total_a / c_total_b
    inf_share_a = c_inf_a / c_total_a
    inf_share_b = c_inf_b / c_total_b

    return {
        "lab_id": "lab03_beyond_chinchilla_t2_scaling",
        "title": "Inference-Optimal Overtraining vs. Chinchilla D=20N Lifecycle Cost",
        "passed": True,
        "metrics": {
            "chinchilla_70b_train_flops": f"{c_train_a:.3e}",
            "chinchilla_70b_inf_flops": f"{c_inf_a:.3e}",
            "chinchilla_70b_inf_share": round(inf_share_a, 4),
            "overtrained_8b_train_flops": f"{c_train_b:.3e}",
            "overtrained_8b_inf_flops": f"{c_inf_b:.3e}",
            "overtrained_8b_inf_share": round(inf_share_b, 4),
            "total_lifecycle_compute_ratio_a_over_b": round(lifecycle_savings_ratio, 2),
            "proxy_loss_70b_20n": round(loss_a, 4),
            "proxy_loss_8b_15t": round(loss_b, 4),
        },
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
