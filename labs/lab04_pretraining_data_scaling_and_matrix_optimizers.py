#!/usr/bin/env python3
"""Zero-GPU Lab 04: Inference-Aware Overtraining, Repetition Decay & Matrix-Orthogonalized Updates."""
from __future__ import annotations

import math


def chinchilla_loss(N: float, D: float) -> float:
    # Standard Hoffmann et al. parametric form (E=1.69, A=406.4, alpha=0.34, B=410.7, beta=0.28)
    return 1.69 + 406.4 / (N**0.34) + 410.7 / (D**0.28)


def simulate() -> dict:
    # 1. Compare training-only Chinchilla optimum vs inference-aware lifecycle optimum for target loss L=2.05
    target_loss = 2.05
    candidates = []
    # Sweep N from 1B to 100B, solve for D that hits target_loss
    for i in range(10, 1001, 5):
        N = i * 1e8  # 1B to 100B
        rem = target_loss - 1.69 - 406.4 / (N**0.34)
        if rem <= 0.005:
            continue
        D = (410.7 / rem) ** (1.0 / 0.28)
        c_train = 6.0 * N * D
        # Serving 20T inference tokens over model lifetime (~20B requests x 1K tokens)
        d_inf = 20e12
        c_total = c_train + 2.0 * N * d_inf
        candidates.append((N, D, c_train, c_total))

    best_train = min(candidates, key=lambda x: x[2])
    best_lifecycle = min(candidates, key=lambda x: x[3])

    # 2. Effective unique token decay under epoch repetition (Muennighoff-style exponential half-life)
    # 1T unique tokens repeated 1x vs 8x with repetition decay factor R_D = 15
    unique_t = 1.0
    eff_1_epoch = unique_t
    eff_8_epochs = unique_t + 15.0 * unique_t * (1.0 - math.exp(-(8.0 - 1.0) / 15.0))
    # Naive 8x without decay would be 8.0T; marginal gain of epochs 2..8 shrinks
    marginal_efficiency_8x = (eff_8_epochs / 8.0)

    # 3. Ill-conditioned 2D optimization: scalar gradient descent vs normalized orthogonal-direction step
    # Minimize 0.5 * (100 * x^2 + 1 * y^2) from (1.0, 1.0)
    x_s, y_s = 1.0, 1.0
    x_m, y_m = 1.0, 1.0
    lr_s = 0.015
    lr_m = 0.05
    for _ in range(40):
        # Scalar GD (high condition number = 100 slows y-direction)
        gx_s, gy_s = 100.0 * x_s, 1.0 * y_s
        x_s -= lr_s * gx_s
        y_s -= lr_s * gy_s
        # Equalized per-direction step (1D analogy of orthogonalized Muon update)
        gx_m, gy_m = 100.0 * x_m, 1.0 * y_m
        x_m -= lr_m * (1.0 if gx_m > 0 else -1.0) * min(1.0, abs(gx_m))
        y_m -= lr_m * (1.0 if gy_m > 0 else -1.0) * min(1.0, abs(gy_m))

    loss_scalar = 0.5 * (100.0 * x_s * x_s + y_s * y_s)
    loss_orth = 0.5 * (100.0 * x_m * x_m + y_m * y_m)

    return {
        "lab_id": "lab04_pretraining_data_scaling_and_matrix_optimizers",
        "topic": "Inference-Aware Overtraining, Repetition Decay & Matrix-Preconditioned Updates",
        "fundamental_limit": "sample_support",
        "metrics": {
            "chinchilla_opt_N_billions": round(best_train[0] / 1e9, 2),
            "chinchilla_opt_D_over_N": round(best_train[1] / best_train[0], 1),
            "lifecycle_opt_N_billions_at_20T_inf": round(best_lifecycle[0] / 1e9, 2),
            "lifecycle_opt_D_over_N": round(best_lifecycle[1] / best_lifecycle[0], 1),
            "lifecycle_compute_saving_x": round(best_train[3] / best_lifecycle[3], 2),
            "effective_tokens_after_8_epochs_on_1T_unique": round(eff_8_epochs, 2),
            "repetition_efficiency_at_8x": round(marginal_efficiency_8x, 2),
            "ill_conditioned_loss_scalar_vs_equalized": f"{loss_scalar:.4f} vs {loss_orth:.4f}",
        },
        "takeaway": (
            f"At target loss 2.05, training-only Chinchilla picks a {best_train[0]/1e9:.1f}B model ({best_train[1]/best_train[0]:.1f} tok/param), "
            f"whereas accounting for 20T serving tokens shifts the optimum to a {best_lifecycle[0]/1e9:.1f}B model overtrained to "
            f"{best_lifecycle[1]/best_lifecycle[0]:.1f} tok/param—cutting total lifecycle compute by {best_train[3]/best_lifecycle[3]:.2f}x."
        ),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
