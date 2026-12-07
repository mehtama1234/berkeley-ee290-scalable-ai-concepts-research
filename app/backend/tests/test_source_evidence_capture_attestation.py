import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.source_evidence_capture_attestation import create_attestation, sign_attestation, verify_attestation
from scripts.source_evidence_contract import build_receipt


def _fixture(tmp_path, *, now=None):
    now = now or datetime.now(timezone.utc)
    content = b"captured public source evidence"
    metadata = {"evidence_id": "capture-test", "source_reference": "https://example.test/evidence/1",
        "source_class": "public", "retrieved_at": now.isoformat().replace("+00:00", "Z"),
        "retrieved_by": "capture-operator@example.test", "retrieval_method": "authenticated_adapter",
        "inspection_scope": "complete_source_read",
        "data_rights": {"status": "pending", "authorized_uses": [], "basis_reference": None,
            "decision_owner": None, "decided_at": None, "authority_sha256": None}}
    receipt = build_receipt(metadata=metadata, content=content, now=now)
    receipt_path = tmp_path / "source-receipt.json"; receipt_path.write_text(json.dumps(receipt))
    content_path = tmp_path / "source.bin"; content_path.write_bytes(content)
    key = Ed25519PrivateKey.generate()
    private_path = tmp_path / "private.pem"; private_path.write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    public_path = tmp_path / "public.pem"; public_path.write_bytes(key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))
    key_id = hashlib.sha256(key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    issued = (now - timedelta(minutes=1)).isoformat().replace("+00:00", "Z")
    expires = (now + timedelta(hours=1)).isoformat().replace("+00:00", "Z")
    trust = {"schema": "aetherstack.trial-readiness-trust-manifest/1", "manifest_id": "capture-policy",
        "issued_at": issued, "expires_at": expires,
        "keys": [{"key_id": key_id, "owner": metadata["retrieved_by"],
            "allowed_artifacts": ["source_evidence_capture_attestation"], "valid_from": issued,
            "valid_until": expires, "revoked": False}]}
    trust_path = tmp_path / "trust.json"; trust_path.write_text(json.dumps(trust))
    trust_sha = hashlib.sha256(trust_path.read_bytes()).hexdigest()
    attestation = create_attestation(source_receipt=receipt, attestation_id="capture-001",
        retrieved_by=metadata["retrieved_by"], capture_system_id="synthetic-capture-adapter",
        signer_trust_manifest_sha256=trust_sha, now=now)
    attestation_path = tmp_path / "attestation.json"; attestation_path.write_text(json.dumps(attestation))
    signature_path = tmp_path / "signature.json"; signature_path.write_text(json.dumps(
        sign_attestation(attestation_path=attestation_path, private_key_path=private_path)))
    return locals()


def test_signed_capture_attestation_binds_exact_receipt_and_bytes(tmp_path):
    f = _fixture(tmp_path)
    result = verify_attestation(attestation_path=f["attestation_path"], signature_path=f["signature_path"],
        public_key_path=f["public_path"], trust_manifest_path=f["trust_path"],
        trust_manifest_sha256=f["trust_sha"], source_receipt_path=f["receipt_path"], content_path=f["content_path"])
    assert result["status"] == "verified_signed_source_capture_claim"
    assert result["capture_signer_policy_verified"] is True
    assert result["source_authenticity_independently_verified"] is False
    assert result["production_access_granted"] is False
    f["content_path"].write_bytes(b"different bytes")
    with pytest.raises(ValueError, match="source_binding_mismatch"):
        verify_attestation(attestation_path=f["attestation_path"], signature_path=f["signature_path"],
            public_key_path=f["public_path"], trust_manifest_path=f["trust_path"],
            trust_manifest_sha256=f["trust_sha"], source_receipt_path=f["receipt_path"], content_path=f["content_path"])


def test_capture_attestation_requires_receipt_retriever_and_pinned_policy(tmp_path):
    f = _fixture(tmp_path)
    with pytest.raises(ValueError, match="retriever_mismatch"):
        create_attestation(source_receipt=f["receipt"], attestation_id="wrong", retrieved_by="another-operator",
            capture_system_id="capture-adapter", signer_trust_manifest_sha256=f["trust_sha"])
    with pytest.raises(ValueError, match="policy_pin_mismatch"):
        verify_attestation(attestation_path=f["attestation_path"], signature_path=f["signature_path"],
            public_key_path=f["public_path"], trust_manifest_path=f["trust_path"],
            trust_manifest_sha256="f"*64, source_receipt_path=f["receipt_path"], content_path=f["content_path"])
