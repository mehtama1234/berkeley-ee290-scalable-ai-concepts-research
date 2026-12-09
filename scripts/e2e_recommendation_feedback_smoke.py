#!/usr/bin/env python3
"""Run the isolated synthetic preflight-to-feedback-package workflow."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
TEST = ROOT / "app/backend/tests/test_recommendation_feedback_package.py"
CASE = "test_actual_synthetic_preflights_flow_through_review_package_and_status_clis"


def main() -> int:
    if importlib.util.find_spec("pytest") is None:
        print("recommendation feedback smoke requires pytest", file=sys.stderr)
        return 2
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", f"{TEST}::{CASE}"],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    if result.returncode:
        if result.stdout:
            print(result.stdout, end="", file=sys.stderr)
        if result.stderr:
            print(result.stderr, end="", file=sys.stderr)
        return result.returncode
    print(json.dumps({
        "schema": "aetherstack.recommendation-feedback-smoke-summary/1",
        "status": "passed",
        "evidence_status": "synthetic",
        "mechanics_only": True,
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "production_access_granted": False,
        "operator_identity_independently_authenticated": False,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
