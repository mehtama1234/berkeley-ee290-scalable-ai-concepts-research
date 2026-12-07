import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.external_audit_pin_origin_review import create_review, sign_review, verify_review


def _json(path, value):
    path.write_text(json.dumps(value, sort_keys=True), encoding="utf-8")
    return path


def test_independent_pin_origin_review_binds_inventory_pins_and_reviewer(tmp_path):
    now = datetime.now(timezone.utc)
    pins = {
        "checkpoint_public_key": "1" * 64,
        "provider_public_key": "2" * 64,
        "attestor_public_key": "3" * 64,
        "custody_trust_manifest": "4" * 64,
    }
    sources = [{
        "pin_name": name, "source_reference": f"audit-system://ticket/{name}",
        "source_owner": f"Owner of {name}", "reviewed_at": now.isoformat().replace("+00:00", "Z"),
    } for name in pins]
    inventory = "a" * 64
    inspection_manifest = "e" * 64
    receipt = create_review(review_id="pin-review-1", reviewer_id="Independent Reviewer",
        inventory_sha256=inventory, inspection_manifest_sha256=inspection_manifest,
        pins=pins, sources=sources, valid_for_seconds=3600, now=now)
    receipt_path = _json(tmp_path / "review.json", receipt)

    private = Ed25519PrivateKey.generate()
    private_path = tmp_path / "reviewer-private.pem"
    private_path.write_bytes(private.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public_path = tmp_path / "reviewer-public.pem"
    public_path.write_bytes(private.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo))
    signature_path = _json(tmp_path / "review-signature.json", sign_review(
        review_path=receipt_path, private_key_path=private_path))
    key_id = hashlib.sha256(private.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    instant = now.replace(microsecond=0)
    trust = {
        "schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "external-audit-reviewer-policy",
        "issued_at": (instant - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
        "expires_at": (instant + timedelta(days=1)).isoformat().replace("+00:00", "Z"),
        "keys": [{
            "key_id": key_id, "owner": "Independent Reviewer",
            "allowed_artifacts": ["external_audit_pin_origin_review"],
            "valid_from": (instant - timedelta(minutes=1)).isoformat().replace("+00:00", "Z"),
            "valid_until": (instant + timedelta(days=1)).isoformat().replace("+00:00", "Z"),
            "revoked": False,
        }],
    }
    trust_path = _json(tmp_path / "reviewer-trust.json", trust)
    trust_pin = hashlib.sha256(trust_path.read_bytes()).hexdigest()
    inputs = dict(review_path=receipt_path, signature_path=signature_path,
        public_key_path=public_path, trust_manifest_path=trust_path,
        trust_manifest_sha256=trust_pin, expected_inventory_sha256=inventory,
        expected_inspection_manifest_sha256=inspection_manifest, expected_pins=pins, now=now)

    report = verify_review(**inputs)
    assert report["status"] == "verified_reviewer_receipt"
    assert report["reviewed_pin_count"] == 4
    assert report["pin_origin_independently_verified"] is False
    assert report["provider_identity_independently_verified"] is False
    assert report["external_retention_verified"] is False

    with pytest.raises(ValueError, match="external_audit_pin_review_inventory_mismatch"):
        verify_review(**{**inputs, "expected_inventory_sha256": "b" * 64})
    with pytest.raises(ValueError, match="external_audit_pin_review_inspection_mismatch"):
        verify_review(**{**inputs, "expected_inspection_manifest_sha256": "d" * 64})
    with pytest.raises(ValueError, match="external_audit_pin_review_pin_set_mismatch"):
        verify_review(**{**inputs, "expected_pins": {**pins, "provider_public_key": "f" * 64}})

    mutated = dict(receipt)
    mutated["pin_sources"] = [dict(item) for item in receipt["pin_sources"]]
    mutated["pin_sources"][0]["source_reference"] = "audit-system://substituted"
    _json(receipt_path, mutated)
    with pytest.raises(ValueError, match="external_audit_pin_review_digest_mismatch"):
        verify_review(**inputs)


def test_pin_origin_review_rejects_reviewer_who_owns_pin_source(tmp_path):
    now = datetime.now(timezone.utc)
    pins = {name: f"{index:x}" * 64 for index, name in enumerate((
        "checkpoint_public_key", "provider_public_key", "attestor_public_key", "custody_trust_manifest"), start=1)}
    sources = [{"pin_name": name, "source_reference": "controlled-registry://record/1",
        "source_owner": "Reviewer", "reviewed_at": now.isoformat().replace("+00:00", "Z")} for name in pins]
    with pytest.raises(ValueError, match="external_audit_pin_review_reviewer_must_be_independent_of_source_owner"):
        create_review(review_id="r1", reviewer_id="Reviewer", inventory_sha256="a" * 64,
            inspection_manifest_sha256="e" * 64,
            pins=pins, sources=sources, valid_for_seconds=60, now=now)
