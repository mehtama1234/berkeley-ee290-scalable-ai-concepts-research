import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from scripts.check_matched_block_metrics import MAX_JSON_BYTES, MatchedMetricsError, inspect_source


ROOT = Path(__file__).resolve().parents[3]
FIXTURE = ROOT / "app/backend/tests/fixtures/decision-record-matched-block-metrics.synthetic.json"


def test_preflight_reports_digest_and_source_pointers():
    report = inspect_source(FIXTURE)
    assert report["status"] == "valid"
    assert report["block_count"] == 1
    assert report["blocks"] == [{
        "block_id": "private-evidence-block", "eligible_tasks": 2,
        "source_json_pointer": "/blocks/0",
    }]
    assert len(report["sha256"]) == 64
    assert "data rights" in report["limitations"][1]


def test_preflight_rejects_duplicate_json_properties_and_semantic_count_errors(tmp_path):
    duplicate = tmp_path / "duplicate.json"
    duplicate.write_text('{"schema_version":1,"schema_version":1,"blocks":[]}', encoding="utf-8")
    with pytest.raises(MatchedMetricsError, match="duplicate JSON property"):
        inspect_source(duplicate)

    value = json.loads(FIXTURE.read_text())
    value["blocks"][0]["policies"]["aetherstack"]["accepted"] = 3
    invalid = tmp_path / "invalid.json"
    invalid.write_text(json.dumps(value), encoding="utf-8")
    with pytest.raises(MatchedMetricsError, match="accepted exceeds submitted"):
        inspect_source(invalid)

    impossible_overlap = json.loads(FIXTURE.read_text())
    metrics = impossible_overlap["blocks"][0]["policies"]["aetherstack"]
    metrics.update({"submitted": 2, "accepted": 2, "on_time": 2, "accepted_on_time": 1})
    impossible_path = tmp_path / "impossible-overlap.json"
    impossible_path.write_text(json.dumps(impossible_overlap), encoding="utf-8")
    with pytest.raises(MatchedMetricsError, match="below the minimum possible overlap"):
        inspect_source(impossible_path)

    excessive_interventions = json.loads(FIXTURE.read_text())
    excessive_interventions["blocks"][0]["policies"]["aetherstack"]["human_interventions"] = 3
    interventions_path = tmp_path / "excessive-interventions.json"
    interventions_path.write_text(json.dumps(excessive_interventions), encoding="utf-8")
    with pytest.raises(MatchedMetricsError, match="human_interventions exceeds submitted"):
        inspect_source(interventions_path)


def test_preflight_rejects_oversized_and_symlink_sources(tmp_path):
    oversized = tmp_path / "oversized.json"
    oversized.write_bytes(b" " * (MAX_JSON_BYTES + 1))
    with pytest.raises(MatchedMetricsError, match="exceeds"):
        inspect_source(oversized)

    link = tmp_path / "linked.json"
    link.symlink_to(FIXTURE)
    with pytest.raises(MatchedMetricsError, match="without following links"):
        inspect_source(link)

    real_parent = tmp_path / "real-parent"
    real_parent.mkdir()
    (real_parent / "metrics.json").write_bytes(FIXTURE.read_bytes())
    linked_parent = tmp_path / "linked-parent"
    linked_parent.symlink_to(real_parent, target_is_directory=True)
    with pytest.raises(MatchedMetricsError, match="without following directory links"):
        inspect_source(linked_parent / "metrics.json")


def test_cli_emits_machine_readable_report_and_nonzero_for_invalid_source(tmp_path):
    command = [sys.executable, str(ROOT / "scripts/check_matched_block_metrics.py")]
    valid = subprocess.run(command + [str(FIXTURE)], capture_output=True, text=True, check=False)
    assert valid.returncode == 0
    assert json.loads(valid.stdout)["status"] == "valid"

    invalid_path = tmp_path / "invalid.json"
    invalid_path.write_text("{}", encoding="utf-8")
    invalid = subprocess.run(command + [str(invalid_path)], capture_output=True, text=True, check=False)
    assert invalid.returncode == 2
    assert json.loads(invalid.stderr)["status"] == "invalid"
