"""Load a separately pinned Lab 09 calibration estimate for review-only UI display."""
from __future__ import annotations

import json
from pathlib import Path

from jsonschema import Draft202012Validator

from .loaders import ROOT
from scripts.decision_review_registry_checkpoint import canonical_digest
from services.common.private_files import hash_file_no_follow
from services.common.strict_json import decode_unique_json

SCHEMA_PATH = ROOT / "vision/schemas/lab09-calibration-estimate-v1.schema.json"


def unavailable_status() -> dict:
    return {"schema": "aetherstack.lab09-runtime-pin-review-status/1", "status": "unconfigured",
        "estimate_sha256": None, "calibration_input_sha256": None,
        "deployment_policy_sha256": None, "deployment_owner_id": None,
        "deployment_policy_signature_verified": False,
        "checkpoint_current_registry_head_matched": False,
        "deployment_policy_succession_pin_matched": False, "deployment_policy_sequence": None,
        "deployment_policy_previous_sha256": None,
        "deployment_policy_registry_sha256": None,
        "deployment_policy_registry_entry_count": None,
        "deployment_policy_registry_head_entry_sha256": None,
        "deployment_policy_registry_current_head_matched": False,
        "deployment_policy_registry_origin_independently_authenticated": False,
        "deployment_policy_succession_checkpoint_sha256": None,
        "deployment_policy_succession_checkpoint_sequence": None,
        "deployment_policy_succession_checkpoint_owner_id": None,
        "deployment_policy_succession_checkpoint_signature_verified": False,
        "deployment_policy_succession_checkpoint_current_head_matched": False,
        "deployment_policy_succession_head_pin_sha256": None,
        "deployment_policy_succession_head_pin_read_only_mount_verified": False,
        "deployment_policy_succession_checkpoint_origin_independently_authenticated": False,
        "deployment_policy_succession_head_pin_origin_independently_authenticated": False,
        "trust_root_origin_independently_verified": False,
        "rollback_protection_independently_verified": False,
        "held_out_execution_authorized": False, "production_authorization": False}


def load_status(path_value: str | None, expected_sha256: str | None) -> dict:
    if not path_value and not expected_sha256:
        return unavailable_status()
    if not path_value or not expected_sha256 or len(expected_sha256) != 64 or any(c not in "0123456789abcdef" for c in expected_sha256):
        return {**unavailable_status(), "status": "invalid_configuration"}
    path = Path(path_value)
    try:
        resolved = path.resolve(strict=True)
        if resolved.is_relative_to(ROOT.resolve()):
            return {**unavailable_status(), "status": "invalid_configuration"}
        observed, _, raw = hash_file_no_follow(path, max_bytes=32 * 1024 * 1024, collect_bytes=True)
        if raw is None or observed != expected_sha256:
            return {**unavailable_status(), "status": "digest_mismatch"}
        estimate = decode_unique_json(raw.decode("utf-8"))
        schema = decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))
        Draft202012Validator(schema).validate(estimate)
        actual = canonical_digest({key: value for key, value in estimate.items() if key != "artifact_sha256"})
        if actual != estimate.get("artifact_sha256"):
            return {**unavailable_status(), "status": "invalid_estimate"}
        provenance = estimate.get("trust_pin_provenance_evidence", {})
        return {"schema": "aetherstack.lab09-runtime-pin-review-status/1", "status": "externally_pinned_report",
            "estimate_sha256": observed, "calibration_input_sha256": estimate.get("calibration_input_sha256"),
            "deployment_policy_sha256": provenance.get("runtime_pin_origin_review_deployment_policy_sha256"),
            "deployment_owner_id": provenance.get("runtime_pin_origin_review_deployment_owner_id"),
            "deployment_policy_signature_verified": provenance.get("runtime_pin_origin_review_deployment_policy_verified") is True,
            "checkpoint_current_registry_head_matched": provenance.get("runtime_pin_origin_review_registry_current_head_matched") is True,
            "deployment_policy_succession_pin_matched": provenance.get("runtime_pin_origin_review_deployment_policy_succession_pin_matched") is True,
            "deployment_policy_sequence": provenance.get("runtime_pin_origin_review_deployment_policy_sequence"),
            "deployment_policy_previous_sha256": provenance.get("runtime_pin_origin_review_deployment_policy_previous_sha256"),
            "deployment_policy_registry_sha256": provenance.get("runtime_pin_origin_review_deployment_policy_registry_sha256"),
            "deployment_policy_registry_entry_count": provenance.get("runtime_pin_origin_review_deployment_policy_registry_entry_count"),
            "deployment_policy_registry_head_entry_sha256": provenance.get("runtime_pin_origin_review_deployment_policy_registry_head_entry_sha256"),
            "deployment_policy_registry_current_head_matched": provenance.get("runtime_pin_origin_review_deployment_policy_registry_current_head_matched") is True,
            "deployment_policy_registry_origin_independently_authenticated": False,
            "deployment_policy_succession_checkpoint_sha256": provenance.get("runtime_pin_origin_review_deployment_policy_succession_checkpoint_sha256"),
            "deployment_policy_succession_checkpoint_sequence": provenance.get("runtime_pin_origin_review_deployment_policy_succession_checkpoint_sequence"),
            "deployment_policy_succession_checkpoint_owner_id": provenance.get("runtime_pin_origin_review_deployment_policy_succession_checkpoint_owner_id"),
            "deployment_policy_succession_checkpoint_signature_verified": provenance.get("runtime_pin_origin_review_deployment_policy_succession_checkpoint_signature_verified") is True,
            "deployment_policy_succession_checkpoint_current_head_matched": provenance.get("runtime_pin_origin_review_deployment_policy_succession_checkpoint_current_head_matched") is True,
            "deployment_policy_succession_head_pin_sha256": provenance.get("runtime_pin_origin_review_deployment_policy_succession_head_pin_sha256"),
            "deployment_policy_succession_head_pin_read_only_mount_verified": provenance.get("runtime_pin_origin_review_deployment_policy_succession_head_pin_read_only_mount_verified") is True,
            "deployment_policy_succession_checkpoint_origin_independently_authenticated": False,
            "deployment_policy_succession_head_pin_origin_independently_authenticated": False,
            "trust_root_origin_independently_verified": False,
            "rollback_protection_independently_verified": provenance.get("runtime_pin_origin_review_deployment_rollback_protection_independently_verified") is True,
            "held_out_execution_authorized": False, "production_authorization": False}
    except Exception:
        # Keep internal filesystem/schema details out of the operator-facing response.
        return {**unavailable_status(), "status": "invalid_estimate"}
