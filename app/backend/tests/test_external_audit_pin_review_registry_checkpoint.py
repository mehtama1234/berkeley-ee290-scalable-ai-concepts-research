import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.external_audit_pin_review_registry import append_verified_review
from scripts.external_audit_pin_review_registry_checkpoint import (
    create_checkpoint, sign_checkpoint, verify_checkpoint)


def _review(sequence, review_digest, prior):
    return {"status": "verified_reviewer_receipt", "reviewer_receipt_verified": True,
        "pin_origin_independently_verified": False, "review_action": "accept",
        "review_sequence": sequence, "supersedes_review_sha256": prior,
        "review_sha256": review_digest, "review_id": f"review-{sequence}",
        "reviewer_id": "reviewer", "reviewer_key_id": "a" * 64,
        "trust_manifest_sha256": "b" * 64, "inventory_sha256": "c" * 64,
        "inspection_manifest_sha256": "d" * 64, "reviewed_pin_count": 4,
        "reviewed_pins": {"checkpoint_public_key": "1" * 64,
            "provider_public_key": "2" * 64, "attestor_public_key": "3" * 64,
            "custody_trust_manifest": "4" * 64}}


def test_signed_registry_head_checkpoint_binds_exact_registry(tmp_path):
    registry = tmp_path / "registry.jsonl"
    append_verified_review(registry, _review(1, "5" * 64, None))
    key = Ed25519PrivateKey.generate()
    private_path = tmp_path / "checkpoint-private.pem"
    private_path.write_bytes(key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public_path = tmp_path / "checkpoint-public.pem"
    public_path.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo))
    key_id = hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    now = datetime.now(timezone.utc)
    issued = now - timedelta(minutes=1)
    trust = {"schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-registry-checkpoint-policy",
        "issued_at": issued.isoformat().replace("+00:00", "Z"),
        "expires_at": (now + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
        "keys": [{"key_id": key_id, "owner": "external custodian",
            "allowed_artifacts": ["external_audit_pin_review_registry_checkpoint"],
            "valid_from": issued.isoformat().replace("+00:00", "Z"),
            "valid_until": (now + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            "revoked": False}]}
    trust_path = tmp_path / "checkpoint-policy.json"
    trust_path.write_text(json.dumps(trust), encoding="utf-8")
    trust_pin = hashlib.sha256(trust_path.read_bytes()).hexdigest()
    checkpoint = create_checkpoint(registry_path=registry, owner_id="external custodian",
        trust_manifest_path=trust_path, trust_manifest_sha256=trust_pin)
    checkpoint_path = tmp_path / "checkpoint.json"
    checkpoint_path.write_text(json.dumps(checkpoint), encoding="utf-8")
    signature = sign_checkpoint(checkpoint_path=checkpoint_path, private_key_path=private_path)
    signature_path = tmp_path / "checkpoint-signature.json"
    signature_path.write_text(json.dumps(signature), encoding="utf-8")
    verify_args = dict(checkpoint_path=checkpoint_path, signature_path=signature_path,
        public_key_path=public_path, trust_manifest_path=trust_path,
        trust_manifest_sha256=trust_pin, registry_path=registry,
        expected_checkpoint_sha256=checkpoint["checkpoint_sha256"])
    report = verify_checkpoint(**verify_args)
    assert report["valid_checkpoint"] is True
    assert report["production_access_granted"] is False
    append_verified_review(registry, _review(2, "6" * 64, "5" * 64))
    with pytest.raises(ValueError, match="external_audit_pin_review_registry_checkpoint_head_mismatch"):
        verify_checkpoint(**verify_args)
