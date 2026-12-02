import json
from pathlib import Path

import pytest


DATA = Path(__file__).resolve().parents[1] / "public/static-data/experiments/public-patch-trial/public-trial.json"


def test_measured_policy_totals_and_decisions():
    report = json.loads(DATA.read_text())
    assert set(report["summary"]) == {"native", "evict", "30s", "300s"}
    native = report["summary"]["native"]
    for policy, summary in report["summary"].items():
        blocks = [b for b in report["blocks"] if b["policy"] == policy]
        assert {(b["pair"], b["repetition"]) for b in blocks} == {(0, 0), (0, 1), (1, 0), (1, 1)}
        tasks = [t for b in blocks for t in b["tasks"]]
        assert len(tasks) == summary["submitted"] == 8
        for task in tasks:
            attempts = task["attempts"]
            assert 1 <= len(attempts) <= 2
            assert len(task["calls"]) == len(attempts) + 1
            if task["accepted"]:
                assert attempts[-1]["diff"] and attempts[-1]["passed"]
                assert attempts[-1]["passed_cases_before_stop"] == attempts[-1]["cases"] > 0
            assert task["qualified"] == (task["accepted"] and task["latency_s"] <= 60)
        for key in ("accepted", "on_time", "qualified"):
            assert summary[key] == sum(t[key] for t in tasks)
        for key in ("reused", "prefilled"):
            assert summary[key] == sum(c[key] for t in tasks for c in t["calls"])
        assert summary["retries"] == sum(len(t["attempts"]) - 1 for t in tasks)
        cpu = sum(b["server_cpu_s"] + b["driver_cpu_s"] + b["test_cpu_s"] for b in blocks)
        assert summary["cpu_s"] == pytest.approx(cpu)
        if summary["qualified"]:
            assert summary["cpu_per_qualified"] == pytest.approx(cpu / summary["qualified"])
        else:
            assert summary["cpu_per_qualified"] is None
        if policy != "native":
            decision = report["decision"][policy]
            assert decision["advance"] == bool(native["qualified"] and summary["qualified"] >= native["qualified"]
                and summary["cpu_per_qualified"] < native["cpu_per_qualified"] and all(decision["lower_cost_by_pair"]))
