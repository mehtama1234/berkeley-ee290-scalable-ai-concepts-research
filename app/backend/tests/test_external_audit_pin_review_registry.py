import json

import pytest

from scripts.decision_review_approval_registry import canonical_digest
from scripts.external_audit_pin_review_registry import append_verified_review, reconcile_registry


def _verification(sequence, digest, prior, review_id, *, action="accept", key="a" * 64, policy="b" * 64):
    return {
        "status": "verified_reviewer_receipt", "reviewer_receipt_verified": True,
        "pin_origin_independently_verified": False,
        "review_action": action, "review_sequence": sequence,
        "supersedes_review_sha256": prior, "review_sha256": digest,
        "review_id": review_id, "reviewer_id": f"reviewer-{sequence}",
        "reviewer_key_id": key, "trust_manifest_sha256": policy,
        "inventory_sha256": "c" * 64, "inspection_manifest_sha256": "f" * 64,
        "reviewed_pin_count": 4,
        "reviewed_pins": {"checkpoint_public_key": "1" * 64,
            "provider_public_key": "2" * 64, "attestor_public_key": "3" * 64,
            "custody_trust_manifest": "4" * 64},
    }


def test_review_registry_tracks_supersession_rotation_and_revoke(tmp_path):
    path = tmp_path / "pin-review-registry.jsonl"
    first = append_verified_review(path, _verification(1, "1" * 64, None, "review-1"))
    rotated = _verification(2, "2" * 64, "1" * 64, "review-2", key="d" * 64, policy="e" * 64)
    with pytest.raises(ValueError, match="external_audit_pin_policy_rotation_authorization_required"):
        append_verified_review(path, rotated)
    rotated["policy_rotation_authorization"] = {
        "status": "verified_policy_rotation_authorization",
        "previous_policy_sha256": "b" * 64, "next_policy_sha256": "e" * 64,
        "previous_reviewer_key_id": "a" * 64, "next_reviewer_key_id": "d" * 64,
        "previous_review_sha256": "1" * 64, "next_review_sha256": "2" * 64,
        "inventory_sha256": "c" * 64, "inspection_manifest_sha256": "f" * 64,
        "review_sequence": 2, "issued_at": "2025-01-01T00:00:00Z",
        "expires_at": "2999-01-01T00:00:00Z", "authorization_sha256": "9" * 64,
        "signature_verified": True, "authorizer_key_id": "a" * 64,
        "authorizer_id": "reviewer-1",
    }
    rotated["policy_rotation_bundle_sha256"] = "8" * 64
    rotated["policy_rotation_bundle_reference"] = "synthetic://rotation-bundle/2"
    second = append_verified_review(path, rotated)
    third = append_verified_review(path, _verification(3, "3" * 64, "2" * 64, "review-3", action="revoke",
        key="d" * 64, policy="e" * 64))

    report = reconcile_registry(path)
    assert report["review_count"] == 3
    assert report["head_review_sha256"] == third["review_sha256"]
    assert report["head_review_action"] == "revoke"
    assert report["head_reviewer_key_id"] == "d" * 64
    assert report["reviewer_key_rotation_count"] == 1
    assert report["reviewer_policy_rotation_count"] == 1
    assert report["hash_chain_verified"] is True
    assert report["production_access_granted"] is False

    with pytest.raises(ValueError, match="external_audit_pin_review_must_supersede_registry_head"):
        append_verified_review(path, _verification(4, "4" * 64, first["review_sha256"], "forked"))

    raw = path.read_text(encoding="utf-8").splitlines()
    record = json.loads(raw[1])
    record["trust_manifest_sha256"] = "f" * 64
    raw[1] = json.dumps(record, sort_keys=True, separators=(",", ":"))
    path.write_text("\n".join(raw) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="external_audit_pin_review_registry_chain_invalid"):
        reconcile_registry(path)
