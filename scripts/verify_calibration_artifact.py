#!/usr/bin/env python3
"""Verify a tenant cohort-calibration artifact's schema, commitments, counts, and interval math."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from jsonschema import Draft202012Validator
from services.common.strict_json import decode_unique_json


def _canonical_digest(value: object) -> str:
    return hashlib.sha256(json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    ).encode("utf-8")).hexdigest()


def _wilson(successes: int, trials: int) -> dict | None:
    if trials == 0:
        return None
    import math
    z = 1.959963984540054
    rate = successes / trials
    denominator = 1 + z * z / trials
    center = (rate + z * z / (2 * trials)) / denominator
    radius = z * math.sqrt(rate * (1 - rate) / trials + z * z / (4 * trials * trials)) / denominator
    return {"lower": max(0.0, center - radius), "upper": min(1.0, center + radius)}


def verify_artifact(artifact: object) -> dict:
    if not isinstance(artifact, dict):
        raise ValueError("calibration artifact must be a JSON object")
    schema = decode_unique_json((ROOT / "vision/schemas/cohort-calibration-artifact-v1.schema.json").read_text())
    errors = sorted(Draft202012Validator(schema).iter_errors(artifact), key=lambda error: list(error.path))
    if errors:
        first = errors[0]
        raise ValueError(f"calibration artifact schema violation at {list(first.path)}: {first.message}")
    digest = artifact.get("artifact_sha256")
    if _canonical_digest({key: value for key, value in artifact.items() if key != "artifact_sha256"}) != digest:
        raise ValueError("calibration artifact SHA-256 mismatch")
    total_records = 0
    for group in artifact["groups"]:
        if group["eligible_binary_outcome_count"] != group["confirmed_count"] + group["reversed_count"]:
            raise ValueError("eligible denominator does not equal confirmed plus reversed records")
        if group["eligible_binary_outcome_count"] != len(group["contributing_records"]):
            raise ValueError("eligible denominator does not match contributing record list")
        mapping_status_counts: dict[str, int] = {}
        if group["eligible_binary_outcome_count"] > group["frozen_eligible_record_count"]:
            raise ValueError("binary outcome denominator exceeds frozen-eligible latest records")
        if group["frozen_eligible_record_count"] + group["excluded_frozen_ineligible_count"] != group["latest_record_count"]:
            raise ValueError("latest record counts do not reconcile to frozen eligibility")
        if _canonical_digest(group["contributing_records"]) != group["contributing_records_sha256"]:
            raise ValueError("contributing record SHA-256 mismatch")
        expected_rate = (
            group["confirmed_count"] / group["eligible_binary_outcome_count"]
            if group["eligible_binary_outcome_count"] else None
        )
        if group["confirmed_rate"] != expected_rate or group["wilson_95"] != _wilson(
            group["confirmed_count"], group["eligible_binary_outcome_count"]
        ):
            raise ValueError("confirmed rate or Wilson interval does not match the stated denominator")
        for member in group["contributing_records"]:
            if (member["outcome_source_class"] != group["outcome_source_class"]
                    or member["workload"] != group["workload"]
                    or member["evidence_status"] != group["evidence_status"]
                    or member["evidence_origin"] != group["evidence_origin"]):
                raise ValueError("contributing record is outside its evidence-class group")
            if (member.get("evidence_status") != "measured"
                    or member.get("outcome_source_class") != "measured"
                    or member.get("evidence_origin") != "operator_supplied"
                    or member.get("execution_evidence_verified") is not True):
                raise ValueError("calibration contributors require measured operator evidence with a verified execution chain")
            mapping = member.get("source_origin_mapping")
            if (not isinstance(mapping, dict) or mapping.get("source_reference") != member.get("outcome_source_reference")
                    or mapping.get("source_sha256") != member.get("outcome_source_sha256")
                    or mapping.get("data_rights_verified") is not False):
                raise ValueError("contributor origin mapping is missing, mismatched, or promotes rights")
            mapping_status = mapping.get("status")
            if mapping_status != "attested":
                raise ValueError("calibration contributors require a current attested source-origin mapping")
            if mapping_status == "attested" and (
                mapping.get("mapping_claim_attested") is not True
                or mapping.get("source_bytes_verified") is not True
                or mapping.get("frozen_protocol_integrity") != "verified"
            ):
                raise ValueError("attested source mapping is missing current byte or protocol checks")
            mapping_status_counts[mapping_status] = mapping_status_counts.get(mapping_status, 0) + 1
        if mapping_status_counts != group["source_origin_mapping_status_counts"]:
            raise ValueError("origin mapping status counts do not match contributor records")
        total_records += group["eligible_binary_outcome_count"]
    return {
        "valid": True, "artifact_sha256": digest, "group_count": len(artifact["groups"]),
        "eligible_binary_outcome_count": total_records,
        "data_rights_verified": False, "held_out_execution_authorized": False,
        "issuer_authenticated": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path, help="tenant-scoped calibration artifact JSON")
    args = parser.parse_args()
    try:
        artifact = decode_unique_json(args.artifact.read_text(encoding="utf-8"))
        result = verify_artifact(artifact)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
