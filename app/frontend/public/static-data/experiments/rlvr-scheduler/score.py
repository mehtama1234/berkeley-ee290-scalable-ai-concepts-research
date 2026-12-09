#!/usr/bin/env python3
"""Deterministic scorer and paired block-bootstrap engine for Plane 3 RLVR scheduler benchmark."""
from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

POLICIES = (
    "sync_grpo",
    "capped_4k_sync",
    "async_refill",
    "async_plus_curriculum",
)
BOOTSTRAP_DRAWS = 10000
BOOTSTRAP_SEED = 290


def _aggregate_arms(block_arms: list[dict[str, Any]]) -> dict[str, Any]:
    prompts = sum(a["prompts_evaluated"] for a in block_arms)
    rollouts = sum(a["rollouts_generated"] for a in block_arms)
    eff = sum(a["effective_groups"] for a in block_arms)
    zero_adv = sum(a["zero_advantage_groups"] for a in block_arms)
    zero_fail = sum(a["zero_adv_all_fail"] for a in block_arms)
    zero_pass = sum(a["zero_adv_all_pass"] for a in block_arms)
    passes = sum(a["total_passes"] for a in block_arms)
    trunc = sum(a["truncated_rollouts"] for a in block_arms)
    pref_tok = sum(a["total_prefill_tokens"] for a in block_arms)
    dec_tok = sum(a["total_decode_tokens"] for a in block_arms)
    max_strag = max(a["max_straggler_tokens"] for a in block_arms)
    v_cpu = sum(a["verifier_cpu_s"] for a in block_arms)
    busy = sum(a["worker_busy_s"] for a in block_arms)
    idle = sum(a["worker_idle_s"] for a in block_arms)
    roll_wall = sum(a["rollout_wall_s"] for a in block_arms)
    upd_wall = sum(a["update_wall_s"] for a in block_arms)
    tot_wall = sum(a["total_wall_s"] for a in block_arms)
    gpu_h = sum(a["gpu_hours"] for a in block_arms)

    return {
        "prompts_evaluated": prompts,
        "rollouts_generated": rollouts,
        "effective_groups": eff,
        "zero_advantage_groups": zero_adv,
        "zero_adv_all_fail": zero_fail,
        "zero_adv_all_pass": zero_pass,
        "zero_advantage_waste_pct": round(100.0 * zero_adv / prompts, 2) if prompts else 0.0,
        "total_passes": passes,
        "mean_pass_rate": round(passes / rollouts, 4) if rollouts else 0.0,
        "truncated_rollouts": trunc,
        "total_prefill_tokens": pref_tok,
        "total_decode_tokens": dec_tok,
        "mean_rollout_tokens": round(dec_tok / rollouts, 1) if rollouts else 0.0,
        "max_straggler_tokens": max_strag,
        "verifier_cpu_s": round(v_cpu, 4),
        "worker_busy_s": round(busy, 2),
        "worker_idle_s": round(idle, 2),
        "worker_idle_pct": round(100.0 * idle / (busy + idle), 2) if (busy + idle) > 0 else 0.0,
        "rollout_wall_s": round(roll_wall, 2),
        "update_wall_s": round(upd_wall, 2),
        "total_wall_s": round(tot_wall, 2),
        "gpu_hours": round(gpu_h, 4),
        "effective_updates_per_gpu_hour": round(eff / gpu_h, 2) if gpu_h > 0 else None,
    }


def _quantile(sorted_vals: list[float], q: float) -> float:
    n = len(sorted_vals)
    idx = q * (n - 1)
    lo = int(idx)
    hi = min(n - 1, lo + 1)
    frac = idx - lo
    return sorted_vals[lo] + frac * (sorted_vals[hi] - sorted_vals[lo])


def _paired_bootstrap(
    blocks: list[dict[str, Any]],
    cand: str,
    ref: str,
    draws: int = BOOTSTRAP_DRAWS,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, Any]:
    n = len(blocks)
    rng = random.Random(seed)

    # Observed ratio of totals
    cand_obs = _aggregate_arms([b["arms"][cand] for b in blocks])
    ref_obs = _aggregate_arms([b["arms"][ref] for b in blocks])
    obs_c = cand_obs["effective_updates_per_gpu_hour"]
    obs_r = ref_obs["effective_updates_per_gpu_hour"]
    obs_rel = None if (obs_c is None or obs_r is None or obs_r == 0) else (obs_c - obs_r) / obs_r
    obs_idle_diff = cand_obs["worker_idle_pct"] - ref_obs["worker_idle_pct"]
    obs_zero_diff = cand_obs["zero_advantage_waste_pct"] - ref_obs["zero_advantage_waste_pct"]

    rel_samples: list[float] = []
    idle_samples: list[float] = []
    zero_samples: list[float] = []
    undefined = 0

    # Pre-extract per-block tuples for fast deterministic resampling
    c_data = [
        (
            b["arms"][cand]["effective_groups"],
            b["arms"][cand]["gpu_hours"],
            b["arms"][cand]["worker_busy_s"],
            b["arms"][cand]["worker_idle_s"],
            b["arms"][cand]["zero_advantage_groups"],
            b["arms"][cand]["prompts_evaluated"],
        )
        for b in blocks
    ]
    r_data = [
        (
            b["arms"][ref]["effective_groups"],
            b["arms"][ref]["gpu_hours"],
            b["arms"][ref]["worker_busy_s"],
            b["arms"][ref]["worker_idle_s"],
            b["arms"][ref]["zero_advantage_groups"],
            b["arms"][ref]["prompts_evaluated"],
        )
        for b in blocks
    ]

    for _ in range(draws):
        idxs = [rng.randrange(n) for _ in range(n)]
        ce = sum(c_data[i][0] for i in idxs)
        cg = sum(c_data[i][1] for i in idxs)
        cb = sum(c_data[i][2] for i in idxs)
        ci = sum(c_data[i][3] for i in idxs)
        cz = sum(c_data[i][4] for i in idxs)
        cp = sum(c_data[i][5] for i in idxs)

        re = sum(r_data[i][0] for i in idxs)
        rg = sum(r_data[i][1] for i in idxs)
        rb = sum(r_data[i][2] for i in idxs)
        ri = sum(r_data[i][3] for i in idxs)
        rz = sum(r_data[i][4] for i in idxs)
        rp = sum(r_data[i][5] for i in idxs)

        if cg <= 0 or rg <= 0 or re == 0:
            undefined += 1
        else:
            c_rate = ce / cg
            r_rate = re / rg
            rel_samples.append((c_rate - r_rate) / r_rate)

        c_idle_pct = 100.0 * ci / (cb + ci)
        r_idle_pct = 100.0 * ri / (rb + ri)
        idle_samples.append(c_idle_pct - r_idle_pct)

        c_zero_pct = 100.0 * cz / cp
        r_zero_pct = 100.0 * rz / rp
        zero_samples.append(c_zero_pct - r_zero_pct)

    rel_samples.sort()
    idle_samples.sort()
    zero_samples.sort()

    rel_ci = (
        [round(_quantile(rel_samples, 0.025), 4), round(_quantile(rel_samples, 0.975), 4)]
        if rel_samples
        else None
    )
    idle_ci = [round(_quantile(idle_samples, 0.025), 2), round(_quantile(idle_samples, 0.975), 2)]
    zero_ci = [round(_quantile(zero_samples, 0.025), 2), round(_quantile(zero_samples, 0.975), 2)]

    return {
        "relative_effective_updates_gain": round(obs_rel, 4) if obs_rel is not None else None,
        "relative_gain_ci_95": rel_ci,
        "undefined_draws": undefined,
        "worker_idle_pp_diff": round(obs_idle_diff, 2),
        "worker_idle_pp_ci_95": idle_ci,
        "zero_adv_waste_pp_diff": round(obs_zero_diff, 2),
        "zero_adv_waste_pp_ci_95": zero_ci,
        "clear_positive": bool(rel_ci is not None and rel_ci[0] > 0.0 and undefined == 0),
    }


def score(ledger: dict[str, Any]) -> dict[str, Any]:
    blocks = ledger["blocks"]
    controls_failed = ledger.get("controls_failed", [])

    totals = {
        p: _aggregate_arms([b["arms"][p] for b in blocks])
        for p in POLICIES
    }

    comparisons: dict[str, dict[str, Any]] = {
        "capped_4k_sync": {
            "sync_grpo": _paired_bootstrap(blocks, "capped_4k_sync", "sync_grpo"),
        },
        "async_refill": {
            "sync_grpo": _paired_bootstrap(blocks, "async_refill", "sync_grpo"),
            "capped_4k_sync": _paired_bootstrap(blocks, "async_refill", "capped_4k_sync"),
        },
        "async_plus_curriculum": {
            "sync_grpo": _paired_bootstrap(blocks, "async_plus_curriculum", "sync_grpo"),
            "capped_4k_sync": _paired_bootstrap(blocks, "async_plus_curriculum", "capped_4k_sync"),
            "async_refill": _paired_bootstrap(blocks, "async_plus_curriculum", "async_refill"),
        },
    }

    # Pre-registered decision rule
    advance: list[str] = []
    if not controls_failed:
        for cand in ("capped_4k_sync", "async_refill", "async_plus_curriculum"):
            t = totals[cand]
            vs_sync = comparisons[cand]["sync_grpo"]
            vs_cap = comparisons[cand].get("capped_4k_sync")
            beats_sync = (
                vs_sync["relative_effective_updates_gain"] is not None
                and vs_sync["relative_effective_updates_gain"] >= 0.50
                and vs_sync["clear_positive"]
            )
            beats_cap = True if vs_cap is None else vs_cap["clear_positive"]
            meets_gates = t["worker_idle_pct"] <= 10.0 and t["zero_advantage_waste_pct"] <= 25.0
            if beats_sync and beats_cap and meets_gates:
                advance.append(cand)

    if advance:
        decision = (
            f"Advance {', '.join(advance)} to live GPU RLVR replication: cleared the >=50% effective-update/GPU-hr "
            f"threshold vs sync_grpo with 95% paired CI strictly above zero, <=10% worker idle, and <=25% zero-advantage waste."
        )
    else:
        decision = "Retain sync_grpo incumbent: no candidate cleared all pre-registered gates."

    return {
        "experiment_id": ledger["experiment_id"],
        "seed": ledger["seed"],
        "bootstrap_draws": BOOTSTRAP_DRAWS,
        "bootstrap_seed": BOOTSTRAP_SEED,
        "execution_mode": ledger["execution_mode"],
        "measured_components": ledger["measured_components"],
        "modeled_components": ledger["modeled_components"],
        "config": ledger["config"],
        "controls_failed": controls_failed,
        "totals": totals,
        "comparisons": comparisons,
        "advance": advance,
        "decision": decision,
        "block_summaries": [
            {
                "block_id": b["block_id"],
                "effective_updates_per_gpu_hour": {
                    p: b["arms"][p]["effective_updates_per_gpu_hour"] for p in POLICIES
                },
                "worker_idle_pct": {p: b["arms"][p]["worker_idle_pct"] for p in POLICIES},
                "zero_advantage_waste_pct": {
                    p: b["arms"][p]["zero_advantage_waste_pct"] for p in POLICIES
                },
            }
            for b in blocks
        ],
    }


def main() -> None:
    out_dir = Path(__file__).resolve().parent
    ledger = json.loads((out_dir / "ledger.json").read_text())
    result = score(ledger)
    (out_dir / "score.json").write_text(json.dumps(result, indent=2) + "\n")
    print(f"Wrote {out_dir / 'score.json'} (advance={result['advance']})")


if __name__ == "__main__":
    main()
