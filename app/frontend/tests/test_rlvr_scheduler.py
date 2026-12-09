"""Verify Plane 3 RLVR scheduler benchmark accounting, verifier controls, 95% CIs, and decision rule."""
from __future__ import annotations

import copy
import importlib.util
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1] / "public/static-data/experiments/rlvr-scheduler"
POLICIES = ("sync_grpo", "capped_4k_sync", "async_refill", "async_plus_curriculum")


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_rlvr_scheduler_score_reproducibility_and_metadata():
    scorer = _load_module("rlvr_score", ROOT / "score.py")
    ledger = json.loads((ROOT / "ledger.json").read_text())
    published = json.loads((ROOT / "score.json").read_text())

    assert scorer.score(ledger) == published
    assert ledger["controls_failed"] == []
    assert published["controls_failed"] == []
    assert published["execution_mode"] == "hybrid_measured_verifier_modeled_inference"
    assert len(published["measured_components"]) >= 3
    assert len(published["modeled_components"]) >= 3
    assert len(ledger["blocks"]) == 12


def test_rlvr_scheduler_accounting_invariants():
    ledger = json.loads((ROOT / "ledger.json").read_text())
    num_workers = ledger["config"]["num_workers"]
    group_size = ledger["config"]["group_size"]
    cap_tokens = ledger["config"]["cap_tokens"]
    assert num_workers == 8
    assert group_size == 8

    total_truncated_capped = 0
    for block in ledger["blocks"]:
        for policy in POLICIES:
            arm = block["arms"][policy]
            prompts = arm["prompts_evaluated"]
            rollouts = arm["rollouts_generated"]
            assert prompts == 16
            assert rollouts == prompts * group_size

            # Zero-advantage waste math
            assert arm["effective_groups"] + arm["zero_advantage_groups"] == prompts
            assert arm["zero_adv_all_fail"] + arm["zero_adv_all_pass"] == arm["zero_advantage_groups"]
            expected_waste = 100.0 * arm["zero_advantage_groups"] / prompts
            assert arm["zero_advantage_waste_pct"] == pytest.approx(expected_waste, abs=1e-3)

            # Worker utilization & conservation of worker-seconds
            busy = arm["worker_busy_s"]
            idle = arm["worker_idle_s"]
            assert busy > 0.0
            assert idle >= 0.0
            assert busy + idle == pytest.approx(num_workers * arm["rollout_wall_s"], rel=1e-5)
            expected_idle_pct = 100.0 * idle / (busy + idle)
            assert 0.0 <= arm["worker_idle_pct"] < 100.0
            assert arm["worker_idle_pct"] == pytest.approx(expected_idle_pct, abs=1e-3)

            # Real Python verifier execution time must be strictly positive
            assert arm["verifier_cpu_s"] > 0.0

            # Wall-clock, GPU-hours, and effective updates/GPU-hr
            assert arm["total_wall_s"] == pytest.approx(arm["rollout_wall_s"] + arm["update_wall_s"], rel=1e-5)
            expected_gpu_h = (num_workers * arm["total_wall_s"]) / 3600.0
            assert arm["gpu_hours"] == pytest.approx(expected_gpu_h, rel=1e-5)
            expected_rate = arm["effective_groups"] / arm["gpu_hours"]
            assert arm["effective_updates_per_gpu_hour"] == pytest.approx(expected_rate, rel=1e-3)

            # Token cap enforcement
            if policy == "capped_4k_sync":
                assert arm["max_straggler_tokens"] <= cap_tokens
                total_truncated_capped += arm["truncated_rollouts"]
            else:
                assert arm["truncated_rollouts"] == 0

    assert total_truncated_capped > 0


def test_rlvr_scheduler_cis_and_preregistered_decision_rule():
    scorer = _load_module("rlvr_score", ROOT / "score.py")
    ledger = json.loads((ROOT / "ledger.json").read_text())
    published = json.loads((ROOT / "score.json").read_text())

    totals = published["totals"]
    # Async refill dramatically lowers straggler idle vs sync policies
    assert totals["async_refill"]["worker_idle_pct"] < totals["capped_4k_sync"]["worker_idle_pct"]
    assert totals["capped_4k_sync"]["worker_idle_pct"] < totals["sync_grpo"]["worker_idle_pct"]
    # Curriculum router dramatically lowers zero-advantage waste vs uniform policies
    assert totals["async_plus_curriculum"]["zero_advantage_waste_pct"] < totals["async_refill"]["zero_advantage_waste_pct"]
    assert totals["async_plus_curriculum"]["zero_advantage_waste_pct"] <= 25.0
    assert totals["async_plus_curriculum"]["worker_idle_pct"] <= 10.0

    # Paired 95% CIs are well-formed and zero undefined draws
    for cand, refs in published["comparisons"].items():
        for ref, comp in refs.items():
            assert comp["undefined_draws"] == 0, f"{cand} vs {ref} had undefined draws"
            for key in ("relative_gain_ci_95", "worker_idle_pp_ci_95", "zero_adv_waste_pp_ci_95"):
                lo, hi = comp[key]
                assert lo <= hi, f"{cand} vs {ref} {key} inverted: {lo} > {hi}"

    # Pre-registered advancement check
    assert published["advance"] == ["async_plus_curriculum"]
    vs_sync = published["comparisons"]["async_plus_curriculum"]["sync_grpo"]
    assert vs_sync["relative_effective_updates_gain"] >= 0.50
    assert vs_sync["relative_gain_ci_95"][0] > 0.0
    assert vs_sync["clear_positive"] is True

    # Failed verifier controls must block advancement
    broken_ledger = copy.deepcopy(ledger)
    broken_ledger["controls_failed"] = ["mod_linear:reference_failed"]
    broken_score = scorer.score(broken_ledger)
    assert broken_score["advance"] == []


def test_real_python_verifier_controls_live():
    bench = _load_module("rlvr_bench", ROOT / "benchmark.py")
    assert bench.run_controls() == []
