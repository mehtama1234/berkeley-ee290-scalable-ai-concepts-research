import base64
import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.decision_review_registry_checkpoint import canonical_digest
from scripts.index_external_governance_receipt import append_governance_receipt
from scripts.publish_trial_readiness_trust_manifest import validate_and_canonicalize
from scripts.verify_external_governance_receipt import verify_receipt


def _public_pem(key):
    return key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


def _key_id(key):
    der=key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return hashlib.sha256(der).hexdigest()


def _fixture(tmp_path, *, stale_revocation=False, wrong_key=False, revoked=False):
    tmp_path.mkdir(parents=True,exist_ok=True)
    authority=Ed25519PrivateKey.generate()
    authority_public=tmp_path/"identity-authority.pub"
    authority_public.write_bytes(_public_pem(authority))
    subject=Ed25519PrivateKey.generate()
    subject_bytes=_public_pem(subject)
    subject_public=tmp_path/"subject.pub"
    subject_public.write_bytes(b"different bytes" if wrong_key else subject_bytes)
    now=datetime.now(timezone.utc).replace(microsecond=0)
    issued=now-timedelta(minutes=1)
    checked=now-timedelta(hours=25 if stale_revocation else 1)
    policy={"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":"identity-source-test",
        "issued_at":"2026-01-01T00:00:00Z","expires_at":"2098-01-01T00:00:00Z",
        "keys":[{"key_id":_key_id(authority),"owner":"Directory Authority",
        "allowed_artifacts":["operator_key_identity_binding","operator_key_revocation_registry"],"valid_from":"2020-01-01T00:00:00Z",
        "valid_until":"2099-01-01T00:00:00Z","revoked":False}]}
    trust=tmp_path/"identity-authority-trust.json"
    trust.write_bytes(validate_and_canonicalize(json.dumps(policy).encode()))
    trust_pin=hashlib.sha256(trust.read_bytes()).hexdigest()
    registry={"schema":"aetherstack.operator-key-revocation-registry/1","receipt_id":"revocations-001",
        "identity_authority_id":"Directory Authority","identity_source_issuer":"https://id.example.test",
        "identity_source_audience":"aetherstack-operator-governance","identity_source_policy_sha256":"a"*64,
        "registry_sequence":1,"previous_registry_sha256":None,"generated_at":now.isoformat().replace("+00:00","Z"),
        "valid_until":(now+timedelta(hours=12)).isoformat().replace("+00:00","Z"),
        "entries":[{"subject_id":"operator:example-17","tenant_namespace":"team-example",
            "role":"rights_pin_checkpoint_pointer_witness","key_id":_key_id(subject),
            "status":"revoked" if revoked else "active"}],"trust_manifest_sha256":trust_pin}
    registry["receipt_sha256"]=canonical_digest(registry)
    registry_message=f"aetherstack-external-governance-receipt-v1\0operator_key_revocation_registry\0{registry['receipt_sha256']}".encode()
    registry_path=tmp_path/"revocation-registry.json"; registry_path.write_text(json.dumps(registry))
    registry_signature_path=tmp_path/"revocation-registry.signature.json"
    registry_signature_path.write_text(json.dumps({"schema":"aetherstack.external-governance-receipt-signature/1",
        "algorithm":"Ed25519","artifact_kind":"operator_key_revocation_registry",
        "artifact_sha256":registry["receipt_sha256"],"key_id":_key_id(authority),
        "signature_base64":base64.b64encode(authority.sign(registry_message)).decode()}))
    body={"schema":"aetherstack.operator-key-identity-binding/1","receipt_id":"binding-001",
        "identity_authority_id":"Directory Authority","identity_source_issuer":"https://id.example.test",
        "identity_source_audience":"aetherstack-operator-governance","identity_source_policy_sha256":"a"*64,
        "subject_id":"operator:example-17","tenant_namespace":"team-example",
        "role":"rights_pin_checkpoint_pointer_witness","key_id":_key_id(subject),"key_algorithm":"Ed25519",
        "public_key_sha256":hashlib.sha256(subject_bytes).hexdigest(),"revocation_registry_sha256":registry["receipt_sha256"],
        "revocation_checked_at":checked.isoformat().replace("+00:00","Z"),"revocation_status":"active",
        "issued_at":issued.isoformat().replace("+00:00","Z"),"valid_until":(now+timedelta(days=30)).isoformat().replace("+00:00","Z"),
        "trust_manifest_sha256":trust_pin}
    body["receipt_sha256"]=canonical_digest(body)
    message=f"aetherstack-external-governance-receipt-v1\0operator_key_identity_binding\0{body['receipt_sha256']}".encode()
    signature={"schema":"aetherstack.external-governance-receipt-signature/1","algorithm":"Ed25519",
        "artifact_kind":"operator_key_identity_binding","artifact_sha256":body["receipt_sha256"],
        "key_id":_key_id(authority),"signature_base64":base64.b64encode(authority.sign(message)).decode()}
    receipt_path=tmp_path/"identity-binding.json"; receipt_path.write_text(json.dumps(body))
    signature_path=tmp_path/"identity-binding-signature.json"; signature_path.write_text(json.dumps(signature))
    return receipt_path,signature_path,authority_public,trust,trust_pin,subject_public,registry_path,registry_signature_path


def _verify(fixture):
    receipt,signature,signer,trust,pin,subject,registry,registry_signature=fixture
    return verify_receipt(receipt,signature,signer,trust,pin,subject_public_key_path=subject,
        revocation_registry_receipt_path=registry,revocation_registry_signature_path=registry_signature)


def test_identity_binding_authenticates_key_and_role_claim_without_asserting_identity_proof(tmp_path):
    fixture=_fixture(tmp_path)
    report=_verify(fixture)
    assert report["identity_binding_claim_authenticated"] is True
    assert report["subject_id"]=="operator:example-17"
    assert report["role"]=="rights_pin_checkpoint_pointer_witness"
    assert report["revocation_status_claim"]=="active"
    assert report["revocation_entry_verified"] is True
    assert report["revocation_registry_fresh_signed_claim"] is True
    assert report["revocation_registry_current_head_independently_verified"] is False
    assert report["identity_source_independently_verified"] is False
    assert report["revocation_registry_current_head_independently_verified"] is False
    assert report["production_access_granted"] is False
    assert append_governance_receipt(tmp_path/"identity-bindings.jsonl",report)["event"]=="operator_key_identity_binding_imported"


def test_identity_binding_rejects_changed_key_bytes_and_stale_revocation_claim(tmp_path):
    with pytest.raises(ValueError,match="identity_binding_public_key_bytes_mismatch"):
        _verify(_fixture(tmp_path/"changed",wrong_key=True))
    with pytest.raises(ValueError,match="identity_binding_revocation_check_stale"):
        _verify(_fixture(tmp_path/"stale",stale_revocation=True))
    with pytest.raises(ValueError,match="identity_binding_revoked"):
        _verify(_fixture(tmp_path/"revoked",revoked=True))
