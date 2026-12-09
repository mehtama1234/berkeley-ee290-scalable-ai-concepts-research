"""Validate the Plane 5 compaction & pre-flight ledger and compute paired block-bootstrap scores."""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

ARMS = (
    "raw_append",
    "window_last1",
    "structured_compact",
    "compact_plus_preflight",
)
BOOTSTRAP_DRAWS = 10000
BOOTSTRAP_SEED = 290
ADVANCE_COST_REDUCTION_THRESHOLD = -0.15


def _validate_and_sum_arm(arm_rec: dict, deadline_s: float, max_attempts: int) -> dict:
    tasks = arm_rec["tasks"]
    for t in tasks:
        atts = t["attempts"]
        assert 1 <= len(atts) <= max_attempts
        assert t["attempts_used"] == len(atts)
        assert t["failed_attempts"] == sum(1 for a in atts if not a["passed"])
        assert t["preflight_catches"] == sum(1 for a in atts if a["preflight_caught"])
        assert t["cyclic_regressions"] == sum(1 for a in atts if a["cyclic_regression"])
        assert t["prompt_tokens"] == sum(a["prompt_tokens"] for a in atts)
        assert t["completion_tokens"] == sum(a["completion_tokens"] for a in atts)
        # Every failed and passing attempt must be charged to effective_cost_s
        summed_cost = sum(a["attempt_cost_s"] for a in atts)
        assert abs(t["effective_cost_s"] - summed_cost) < 1e-4
        assert t["accepted"] == atts[-1]["passed"]
        assert t["on_time"] == (t["effective_cost_s"] <= deadline_s)
        assert t["qualified"] == (t["accepted"] and t["on_time"])
        # No silent retries after a passing attempt
        for a in atts[:-1]:
            assert not a["passed"]

    submitted = len(tasks)
    accepted = sum(1 for t in tasks if t["accepted"])
    on_time = sum(1 for t in tasks if t["on_time"])
    qualified = sum(1 for t in tasks if t["qualified"])
    total_attempts = sum(t["attempts_used"] for t in tasks)
    failed_attempts = sum(t["failed_attempts"] for t in tasks)
    preflight_catches = sum(t["preflight_catches"] for t in tasks)
    cyclic_regressions = sum(t["cyclic_regressions"] for t in tasks)
    prompt_tokens = sum(t["prompt_tokens"] for t in tasks)
    completion_tokens = sum(t["completion_tokens"] for t in tasks)
    inference_s = sum(t["inference_s"] for t in tasks)
    preflight_wall_s = sum(t["preflight_wall_s"] for t in tasks)
    test_wall_s = sum(t["test_wall_s"] for t in tasks)
    test_cpu_s = sum(t["test_cpu_s"] for t in tasks)
    effective_cost_s = sum(t["effective_cost_s"] for t in tasks)

    return {
        "submitted": submitted,
        "accepted": accepted,
        "on_time": on_time,
        "qualified": qualified,
        "total_attempts": total_attempts,
        "failed_attempts": failed_attempts,
        "preflight_catches": preflight_catches,
        "cyclic_regressions": cyclic_regressions,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "inference_s": inference_s,
        "preflight_wall_s": preflight_wall_s,
        "test_wall_s": test_wall_s,
        "test_cpu_s": test_cpu_s,
        "effective_cost_s": effective_cost_s,
    }


def _aggregate_blocks(block_values: list[dict[str, dict]]) -> dict[str, dict]:
    totals = {}
    for arm in ARMS:
        agg = {
            k: sum(b[arm][k] for b in block_values)
            for k in block_values[0][arm]
        }
        agg["inference_s"] = round(agg["inference_s"], 6)
        agg["preflight_wall_s"] = round(agg["preflight_wall_s"], 6)
        agg["test_wall_s"] = round(agg["test_wall_s"], 6)
        agg["test_cpu_s"] = round(agg["test_cpu_s"], 6)
        agg["effective_cost_s"] = round(agg["effective_cost_s"], 6)
        agg["preflight_catch_rate"] = (
            round(agg["preflight_catches"] / agg["failed_attempts"], 4)
            if agg["failed_attempts"]
            else 0.0
        )
        agg["effective_cost_s_per_qualified"] = (
            round(agg["effective_cost_s"] / agg["qualified"], 6)
            if agg["qualified"]
            else None
        )
        totals[arm] = agg
    return totals


def _unit_cost(tot: dict) -> float | None:
    return tot["effective_cost_s"] / tot["qualified"] if tot["qualified"] else None


def score_ledger(ledger: dict) -> dict:
    deadline_s = ledger["deadline_s"]
    max_attempts = ledger["max_attempts"]
    controls = ledger["controls"]

    failed_controls = sorted(
        tid
        for tid, c in controls.items()
        if c["original_passed"] or not c["reference_passed"]
    )

    # Validate calibration split (2 blocks, 8 tasks)
    cal_blocks = ledger["calibration_blocks"]
    assert sorted(b["block"] for b in cal_blocks) == [0, 1]
    cal_ids = set()
    cal_values = []
    for b in cal_blocks:
        assert {a["arm"] for a in b["arms"]} == set(ARMS) and len(b["arms"]) == 4
        b_ids = {t["task_id"] for t in b["arms"][0]["tasks"]}
        assert len(b_ids) == 4 and not (b_ids & cal_ids)
        cal_ids.update(b_ids)
        for a in b["arms"]:
            assert {t["task_id"] for t in a["tasks"]} == b_ids
        cal_values.append(
            {a["arm"]: _validate_and_sum_arm(a, deadline_s, max_attempts) for a in b["arms"]}
        )
    assert cal_ids == {f"Cal/{i}" for i in range(8)}

    # Validate held-out split (8 disjoint blocks, 32 tasks)
    eval_blocks = ledger["heldout_blocks"]
    assert sorted(b["block"] for b in eval_blocks) == list(range(8))
    eval_ids = set()
    eval_values = []
    for b in eval_blocks:
        assert {a["arm"] for a in b["arms"]} == set(ARMS) and len(b["arms"]) == 4
        b_ids = {t["task_id"] for t in b["arms"][0]["tasks"]}
        assert len(b_ids) == 4 and not (b_ids & eval_ids)
        eval_ids.update(b_ids)
        for a in b["arms"]:
            assert {t["task_id"] for t in a["tasks"]} == b_ids
        eval_values.append(
            {a["arm"]: _validate_and_sum_arm(a, deadline_s, max_attempts) for a in b["arms"]}
        )
    assert eval_ids == {f"Eval/{i}" for i in range(32)}

    calibration_totals = _aggregate_blocks(cal_values)
    totals = _aggregate_blocks(eval_values)

    # Paired block-bootstrap across the 8 disjoint 4-task held-out blocks
    rng = random.Random(BOOTSTRAP_SEED)
    draws = [[rng.randrange(len(eval_values)) for _ in range(len(eval_values))] for _ in range(BOOTSTRAP_DRAWS)]

    comparisons_vs_raw = {}
    for cand in ("window_last1", "structured_compact", "compact_plus_preflight"):
        comparisons_vs_raw[cand] = _bootstrap_pair(
            eval_values, draws, cand, "raw_append", totals, failed_controls
        )

    # Incremental comparison isolating AST pre-flight on top of structured compaction
    preflight_vs_compact = _bootstrap_pair(
        eval_values,
        draws,
        "compact_plus_preflight",
        "structured_compact",
        totals,
        failed_controls,
    )

    advance = [
        cand
        for cand, res in comparisons_vs_raw.items()
        if res["clear"]
    ]

    if advance:
        best = min(advance, key=lambda a: totals[a]["effective_cost_s_per_qualified"])
        decision_verdict = (
            f"Advance {best} to live-LLM endpoint replication "
            f"(cleared >=15% unit-cost reduction gate vs raw_append with 95% CI upper bound < 0 "
            f"and zero control failures)."
        )
    else:
        decision_verdict = (
            "Retain raw_append pending stronger evidence "
            "(no candidate cleared all pre-registered advancement gates)."
        )

    return {
        "schema_version": ledger["schema_version"],
        "execution_mode": ledger["execution_mode"],
        "platform": ledger["platform"],
        "python_version": ledger["python_version"],
        "max_attempts": max_attempts,
        "deadline_s": deadline_s,
        "bootstrap_draws": BOOTSTRAP_DRAWS,
        "bootstrap_seed": BOOTSTRAP_SEED,
        "advance_threshold_fraction": ADVANCE_COST_REDUCTION_THRESHOLD,
        "cost_model": ledger["cost_model"],
        "what_is_measured": ledger["what_is_measured"],
        "what_requires_live_llm_endpoint": ledger["what_requires_live_llm_endpoint"],
        "controls_failed": failed_controls,
        "calibration_totals": calibration_totals,
        "totals": totals,
        "comparisons_vs_raw_append": comparisons_vs_raw,
        "preflight_vs_structured_compact": preflight_vs_compact,
        "advance": advance,
        "decision_verdict": decision_verdict,
    }


def _bootstrap_pair(
    eval_values: list[dict[str, dict]],
    draws: list[list[int]],
    cand: str,
    ref: str,
    totals: dict[str, dict],
    failed_controls: list[str],
) -> dict:
    effects = []
    qual_deltas = []
    for sample in draws:
        c_qual = sum(eval_values[i][cand]["qualified"] for i in sample)
        r_qual = sum(eval_values[i][ref]["qualified"] for i in sample)
        qual_deltas.append(c_qual - r_qual)
        if c_qual and r_qual:
            c_cost = sum(eval_values[i][cand]["effective_cost_s"] for i in sample)
            r_cost = sum(eval_values[i][ref]["effective_cost_s"] for i in sample)
            if r_cost > 0:
                effects.append((c_cost / c_qual) / (r_cost / r_qual) - 1.0)
    effects.sort()
    qual_deltas.sort()
    bounds = (
        [
            round(effects[int(0.025 * (len(effects) - 1))], 6),
            round(effects[int(0.975 * (len(effects) - 1))], 6),
        ]
        if effects
        else None
    )
    qual_bounds = [
        qual_deltas[int(0.025 * (len(qual_deltas) - 1))],
        qual_deltas[int(0.975 * (len(qual_deltas) - 1))],
    ]
    c_ratio = _unit_cost(totals[cand])
    r_ratio = _unit_cost(totals[ref])
    delta = round(c_ratio / r_ratio - 1.0, 6) if (c_ratio is not None and r_ratio) else None
    undefined = len(draws) - len(effects)
    clear = bool(
        not failed_controls
        and delta is not None
        and delta <= ADVANCE_COST_REDUCTION_THRESHOLD
        and undefined == 0
        and bounds is not None
        and bounds[1] < 0.0
        and totals[cand]["qualified"] >= totals[ref]["qualified"]
    )
    return {
        "fraction_difference": delta,
        "interval": bounds,
        "qualified_delta": totals[cand]["qualified"] - totals[ref]["qualified"],
        "qualified_delta_interval": qual_bounds,
        "undefined": undefined,
        "clear": clear,
    }


if __name__ == "__main__":
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent
    ledger_path = root / "ledger.json"
    score_path = Path(sys.argv[2]) if len(sys.argv) > 2 else root / "score.json"
    ledger = json.loads(ledger_path.read_text())
    scored = score_ledger(ledger)
    score_path.write_text(json.dumps(scored, indent=2) + "\n")
    print(f"Wrote verified score to {score_path}")
