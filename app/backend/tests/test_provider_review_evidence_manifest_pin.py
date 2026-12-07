import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.provider_review_evidence_manifest_pin import create_pin, sign_pin, verify_pin


def test_signed_manifest_pin_binds_review_manifest_and_tenant(tmp_path):
    now = datetime.now(timezone.utc)
    start = (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
    end = (now + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    private = Ed25519PrivateKey.generate()
    private_path = tmp_path / "pin-key.pem"
    private_path.write_bytes(private.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public_path = tmp_path / "pin-public.pem"
    public_path.write_bytes(private.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    key_id = hashlib.sha256(private.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    trust = {"schema": "aetherstack.trial-readiness-trust-manifest/1", "manifest_id": "pin-policy",
        "issued_at": start, "expires_at": end, "keys": [{"key_id": key_id, "owner": "fixture pin approver",
            "allowed_artifacts": ["provider_review_evidence_manifest_pin"],
            "valid_from": start, "valid_until": end, "revoked": False}]}
    trust_path = tmp_path / "trust.json"
    trust_path.write_text(json.dumps(trust), encoding="utf-8")
    trust_sha = hashlib.sha256(trust_path.read_bytes()).hexdigest()
    pin = create_pin(review_receipt_sha256="a" * 64, evidence_manifest_sha256="b" * 64,
        tenant_id="tenant-fixture", pinned_by="fixture pin approver", trust_manifest_sha256=trust_sha,
        pin_id="fixture-pin", now=now)
    pin_path = tmp_path / "pin.json"
    pin_path.write_text(json.dumps(pin), encoding="utf-8")
    signature_path = tmp_path / "signature.json"
    signature_path.write_text(json.dumps(sign_pin(pin_path=pin_path, private_key_path=private_path)), encoding="utf-8")

    result = verify_pin(pin_path=pin_path, signature_path=signature_path, public_key_path=public_path,
        trust_manifest_path=trust_path, trust_manifest_sha256=trust_sha,
        expected_review_receipt_sha256="a" * 64, expected_evidence_manifest_sha256="b" * 64,
        expected_tenant_id="tenant-fixture", now=now)
    assert result["status"] == "verified_signed_provider_review_manifest_pin"
    assert result["pin_signature_verified"] is True
    assert result["production_access_granted"] is False

    with pytest.raises(ValueError, match="binding_mismatch"):
        verify_pin(pin_path=pin_path, signature_path=signature_path, public_key_path=public_path,
            trust_manifest_path=trust_path, trust_manifest_sha256=trust_sha,
            expected_review_receipt_sha256="a" * 64, expected_evidence_manifest_sha256="c" * 64,
            expected_tenant_id="tenant-fixture", now=now)
