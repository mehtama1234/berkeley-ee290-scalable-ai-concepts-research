import json

import pytest

from scripts.external_audit_pin_rotation_evidence_bundle import (
    ROLES, create_bundle, verify_bundle)


def test_rotation_bundle_is_portable_and_detects_artifact_tampering(tmp_path):
    sources = {}
    for role in ROLES:
        sources[role] = tmp_path / f"{role}.source"
        sources[role].write_text(json.dumps({"role": role}), encoding="utf-8")
    sources["authorization"].write_text(json.dumps({
        "authorization_sha256": "a" * 64,
        "next_review_sha256": "b" * 64,
        "previous_policy_sha256": "1" * 64,
        "next_policy_sha256": "2" * 64,
        "previous_reviewer_key_id": "3" * 64,
        "next_reviewer_key_id": "4" * 64,
    }), encoding="utf-8")
    sources["proposed_review"].write_text(json.dumps({"review_sha256": "b" * 64}), encoding="utf-8")
    bundle_dir = tmp_path / "bundle"
    created = create_bundle(output_dir=bundle_dir,
        previous_registry_sha256="c" * 64, artifacts=sources,
        source_references=["synthetic-source://inventory-owner"])
    verified = verify_bundle(bundle_dir=bundle_dir,
        expected_bundle_sha256=created["bundle_sha256"],
        expected_previous_registry_sha256="c" * 64,
        expected_authorization_sha256="a" * 64, expected_review_sha256="b" * 64)
    assert verified["artifact_count"] == len(ROLES)
    assert verified["production_access_granted"] is False

    target = bundle_dir / "next_policy.artifact"
    target.write_text("changed", encoding="utf-8")
    with pytest.raises(ValueError, match="external_audit_pin_rotation_bundle_artifact_digest_mismatch"):
        verify_bundle(bundle_dir=bundle_dir,
            expected_bundle_sha256=created["bundle_sha256"],
            expected_previous_registry_sha256="c" * 64,
            expected_authorization_sha256="a" * 64, expected_review_sha256="b" * 64)
