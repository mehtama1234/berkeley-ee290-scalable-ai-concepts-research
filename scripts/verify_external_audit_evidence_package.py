#!/usr/bin/env python3
"""Verify one pinned external-audit evidence inventory and its retention bindings."""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.check_external_audit_provider_intake import evaluate_intake
from scripts.decision_review_registry_checkpoint import MAX_BYTES
from scripts.external_audit_evidence_inventory import verify_inventory
from scripts.decision_review_registry_checkpoint import canonical_digest
from scripts.verify_controller_intent_retention import verify_controller_intent_retention
from services.common.private_files import hash_file_no_follow
from services.common.strict_json import decode_unique_json


def _read(path: Path) -> bytes:
    _, _, raw = hash_file_no_follow(path, max_bytes=MAX_BYTES, collect_bytes=True)
    if raw is None:
        raise ValueError("external_audit_evidence_read_failed")
    return raw


def _timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.utcoffset() is None:
        raise ValueError("external_audit_evidence_timestamp_requires_timezone")
    return parsed.astimezone(timezone.utc)


def verify_external_audit_evidence_package(*, package_root: Path, inventory_path: Path,
        expected_inventory_sha256: str, ledger_path: Path,
        checkpoint_public_key_sha256: str, provider_public_key_sha256: str,
        attestor_public_key_sha256: str, custody_trust_manifest_sha256: str,
        pin_origin_review_path: Path | None = None,
        pin_origin_review_signature_path: Path | None = None,
        pin_origin_review_public_key_path: Path | None = None,
        pin_origin_review_trust_manifest_path: Path | None = None,
        pin_origin_review_trust_manifest_sha256: str | None = None,
        pin_origin_review_registry_path: Path | None = None,
        pin_origin_review_registry_sha256: str | None = None,
        pin_origin_inspection_manifest_path: Path | None = None,
        pin_origin_inspection_manifest_sha256: str | None = None,
        pin_origin_registry_checkpoint_path: Path | None = None,
        pin_origin_registry_checkpoint_signature_path: Path | None = None,
        pin_origin_registry_checkpoint_public_key_path: Path | None = None,
        pin_origin_registry_checkpoint_trust_manifest_path: Path | None = None,
        pin_origin_registry_checkpoint_trust_manifest_sha256: str | None = None,
        pin_origin_registry_checkpoint_sha256: str | None = None,
        now=None) -> dict:
    first = verify_inventory(package_root, inventory_path)
    if first["inventory_sha256"] != expected_inventory_sha256:
        raise ValueError("external_audit_evidence_inventory_pin_mismatch")
    if not first["required_artifacts_present"]:
        raise ValueError("external_audit_evidence_package_incomplete")
    review_args = (pin_origin_review_path, pin_origin_review_signature_path,
        pin_origin_review_public_key_path, pin_origin_review_trust_manifest_path,
        pin_origin_review_trust_manifest_sha256, pin_origin_review_registry_path,
        pin_origin_review_registry_sha256, pin_origin_inspection_manifest_path,
        pin_origin_inspection_manifest_sha256)
    checkpoint_args = (pin_origin_registry_checkpoint_path,
        pin_origin_registry_checkpoint_signature_path,
        pin_origin_registry_checkpoint_public_key_path,
        pin_origin_registry_checkpoint_trust_manifest_path,
        pin_origin_registry_checkpoint_trust_manifest_sha256,
        pin_origin_registry_checkpoint_sha256)
    if any(value is not None for value in checkpoint_args):
        if not all(value is not None for value in checkpoint_args):
            raise ValueError("external_audit_pin_registry_checkpoint_inputs_must_be_complete")
        if not all(value is not None for value in review_args):
            raise ValueError("external_audit_pin_registry_checkpoint_requires_review_registry")
    pin_origin_review = {"status": "not_provided", "review_sha256": None,
        "reviewer_id": None, "reviewer_key_id": None, "trust_manifest_sha256": None,
        "reviewed_pin_count": 0, "reviewer_receipt_verified": False,
        "registry_sha256": None, "registry_entry_count": 0, "registry_head_sequence": None,
        "reviewer_key_rotation_count": 0, "reviewer_policy_rotation_count": 0,
        "policy_rotation_authorization_sha256": None,
        "policy_rotation_authorizer_id": None, "policy_rotation_authorizer_key_id": None,
        "policy_rotation_bundle_sha256": None, "policy_rotation_bundle_reference": None,
        "inspection_manifest_sha256": None, "inspection_manifest_capture_sha256": None,
        "inspection_retrieved_by": None, "inspection_captured_source_count": 0,
        "inspection_all_pin_digests_match": False,
        "pin_origin_independently_verified": False}
    registry_checkpoint = {"status": "not_provided", "checkpoint_sha256": None,
        "checkpoint_owner_id": None, "checkpoint_signer_key_id": None,
        "trust_manifest_sha256": None, "registry_sha256": None,
        "entry_count": None, "last_entry_sha256": None,
        "production_access_granted": False}
    review_before = registry_before = capture_report = None
    if any(value is not None for value in review_args):
        if not all(value is not None for value in review_args):
            raise ValueError("external_audit_pin_origin_review_inputs_must_be_complete")
        from scripts.external_audit_pin_origin_review import verify_review
        from scripts.external_audit_pin_review_registry import reconcile_registry
        from scripts.external_audit_pin_source_capture import verify_capture_manifest
        review_before = _read(pin_origin_review_path)
        registry_before = _read(pin_origin_review_registry_path)
        expected_pins = {"checkpoint_public_key": checkpoint_public_key_sha256,
            "provider_public_key": provider_public_key_sha256,
            "attestor_public_key": attestor_public_key_sha256,
            "custody_trust_manifest": custody_trust_manifest_sha256}
        capture_report = verify_capture_manifest(
            manifest_path=pin_origin_inspection_manifest_path,
            expected_manifest_sha256=pin_origin_inspection_manifest_sha256,
            expected_inventory_sha256=expected_inventory_sha256,
            expected_pins=expected_pins)
        pin_origin_review = verify_review(review_path=pin_origin_review_path,
            signature_path=pin_origin_review_signature_path,
            public_key_path=pin_origin_review_public_key_path,
            trust_manifest_path=pin_origin_review_trust_manifest_path,
            trust_manifest_sha256=pin_origin_review_trust_manifest_sha256,
            expected_inventory_sha256=expected_inventory_sha256,
            expected_inspection_manifest_sha256=pin_origin_inspection_manifest_sha256,
            expected_pins=expected_pins, now=now)
        capture_sources = {item["pin_name"]: item for item in capture_report["sources"]}
        review_sources = {item["pin_name"]: item for item in pin_origin_review["reviewed_sources"]}
        if set(capture_sources) != set(review_sources):
            raise ValueError("external_audit_pin_review_source_coverage_mismatch")
        for name in capture_sources:
            captured, reviewed = capture_sources[name], review_sources[name]
            if (reviewed["pin_sha256"] != captured["observed_sha256"]
                    or reviewed["source_reference"] != captured["source_reference"]
                    or reviewed["source_owner"] != captured["source_owner"]):
                raise ValueError("external_audit_pin_review_does_not_match_captured_source")
        registry_report = reconcile_registry(pin_origin_review_registry_path)
        if registry_report["registry_sha256"] != pin_origin_review_registry_sha256:
            raise ValueError("external_audit_pin_review_registry_pin_mismatch")
        if (registry_report["head_review_sha256"] != pin_origin_review["review_sha256"]
                or registry_report["head_review_action"] != pin_origin_review["review_action"]
                or registry_report["head_inventory_sha256"] != expected_inventory_sha256
                or registry_report["head_inspection_manifest_sha256"] != pin_origin_inspection_manifest_sha256
                or registry_report["head_reviewed_pins"] != pin_origin_review["reviewed_pins"]
                or registry_report["head_reviewer_key_id"] != pin_origin_review["reviewer_key_id"]
                or registry_report["head_trust_manifest_sha256"] != pin_origin_review["trust_manifest_sha256"]):
            raise ValueError("external_audit_pin_review_is_not_current_registry_head")
        if any(value is not None for value in checkpoint_args):
            from scripts.external_audit_pin_review_registry_checkpoint import verify_checkpoint
            registry_checkpoint = verify_checkpoint(
                checkpoint_path=pin_origin_registry_checkpoint_path,
                signature_path=pin_origin_registry_checkpoint_signature_path,
                public_key_path=pin_origin_registry_checkpoint_public_key_path,
                trust_manifest_path=pin_origin_registry_checkpoint_trust_manifest_path,
                trust_manifest_sha256=pin_origin_registry_checkpoint_trust_manifest_sha256,
                registry_path=pin_origin_review_registry_path,
                expected_checkpoint_sha256=pin_origin_registry_checkpoint_sha256)
            if registry_checkpoint["registry_sha256"] != registry_report["registry_sha256"]:
                raise ValueError("external_audit_pin_registry_checkpoint_registry_mismatch")
        pin_origin_review.update({
            "registry_sha256": registry_report["registry_sha256"],
            "registry_entry_count": registry_report["review_count"],
            "registry_head_sequence": registry_report["head_sequence"],
            "reviewer_key_rotation_count": registry_report["reviewer_key_rotation_count"],
            "reviewer_policy_rotation_count": registry_report["reviewer_policy_rotation_count"],
            "policy_rotation_authorization_sha256": registry_report["head_policy_rotation_authorization_sha256"],
            "policy_rotation_authorizer_id": registry_report["head_policy_rotation_authorizer_id"],
            "policy_rotation_authorizer_key_id": registry_report["head_policy_rotation_authorizer_key_id"],
            "policy_rotation_bundle_sha256": registry_report["head_policy_rotation_bundle_sha256"],
            "policy_rotation_bundle_reference": registry_report["head_policy_rotation_bundle_reference"],
            "inspection_manifest_sha256": capture_report["manifest_file_sha256"],
            "inspection_manifest_capture_sha256": capture_report["capture_sha256"],
            "inspection_retrieved_by": capture_report["retrieved_by"],
            "inspection_captured_source_count": capture_report["captured_source_count"],
            "inspection_all_pin_digests_match": capture_report["all_pin_digests_match"],
        })
        if pin_origin_review["review_action"] == "revoke":
            pin_origin_review["status"] = "revoked"
        if _read(pin_origin_review_path) != review_before:
            raise ValueError("external_audit_pin_origin_review_changed_during_verification")
        if _read(pin_origin_review_registry_path) != registry_before:
            raise ValueError("external_audit_pin_review_registry_changed_during_verification")
    root = package_root.resolve(strict=True)
    inventory_raw = _read(inventory_path)
    inventory = decode_unique_json(inventory_raw.decode("utf-8"))
    if canonical_digest({key: value for key, value in inventory.items()
            if key != "inventory_sha256"}) != expected_inventory_sha256:
        raise ValueError("external_audit_evidence_inventory_changed")
    paths = {item["role"]: root.joinpath(*PurePosixPath(item["path"]).parts)
        for item in inventory["artifacts"]}
    intake_raw = _read(paths["provider_intake"])
    intake = decode_unique_json(intake_raw.decode("utf-8"))
    intake_report = evaluate_intake(intake_raw)
    if intake_report["intake_complete"] is not True:
        raise ValueError("external_audit_provider_intake_incomplete")
    if intake.get("status") != "operator_reviewed":
        raise ValueError("external_audit_provider_intake_not_reviewed")

    retention = verify_controller_intent_retention(
        ledger_path=ledger_path,
        checkpoint_path=paths["controller_checkpoint"],
        retrieved_checkpoint_path=paths["retrieved_checkpoint"],
        checkpoint_public_key_path=paths["checkpoint_public_key"],
        checkpoint_public_key_sha256=checkpoint_public_key_sha256,
        attestation_path=paths["retention_attestation"],
        provider_receipt_evidence_path=paths["provider_receipt"],
        provider_observation_path=paths["provider_observation"],
        provider_public_key_path=paths["provider_public_key"],
        provider_public_key_sha256=provider_public_key_sha256,
        attestor_public_key_path=paths["attestor_public_key"],
        attestor_public_key_sha256=attestor_public_key_sha256,
        custody_receipt_path=paths["custody_receipt"],
        custody_signature_path=paths["custody_signature"],
        custody_signer_public_key_path=paths["custody_signer_public_key"],
        custody_trust_manifest_path=paths["custody_trust_manifest"],
        custody_trust_manifest_sha256=custody_trust_manifest_sha256,
        now=now)

    provider = intake["provider"]
    receipt = intake["receipt_contract"]
    retrieval = intake["retrieval"]
    retention_claim = intake["retention"]
    if provider["provider_id"] != retention["provider_id_claim"]:
        raise ValueError("provider_intake_provider_id_mismatch")
    if receipt["signer_key_sha256"] != provider_public_key_sha256:
        raise ValueError("provider_intake_signer_pin_mismatch")
    if retrieval["object_identity_reference"] != retention["object_identity"]:
        raise ValueError("provider_intake_object_identity_mismatch")
    if retention_claim["external_receipt_id"] != retention["external_receipt_id"]:
        raise ValueError("provider_intake_external_receipt_id_mismatch")

    checkpoint = decode_unique_json(_read(paths["controller_checkpoint"]).decode("utf-8"))
    retention_days = retention_claim["minimum_days"]
    if (_timestamp(retention["retention_until"]) - _timestamp(checkpoint["created_at"])).total_seconds() < retention_days * 86400:
        raise ValueError("provider_intake_minimum_retention_not_met")

    # Re-hash after all semantic checks to reject package changes during verification.
    final = verify_inventory(package_root, inventory_path)
    if final["inventory_sha256"] != expected_inventory_sha256:
        raise ValueError("external_audit_evidence_inventory_changed")
    if capture_report is not None:
        capture_final = verify_capture_manifest(
            manifest_path=pin_origin_inspection_manifest_path,
            expected_manifest_sha256=pin_origin_inspection_manifest_sha256,
            expected_inventory_sha256=expected_inventory_sha256,
            expected_pins=expected_pins)
        if capture_final != capture_report:
            raise ValueError("pin_source_capture_changed_during_package_verification")
        if _read(pin_origin_review_path) != review_before:
            raise ValueError("external_audit_pin_origin_review_changed_during_verification")
        if _read(pin_origin_review_registry_path) != registry_before:
            raise ValueError("external_audit_pin_review_registry_changed_during_verification")
    return {
        "schema": "aetherstack.external-audit-evidence-package-verification/1",
        "inventory_integrity_verified": True,
        "inventory_sha256": expected_inventory_sha256,
        "required_artifacts_present": True,
        "provider_intake_preflight_passed": True,
        "provider_intake_bindings_match_retention_evidence": True,
        "retention_verification": retention,
        "pin_origin_reviewer_receipt": pin_origin_review,
        "pin_origin_registry_checkpoint": registry_checkpoint,
        "provider_identity_independently_verified": False,
        "external_retention_verified": False,
        "production_access_granted": False,
        "deployment_triggered": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("package-root", "inventory", "ledger"):
        parser.add_argument("--" + name, required=True, type=Path)
    for name in ("inventory-sha256", "checkpoint-public-key-sha256", "provider-public-key-sha256",
                 "attestor-public-key-sha256", "custody-trust-manifest-sha256"):
        parser.add_argument("--" + name, required=True)
    for name in ("pin-origin-review", "pin-origin-review-signature", "pin-origin-review-public-key",
                 "pin-origin-review-trust-manifest", "pin-origin-review-registry"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--pin-origin-review-trust-manifest-sha256")
    parser.add_argument("--pin-origin-review-registry-sha256")
    parser.add_argument("--pin-origin-inspection-manifest", type=Path)
    parser.add_argument("--pin-origin-inspection-manifest-sha256")
    for name in ("pin-origin-registry-checkpoint", "pin-origin-registry-checkpoint-signature",
                 "pin-origin-registry-checkpoint-public-key", "pin-origin-registry-checkpoint-trust-manifest"):
        parser.add_argument("--" + name, type=Path)
    parser.add_argument("--pin-origin-registry-checkpoint-trust-manifest-sha256")
    parser.add_argument("--pin-origin-registry-checkpoint-sha256")
    args = parser.parse_args()
    try:
        report = verify_external_audit_evidence_package(
            package_root=args.package_root, inventory_path=args.inventory,
            expected_inventory_sha256=args.inventory_sha256, ledger_path=args.ledger,
            checkpoint_public_key_sha256=args.checkpoint_public_key_sha256,
            provider_public_key_sha256=args.provider_public_key_sha256,
            attestor_public_key_sha256=args.attestor_public_key_sha256,
            custody_trust_manifest_sha256=args.custody_trust_manifest_sha256,
            pin_origin_review_path=args.pin_origin_review,
            pin_origin_review_signature_path=args.pin_origin_review_signature,
            pin_origin_review_public_key_path=args.pin_origin_review_public_key,
            pin_origin_review_trust_manifest_path=args.pin_origin_review_trust_manifest,
            pin_origin_review_trust_manifest_sha256=args.pin_origin_review_trust_manifest_sha256,
            pin_origin_review_registry_path=args.pin_origin_review_registry,
            pin_origin_review_registry_sha256=args.pin_origin_review_registry_sha256,
            pin_origin_inspection_manifest_path=args.pin_origin_inspection_manifest,
            pin_origin_inspection_manifest_sha256=args.pin_origin_inspection_manifest_sha256,
            pin_origin_registry_checkpoint_path=args.pin_origin_registry_checkpoint,
            pin_origin_registry_checkpoint_signature_path=args.pin_origin_registry_checkpoint_signature,
            pin_origin_registry_checkpoint_public_key_path=args.pin_origin_registry_checkpoint_public_key,
            pin_origin_registry_checkpoint_trust_manifest_path=args.pin_origin_registry_checkpoint_trust_manifest,
            pin_origin_registry_checkpoint_trust_manifest_sha256=args.pin_origin_registry_checkpoint_trust_manifest_sha256,
            pin_origin_registry_checkpoint_sha256=args.pin_origin_registry_checkpoint_sha256)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc),
            "external_retention_verified": False, "production_access_granted": False,
            "deployment_triggered": False}, sort_keys=True))
        return 2
    print(json.dumps({"ok": True, **report}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
