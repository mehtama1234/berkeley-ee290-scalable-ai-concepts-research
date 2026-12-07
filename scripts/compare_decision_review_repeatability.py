#!/usr/bin/env python3
"""Create a reviewer-disposition-gated side-by-side comparison of two replay manifests."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from jsonschema import Draft202012Validator, ValidationError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.replay_decision_review_uncertainty import (  # noqa: E402
    MAX_PACKET_BYTES, REPEATABILITY_MANIFEST_SCHEMA, _canonical_digest, _repeatability_schema,
)
from services.common.private_files import hash_file_no_follow  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402
from scripts.safe_artifact import atomic_create_artifact  # noqa: E402


def load_manifest(path: Path) -> tuple[dict, str]:
    digest, _, raw = hash_file_no_follow(path, max_bytes=MAX_PACKET_BYTES, collect_bytes=True)
    if raw is None:
        raise ValueError("manifest_read_failed")
    manifest = decode_unique_json(raw.decode("utf-8"))
    if not isinstance(manifest, dict) or manifest.get("schema") != REPEATABILITY_MANIFEST_SCHEMA:
        raise ValueError("unsupported repeatability manifest schema")
    Draft202012Validator(_repeatability_schema()).validate(manifest)
    expected_digest = manifest.get("manifest_sha256")
    observed_digest = _canonical_digest({key: value for key, value in manifest.items() if key != "manifest_sha256"})
    if expected_digest != observed_digest:
        raise ValueError("repeatability manifest SHA-256 mismatch")
    return manifest, digest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("left", type=Path)
    parser.add_argument("right", type=Path)
    parser.add_argument("--compatibility-disposition", required=True,
                        choices=("comparable", "not_comparable"),
                        help="reviewer's explicit compatibility decision")
    parser.add_argument("--reviewer-id", required=True, help="reviewer identity as supplied by caller")
    parser.add_argument("--rationale", required=True, help="review rationale")
    parser.add_argument("--output", type=Path, help="create a mode-0600, no-overwrite durable comparison report")
    args = parser.parse_args()
    if not args.reviewer_id.strip() or len(args.reviewer_id) > 200 or not args.rationale.strip() or len(args.rationale) > 2000:
        parser.error("reviewer-id and rationale must be non-empty and within their documented limits")
    try:
        left, left_file_sha = load_manifest(args.left)
        right, right_file_sha = load_manifest(args.right)
    except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError, ValidationError) as exc:
        print(json.dumps({"valid_input": False, "error": str(exc)}, sort_keys=True))
        return 2

    left_impl, right_impl = left["calculation_implementation"], right["calculation_implementation"]
    same_implementation = left_impl == right_impl
    projections = {}
    for name in ("uncertainty", "point", "feasibility", "gate_components"):
        left_value = left["expected_projection_values"][name]
        right_value = right["expected_projection_values"][name]
        projections[name] = {
            "left_sha256": left["expected_projection_sha256"][name],
            "right_sha256": right["expected_projection_sha256"][name],
            "hashes_equal": left["expected_projection_sha256"][name] == right["expected_projection_sha256"][name],
            "left_values": left_value,
            "right_values": right_value,
            "values_equal": left_value == right_value,
        }
    cross_version_compatibility_asserted = args.compatibility_disposition == "comparable" and not same_implementation
    report = {
        "schema": "aetherstack.decision-review-repeatability-comparison/1",
        "valid_input": True,
        "left": {"manifest_sha256": left["manifest_sha256"], "file_sha256": left_file_sha,
                 "origin_packet_sha256": left["origin_packet_sha256"], "calculation_implementation": left_impl},
        "right": {"manifest_sha256": right["manifest_sha256"], "file_sha256": right_file_sha,
                  "origin_packet_sha256": right["origin_packet_sha256"], "calculation_implementation": right_impl},
        "same_implementation": same_implementation,
        "projection_comparison": projections,
        "reviewer_disposition": {
            "compatibility": args.compatibility_disposition,
            "reviewer_id": args.reviewer_id,
            "rationale": args.rationale,
            "authenticated": False,
            "cross_version_compatibility_asserted_by_reviewer": cross_version_compatibility_asserted,
        },
        "comparison_interpretable": args.compatibility_disposition == "comparable" and same_implementation,
        "second_person_approval_required": args.compatibility_disposition == "comparable" and not same_implementation,
        "source_evidence_reauthenticated": False,
        "task_rows_included": False,
        "authorization_changed": False,
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "production_access_granted": False,
    }
    report["comparison_sha256"] = _canonical_digest(report)
    report_schema = decode_unique_json((ROOT / "vision/schemas/decision-review-repeatability-comparison-v1.schema.json").read_text())
    Draft202012Validator.check_schema(report_schema)
    Draft202012Validator(report_schema).validate(report)
    if args.output is not None:
        atomic_create_artifact(args.output, (json.dumps(report, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
