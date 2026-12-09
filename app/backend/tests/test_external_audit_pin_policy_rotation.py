import hashlib
from datetime import datetime, timedelta, timezone
import json

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.external_audit_pin_policy_rotation import (
    BINDINGS, create_authorization, sign_authorization, verify_authorization)


def test_policy_rotation_authorization_signature_scope_and_expiry(tmp_path):
    now = datetime.now(timezone.utc)
    key = Ed25519PrivateKey.generate()
    private_path = tmp_path / "old-reviewer-private.pem"
    private_path.write_bytes(key.private_bytes(serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public_path = tmp_path / "old-reviewer-public.pem"
    public_path.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo))
    key_id = hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,
        serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    issued = now - timedelta(minutes=1)
    trust = {"schema": "aetherstack.trial-readiness-trust-manifest/1",
        "manifest_id": "synthetic-rotation-policy",
        "issued_at": issued.isoformat().replace("+00:00", "Z"),
        "expires_at": (now + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
        "keys": [{"key_id": key_id, "owner": "old reviewer",
            "allowed_artifacts": ["external_audit_pin_policy_rotation"],
            "valid_from": issued.isoformat().replace("+00:00", "Z"),
            "valid_until": (now + timedelta(hours=1)).isoformat().replace("+00:00", "Z"),
            "revoked": False}]}
    trust_path = tmp_path / "old-policy.json"
    trust_path.write_text(json.dumps(trust), encoding="utf-8")
    trust_pin = hashlib.sha256(trust_path.read_bytes()).hexdigest()
    bindings = {name: str(index) * 64 for index, name in enumerate(BINDINGS, 1)}
    authorization = create_authorization(authorization_id="rotation-1", authorizer_id="old reviewer",
        bindings=bindings, review_sequence=2, valid_for_seconds=600, now=now)
    authorization_path = tmp_path / "rotation.json"
    authorization_path.write_text(json.dumps(authorization), encoding="utf-8")
    signature_path = tmp_path / "rotation-signature.json"
    signature_path.write_text(json.dumps(sign_authorization(authorization_path=authorization_path,
        private_key_path=private_path)), encoding="utf-8")
    kwargs = dict(authorization_path=authorization_path, signature_path=signature_path,
        public_key_path=public_path, trust_manifest_path=trust_path,
        trust_manifest_sha256=trust_pin, expected_bindings=bindings,
        expected_sequence=2, expected_authorizer_id="old reviewer", now=now)
    report = verify_authorization(**kwargs)
    assert report["signature_verified"] is True
    assert report["authorization_changed"] is False
    assert report["production_access_granted"] is False

    wrong_scope = {**bindings, "next_policy_sha256": "f" * 64}
    with pytest.raises(ValueError, match="external_audit_pin_policy_rotation_scope_mismatch"):
        verify_authorization(**{**kwargs, "expected_bindings": wrong_scope})
    with pytest.raises(ValueError, match="external_audit_pin_policy_rotation_window_invalid"):
        verify_authorization(**{**kwargs, "now": now + timedelta(seconds=601)})
