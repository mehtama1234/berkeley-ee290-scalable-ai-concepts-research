#!/usr/bin/env python3
"""Deterministic Zero-GPU Lab 04: Variance Reduction + Matrix Preconditioning (MARS-M Intuition)."""
from __future__ import annotations

import math
import random


def loss_fn(w: list[list[float]], cond: float = 25.0) -> float:
    return 0.5 * (w[0][0] ** 2 + cond * (w[0][1] ** 2) + w[1][0] ** 2 + cond * (w[1][1] ** 2))


def grad_fn(w: list[list[float]], noise_std: float, rng: random.Random, cond: float = 25.0) -> list[list[float]]:
    return [
        [w[0][0] + rng.gauss(0.0, noise_std), cond * w[0][1] + rng.gauss(0.0, noise_std)],
        [w[1][0] + rng.gauss(0.0, noise_std), cond * w[1][1] + rng.gauss(0.0, noise_std)],
    ]


def orthogonalize_2x2(m: list[list[float]]) -> list[list[float]]:
    norm = math.sqrt(sum(x * x for row in m for x in row)) + 1e-12
    x = [[v / norm for v in row] for row in m]
    for _ in range(3):
        xt_x = [
            [x[0][0] * x[0][0] + x[1][0] * x[1][0], x[0][0] * x[0][1] + x[1][0] * x[1][1]],
            [x[0][1] * x[0][0] + x[1][1] * x[1][0], x[0][1] * x[0][1] + x[1][1] * x[1][1]],
        ]
        x_xtx = [
            [x[0][0] * xt_x[0][0] + x[0][1] * xt_x[1][0], x[0][0] * xt_x[0][1] + x[0][1] * xt_x[1][1]],
            [x[1][0] * xt_x[0][0] + x[1][1] * xt_x[1][0], x[1][0] * xt_x[0][1] + x[1][1] * xt_x[1][1]],
        ]
        x = [[1.5 * x[i][j] - 0.5 * x_xtx[i][j] for j in range(2)] for i in range(2)]
    return x


def simulate(seed: int = 42) -> dict:
    steps = 120
    cond = 1.0
    noise_std = 4.0
    lr_sgd = 0.05

    # 1. Plain noisy SGD
    rng1 = random.Random(seed)
    w_sgd = [[2.0, 2.0], [2.0, 2.0]]
    for _ in range(steps):
        g = grad_fn(w_sgd, noise_std, rng1, cond=cond)
        w_sgd = [[w_sgd[i][j] - lr_sgd * g[i][j] for j in range(2)] for i in range(2)]

    # 2. Variance-reduced momentum + Matrix Orthogonalization (MARS-M style)
    rng2 = random.Random(seed)
    w_mars_m = [[2.0, 2.0], [2.0, 2.0]]
    m = [[0.0, 0.0], [0.0, 0.0]]
    beta = 0.9
    prev_g = [[0.0, 0.0], [0.0, 0.0]]
    for t in range(steps):
        g = grad_fn(w_mars_m, noise_std, rng2, cond=cond)
        if t == 0:
            m = g
        else:
            m = [[beta * m[i][j] + (1.0 - beta) * g[i][j] + beta * (g[i][j] - prev_g[i][j]) * 0.5 for j in range(2)] for i in range(2)]
        prev_g = g
        orth_u = orthogonalize_2x2(m)
        m_rms = math.sqrt(sum(v * v for row in m for v in row) / 4.0)
        lr_t = 0.05 * min(1.0, m_rms)
        w_mars_m = [[w_mars_m[i][j] - lr_t * orth_u[i][j] for j in range(2)] for i in range(2)]

    l_sgd = loss_fn(w_sgd, cond=cond)
    l_mars = loss_fn(w_mars_m, cond=cond)

    return {
        "lab_id": "lab04_mars_muon_optimizers",
        "title": "Noisy SGD vs. Variance-Reduced Matrix Orthogonalization (MARS-M)",
        "passed": l_mars < l_sgd,
        "metrics": {
            "initial_loss": round(loss_fn([[2.0, 2.0], [2.0, 2.0]], cond=cond), 4),
            "noisy_sgd_final_loss": round(l_sgd, 4),
            "mars_m_final_loss": round(l_mars, 4),
            "loss_ratio_sgd_over_mars_m": round(l_sgd / max(l_mars, 1e-9), 2),
        },
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
