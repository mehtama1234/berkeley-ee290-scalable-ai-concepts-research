#!/usr/bin/env python3
"""Reverify a registered reviewer-transition bundle against its registry entry."""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_registry_checkpoint import MAX_BYTES, canonical_digest, read_file
from scripts.external_audit_pin_review_registry import validate_registry
from scripts.external_audit_pin_policy_rotation import verify_authorization
from scripts.external_audit_pin_origin_review import verify_review
from scripts.external_audit_pin_rotation_evidence_bundle import verify_bundle
from services.common.strict_json import decode_unique_json


def verify_registered_bundle(*, registry_path: Path, expected_registry_sha256: str,
        bundle_dir: Path, expected_bundle_sha256: str, bundle_reference: str) -> dict:
    registry_raw = read_file(registry_path, MAX_BYTES)
    if hashlib.sha256(registry_raw).hexdigest() != expected_registry_sha256:
        raise ValueError("external_audit_pin_rotation_bundle_registry_pin_mismatch")
    records = validate_registry(registry_raw)
    matching = [record for record in records
        if record.get("policy_rotation_bundle_sha256") == expected_bundle_sha256]
    if len(matching) != 1:
        raise ValueError("external_audit_pin_rotation_bundle_registry_reference_missing_or_duplicate")
    entry = matching[0]
    if entry.get("policy_rotation_bundle_reference") != bundle_reference:
        raise ValueError("external_audit_pin_rotation_bundle_reference_mismatch")
    sequence = entry["sequence"]
    lines = registry_raw.splitlines(keepends=True)
    prior_registry_sha256 = hashlib.sha256(b"".join(lines[:sequence - 1])).hexdigest()
    prior = records[sequence - 2] if sequence > 1 else None
    if prior is None:
        raise ValueError("external_audit_pin_rotation_bundle_previous_entry_missing")
    bundle = verify_bundle(bundle_dir=bundle_dir,
        expected_bundle_sha256=expected_bundle_sha256,
        expected_previous_registry_sha256=prior_registry_sha256,
        expected_authorization_sha256=entry["policy_rotation_authorization_sha256"],
        expected_review_sha256=entry["review_sha256"])
    roles = bundle["artifact_sha256_by_role"]
    file_path = lambda role: Path(bundle_dir) / f"{role}.artifact"
    for role, path in (("authorization", file_path("authorization")),
                       ("authorization_signature", file_path("authorization_signature")),
                       ("proposed_review", file_path("proposed_review")),
                       ("proposed_review_signature", file_path("proposed_review_signature")),
                       ("previous_reviewer_public_key", file_path("previous_reviewer_public_key")),
                       ("previous_policy", file_path("previous_policy")),
                       ("next_reviewer_public_key", file_path("next_reviewer_public_key")),
                       ("next_policy", file_path("next_policy")),
                       ("inventory", file_path("inventory")),
                       ("inspection_manifest", file_path("inspection_manifest"))):
        if hashlib.sha256(read_file(path, MAX_BYTES)).hexdigest() != roles[role]:
            raise ValueError("external_audit_pin_rotation_bundle_artifact_digest_mismatch")
    authorization = decode_unique_json(read_file(file_path("authorization"), MAX_BYTES).decode("utf-8"))
    review = decode_unique_json(read_file(file_path("proposed_review"), MAX_BYTES).decode("utf-8"))
    if not isinstance(authorization, dict) or not isinstance(review, dict):
        raise ValueError("external_audit_pin_rotation_bundle_receipts_invalid")
    inventory_path = file_path("inventory")
    inventory = decode_unique_json(read_file(inventory_path, MAX_BYTES).decode("utf-8"))
    if (not isinstance(inventory, dict)
            or inventory.get("schema") != "aetherstack.external-audit-evidence-inventory/1"
            or canonical_digest({key: value for key, value in inventory.items()
                if key != "inventory_sha256"}) != entry["inventory_sha256"]):
        raise ValueError("external_audit_pin_rotation_bundle_inventory_mismatch")
    inspection_sha256 = hashlib.sha256(read_file(file_path("inspection_manifest"), MAX_BYTES)).hexdigest()
    if inspection_sha256 != entry["inspection_manifest_sha256"]:
        raise ValueError("external_audit_pin_rotation_bundle_inspection_mismatch")
    try:
        auth_issued = datetime.fromisoformat(authorization["issued_at"].replace("Z", "+00:00"))
        review_issued = datetime.fromisoformat(review["issued_at"].replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError):
        raise ValueError("external_audit_pin_rotation_bundle_receipt_time_invalid") from None
    authorization_report = verify_authorization(
        authorization_path=file_path("authorization"),
        signature_path=file_path("authorization_signature"),
        public_key_path=file_path("previous_reviewer_public_key"),
        trust_manifest_path=file_path("previous_policy"),
        trust_manifest_sha256=prior["trust_manifest_sha256"],
        expected_bindings={
            "previous_policy_sha256": prior["trust_manifest_sha256"],
            "next_policy_sha256": entry["trust_manifest_sha256"],
            "previous_reviewer_key_id": prior["reviewer_key_id"],
            "next_reviewer_key_id": entry["reviewer_key_id"],
            "previous_review_sha256": prior["review_sha256"],
            "next_review_sha256": entry["review_sha256"],
            "inventory_sha256": entry["inventory_sha256"],
            "inspection_manifest_sha256": entry["inspection_manifest_sha256"]},
        expected_sequence=entry["review_sequence"],
        expected_authorizer_id=prior["reviewer_id"], now=auth_issued)
    review_report = verify_review(review_path=file_path("proposed_review"),
        signature_path=file_path("proposed_review_signature"),
        public_key_path=file_path("next_reviewer_public_key"),
        trust_manifest_path=file_path("next_policy"),
        trust_manifest_sha256=entry["trust_manifest_sha256"],
        expected_inventory_sha256=entry["inventory_sha256"],
        expected_inspection_manifest_sha256=entry["inspection_manifest_sha256"],
        expected_pins=entry["reviewed_pins"], now=review_issued)
    if (authorization_report["authorization_sha256"] != entry["policy_rotation_authorization_sha256"]
            or authorization_report["authorizer_id"] != entry["policy_rotation_authorizer_id"]
            or authorization_report["authorizer_key_id"] != entry["policy_rotation_authorizer_key_id"]
            or review_report["review_sha256"] != entry["review_sha256"]
            or review_report["reviewer_id"] != entry["reviewer_id"]):
        raise ValueError("external_audit_pin_rotation_bundle_registry_binding_mismatch")
    return {"verified": True, "bundle_sha256": expected_bundle_sha256,
        "registry_sha256": expected_registry_sha256, "registry_entry_sequence": sequence,
        "current_registry_head_sequence": len(records), "historical_entry": sequence < len(records),
        "authorization_sha256": authorization_report["authorization_sha256"],
        "authorizer_id": authorization_report["authorizer_id"],
        "proposed_review_sha256": review_report["review_sha256"],
        "bundle_artifact_count": bundle["artifact_count"],
        "authorization_changed": False, "production_access_granted": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--registry", type=Path, required=True)
    parser.add_argument("--registry-sha256", required=True)
    parser.add_argument("--bundle-dir", type=Path, required=True)
    parser.add_argument("--bundle-sha256", required=True)
    parser.add_argument("--bundle-reference", required=True)
    args = parser.parse_args()
    try:
        result = verify_registered_bundle(registry_path=args.registry,
            expected_registry_sha256=args.registry_sha256, bundle_dir=args.bundle_dir,
            expected_bundle_sha256=args.bundle_sha256, bundle_reference=args.bundle_reference)
        print(json.dumps(result, sort_keys=True))
        return 0
    except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"verified": False, "error": str(exc),
            "authorization_changed": False, "production_access_granted": False}, sort_keys=True))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
