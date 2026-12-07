#!/usr/bin/env python3
"""Create a durable second-person approval bound to an exact cross-version comparison."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.safe_artifact import atomic_create_artifact  # noqa: E402
from services.common.private_files import hash_file_no_follow  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402


def digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("comparison", type=Path)
    parser.add_argument("--second-reviewer-id", required=True)
    parser.add_argument("--rationale", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        _, _, raw = hash_file_no_follow(args.comparison, max_bytes=8 * 1024 * 1024, collect_bytes=True)
        if raw is None:
            raise ValueError("comparison_read_failed")
        comparison = decode_unique_json(raw.decode())
        comparison_schema = decode_unique_json((ROOT / "vision/schemas/decision-review-repeatability-comparison-v1.schema.json").read_text())
        Draft202012Validator(comparison_schema).validate(comparison)
        if digest({key: value for key, value in comparison.items() if key != "comparison_sha256"}) != comparison["comparison_sha256"]:
            raise ValueError("comparison_sha256_mismatch")
        if comparison["reviewer_disposition"]["compatibility"] != "comparable" or comparison["same_implementation"]:
            raise ValueError("second_person_approval_only_applies_to_cross_version_comparable_reviews")
        primary_id = comparison["reviewer_disposition"]["reviewer_id"]
        second_id = args.second_reviewer_id.strip()
        if not second_id or len(second_id) > 200 or second_id == primary_id:
            raise ValueError("second_reviewer_must_be_non_empty_and_distinct_from_primary_reviewer")
        rationale = args.rationale.strip()
        if not rationale or len(rationale) > 2000:
            raise ValueError("rationale_must_be_non_empty_and_at_most_2000_characters")
        left_sources = comparison["left"]["calculation_implementation"].get("source_sha256", {})
        right_sources = comparison["right"]["calculation_implementation"].get("source_sha256", {})
        source_change_evidence = [{
            "path": path,
            "left_sha256": left_sources.get(path),
            "right_sha256": right_sources.get(path),
            "changed": left_sources.get(path) != right_sources.get(path),
        } for path in sorted(set(left_sources) | set(right_sources))]
        approval = {
            "schema": "aetherstack.decision-review-compatibility-approval/1",
            "comparison_sha256": comparison["comparison_sha256"],
            "primary_reviewer_id": primary_id,
            "second_reviewer_id": second_id,
            "left_implementation_sha256": digest(comparison["left"]["calculation_implementation"]),
            "right_implementation_sha256": digest(comparison["right"]["calculation_implementation"]),
            "source_change_evidence": source_change_evidence,
            "compatibility_approved": True,
            "rationale": rationale,
            "authorization_changed": False, "data_rights_verified": False,
            "held_out_execution_authorized": False, "production_access_granted": False,
        }
        approval["approval_sha256"] = digest(approval)
        schema = decode_unique_json((ROOT / "vision/schemas/decision-review-compatibility-approval-v1.schema.json").read_text())
        Draft202012Validator(schema).validate(approval)
        content = (json.dumps(approval, sort_keys=True, indent=2) + "\n").encode()
        atomic_create_artifact(args.output, content, mode=0o600)
    except Exception as exc:
        print(json.dumps({"created": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps({"created": True, "approval_sha256": approval["approval_sha256"],
                      "comparison_sha256": approval["comparison_sha256"],
                      "authorization_changed": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
