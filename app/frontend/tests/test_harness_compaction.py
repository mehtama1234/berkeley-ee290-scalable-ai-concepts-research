"""Verify Plane 5 harness compaction ledger, scoring reproducibility, accounting, and decision gates."""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "public/static-data/experiments/harness-compaction"
LIVE_ROOT = ROOT / "live-llm-run-47044203397"
REPLICATION_ROOT = ROOT / "live-llm-run-47194727242"
ARMS = ("raw_append", "window_last1", "structured_compact", "compact_plus_preflight")


def _load_scorer():
    spec = importlib.util.spec_from_file_location("harness_compaction_score", ROOT / "score.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_score_replays_ledger_exactly():
    scorer = _load_scorer()
    ledger = json.loads((ROOT / "ledger.json").read_text())
    published = json.loads((ROOT / "score.json").read_text())
    recomputed = scorer.score_ledger(ledger)
    assert recomputed == published


def test_schema_and_evidence_boundary_fields():
    score = json.loads((ROOT / "score.json").read_text())
    required = {
        "schema_version",
        "execution_mode",
        "max_attempts",
        "deadline_s",
        "bootstrap_draws",
        "bootstrap_seed",
        "advance_threshold_fraction",
        "cost_model",
        "what_is_measured",
        "what_requires_live_llm_endpoint",
        "controls_failed",
        "calibration_totals",
        "totals",
        "comparisons_vs_raw_append",
        "preflight_vs_structured_compact",
        "advance",
        "decision_verdict",
    }
    assert required.issubset(score.keys())
    assert score["execution_mode"] in {
        "local_deterministic_real_ast_and_subprocess",
        "live_llm_endpoint",
    }
    assert len(score["what_is_measured"]) >= 3
    assert len(score["what_requires_live_llm_endpoint"]) >= 2
    assert score["controls_failed"] == []
    assert set(score["totals"].keys()) == set(ARMS)
    assert set(score["calibration_totals"].keys()) == set(ARMS)


def test_accounting_and_numerator_denominator_integrity():
    ledger = json.loads((ROOT / "ledger.json").read_text())
    score = json.loads((ROOT / "score.json").read_text())
    deadline_s = ledger["deadline_s"]

    # Every control must fail on original buggy code and pass on canonical reference
    assert len(ledger["controls"]) == 40
    for tid, ctrl in ledger["controls"].items():
        assert ctrl["original_passed"] is False, f"Original passed on {tid}"
        assert ctrl["reference_passed"] is True, f"Reference failed on {tid}"

    # Verify every failed attempt is charged in held-out and calibration blocks
    for split_key, expected_blocks in (("calibration_blocks", 2), ("heldout_blocks", 8)):
        blocks = ledger[split_key]
        assert len(blocks) == expected_blocks
        for blk in blocks:
            for arm_rec in blk["arms"]:
                for task in arm_rec["tasks"]:
                    atts = task["attempts"]
                    assert 1 <= len(atts) <= ledger["max_attempts"]
                    assert task["attempts_used"] == len(atts)
                    assert task["failed_attempts"] == sum(not a["passed"] for a in atts)
                    assert abs(task["effective_cost_s"] - sum(a["attempt_cost_s"] for a in atts)) < 1e-4
                    assert task["prompt_tokens"] == sum(a["prompt_tokens"] for a in atts)
                    assert task["completion_tokens"] == sum(a["completion_tokens"] for a in atts)
                    assert task["on_time"] == (task["effective_cost_s"] <= deadline_s)
                    assert task["qualified"] == (task["accepted"] and task["on_time"])
                    for failed_att in atts[:-1]:
                        assert not failed_att["passed"]
                        assert failed_att["attempt_cost_s"] > 0

    # Verify arm-level numerator/denominator integrity
    for arm, tot in score["totals"].items():
        assert tot["submitted"] == 32
        assert tot["qualified"] <= min(tot["accepted"], tot["on_time"])
        assert tot["qualified"] >= tot["accepted"] + tot["on_time"] - tot["submitted"]
        assert abs(tot["effective_cost_s_per_qualified"] - tot["effective_cost_s"] / tot["qualified"]) < 1e-5
        expected_pf_rate = tot["preflight_catches"] / tot["failed_attempts"] if tot["failed_attempts"] else 0.0
        assert abs(tot["preflight_catch_rate"] - expected_pf_rate) < 1e-4
        if arm == "compact_plus_preflight":
            assert tot["preflight_catches"] > 0
            assert tot["preflight_catch_rate"] > 0
        else:
            assert tot["preflight_catches"] == 0


def test_ci_bounds_and_decision_rule_gates():
    scorer = _load_scorer()
    ledger = json.loads((ROOT / "ledger.json").read_text())
    score = json.loads((ROOT / "score.json").read_text())

    for cand, comp in score["comparisons_vs_raw_append"].items():
        assert comp["undefined"] == 0
        lo, hi = comp["interval"]
        assert lo <= hi
        expected_clear = (
            score["controls_failed"] == []
            and comp["fraction_difference"] <= score["advance_threshold_fraction"]
            and hi < 0.0
            and score["totals"][cand]["qualified"] >= score["totals"]["raw_append"]["qualified"]
        )
        assert comp["clear"] is expected_clear

    # Synthetic gate check: a single failed control MUST block advancement
    bad_ledger = copy.deepcopy(ledger)
    bad_ledger["controls"]["Eval/0"]["original_passed"] = True
    bad_score = scorer.score_ledger(bad_ledger)
    assert bad_score["controls_failed"] == ["Eval/0"]
    assert bad_score["advance"] == []
    assert all(not c["clear"] for c in bad_score["comparisons_vs_raw_append"].values())


def test_live_qwen_run_provenance_score_and_registered_decision():
    scorer = _load_scorer()
    ledger_bytes = (LIVE_ROOT / "ledger.json").read_bytes()
    score_bytes = (LIVE_ROOT / "score.json").read_bytes()
    provenance = json.loads((LIVE_ROOT / "provenance.json").read_text())
    ledger = json.loads(ledger_bytes)
    score = json.loads(score_bytes)

    assert provenance["workflow_run_id"] == 47044203397
    assert provenance["head_sha"] == "eddd23f9edb65bda471cd341920cbaa46150ede9"
    assert hashlib.sha256(ledger_bytes).hexdigest() == provenance["ledger_sha256"]
    assert hashlib.sha256(score_bytes).hexdigest() == provenance["score_sha256"]
    assert score["execution_mode"] == "live_llm_endpoint"
    assert score["cost_model"]["llm_model"] == "qwen2.5-coder-7b-instruct"
    assert scorer.score_ledger(ledger) == score
    assert score["controls_failed"] == []
    assert score["advance"] == ["structured_compact"]
    assert score["comparisons_vs_raw_append"]["structured_compact"]["clear"]
    assert not score["comparisons_vs_raw_append"]["compact_plus_preflight"]["clear"]
    assert "Human code-review acceptance" in " ".join(score["what_requires_live_llm_endpoint"])


def test_live_qwen_replication_replays_and_fails_registered_advance_gate():
    scorer = _load_scorer()
    ledger_bytes = (REPLICATION_ROOT / "ledger.json").read_bytes()
    score_bytes = (REPLICATION_ROOT / "score.json").read_bytes()
    provenance = json.loads((REPLICATION_ROOT / "provenance.json").read_text())
    ledger = json.loads(ledger_bytes)
    score = json.loads(score_bytes)

    assert provenance["workflow_run_id"] == 47194727242
    assert provenance["artifact_id"] == 15772554808
    assert provenance["head_sha"] == "8bb71b215fb0c9e1fdfda8db7b6b3941bd87a18d"
    assert hashlib.sha256(ledger_bytes).hexdigest() == provenance["ledger_sha256"]
    assert hashlib.sha256(score_bytes).hexdigest() == provenance["score_sha256"]
    assert score["execution_mode"] == "live_llm_endpoint"
    assert score["cost_model"]["llm_model"] == "qwen2.5-coder-7b-instruct"
    assert score["deadline_s"] == 60.0
    assert scorer.score_ledger(ledger) == score
    assert score["controls_failed"] == []
    assert score["advance"] == []
    assert "Retain raw_append" in score["decision_verdict"]

    structured = score["comparisons_vs_raw_append"]["structured_compact"]
    preflight = score["comparisons_vs_raw_append"]["compact_plus_preflight"]
    assert math.isclose(structured["fraction_difference"], -0.083326, abs_tol=1e-6)
    assert math.isclose(structured["interval"][0], -0.137027, abs_tol=1e-6)
    assert math.isclose(structured["interval"][1], -0.031086, abs_tol=1e-6)
    assert not structured["clear"]
    assert math.isclose(preflight["fraction_difference"], -0.091307, abs_tol=1e-6)
    assert not preflight["clear"]
    assert score["totals"]["structured_compact"]["qualified"] == 26
    assert score["totals"]["raw_append"]["qualified"] == 26

    original_score = json.loads((LIVE_ROOT / "score.json").read_text())
    assert original_score["comparisons_vs_raw_append"]["structured_compact"]["clear"]
