import base64
import hashlib
import json
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from scripts.decision_review_registry_checkpoint import canonical_digest
from scripts.operator_key_revocation_registry_head import create_head, sign_head, verify_head
from scripts.publish_trial_readiness_trust_manifest import validate_and_canonicalize


def _public_pem(key):
    return key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


def _key_id(key):
    der=key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    return hashlib.sha256(der).hexdigest()


def _write_head(tmp_path,name,receipt,signer):
    receipt_path=tmp_path/f"{name}.json"; receipt_path.write_text(json.dumps(receipt))
    private_path=tmp_path/f"{name}.private.pem"
    private_path.write_bytes(signer.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    signature=sign_head(receipt_path,private_path)
    signature_path=tmp_path/f"{name}.signature.json"; signature_path.write_text(json.dumps(signature))
    return receipt_path,signature_path


def test_independent_registry_head_binds_sequence_and_contiguous_successor(tmp_path):
    authority=Ed25519PrivateKey.generate(); attestor=Ed25519PrivateKey.generate()
    policy={"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":"head-attestor-policy",
        "issued_at":"2026-01-01T00:00:00Z","expires_at":"2098-01-01T00:00:00Z",
        "keys":[{"key_id":_key_id(attestor),"owner":"Independent Registry Witness",
            "allowed_artifacts":["operator_key_revocation_registry_head"],"valid_from":"2020-01-01T00:00:00Z",
            "valid_until":"2099-01-01T00:00:00Z","revoked":False}]}
    trust=tmp_path/"head-trust.json"; trust.write_bytes(validate_and_canonicalize(json.dumps(policy).encode()))
    trust_pin=hashlib.sha256(trust.read_bytes()).hexdigest(); public=tmp_path/"head-attestor.pub"; public.write_bytes(_public_pem(attestor))
    now=datetime.now(timezone.utc).replace(microsecond=0)
    previous_time=now-timedelta(days=2)
    registry1={"receipt_type":"operator_key_revocation_registry","identity_authority_id":"Directory Authority",
        "receipt_sha256":"1"*64,"registry_sequence":1,"previous_registry_sha256":None,
        "valid_until":(previous_time+timedelta(hours=6)).isoformat().replace("+00:00","Z"),"snapshot_fresh":True}
    head1=create_head(registry1,attestor_id="Independent Registry Witness",trust_manifest_sha256=trust_pin,now=previous_time)
    head1_files=_write_head(tmp_path,"head-1",head1,attestor)
    result1=verify_head(*head1_files,public,trust,trust_pin,registry1,identity_authority_key_id=_key_id(authority),now=previous_time+timedelta(hours=1))
    assert result1["succession_verified"] is True
    assert result1["latest_head_independently_verified"] is False

    registry2={"receipt_type":"operator_key_revocation_registry","identity_authority_id":"Directory Authority",
        "receipt_sha256":"2"*64,"registry_sequence":2,"previous_registry_sha256":registry1["receipt_sha256"],
        "valid_until":(now+timedelta(hours=6)).isoformat().replace("+00:00","Z"),"snapshot_fresh":True}
    head2=create_head(registry2,attestor_id="Independent Registry Witness",trust_manifest_sha256=trust_pin,
        previous_receipt=head1,now=now)
    head2_files=_write_head(tmp_path,"head-2",head2,attestor)
    result2=verify_head(*head2_files,public,trust,trust_pin,registry2,identity_authority_key_id=_key_id(authority),
        previous_receipt_path=head1_files[0],previous_signature_path=head1_files[1],previous_registry_report=registry1,now=now)
    assert result2["registry_sequence"]==2
    assert result2["previous_head_receipt_sha256"]==head1["receipt_sha256"]
    assert result2["rollback_protection_independently_verified"] is False

    broken=dict(head2); broken["previous_head_receipt_sha256"]="f"*64
    broken["receipt_sha256"]=canonical_digest({k:v for k,v in broken.items() if k!="receipt_sha256"})
    broken_files=_write_head(tmp_path,"head-2-broken",broken,attestor)
    with pytest.raises(ValueError,match="revocation_head_successor_chain_mismatch"):
        verify_head(*broken_files,public,trust,trust_pin,registry2,identity_authority_key_id=_key_id(authority),
            previous_receipt_path=head1_files[0],previous_signature_path=head1_files[1],previous_registry_report=registry1,now=now)


def test_registry_head_requires_contiguous_registry_successor(tmp_path):
    registry={"receipt_type":"operator_key_revocation_registry","identity_authority_id":"Directory Authority",
        "receipt_sha256":"3"*64,"registry_sequence":3,"previous_registry_sha256":"2"*64,
        "valid_until":"2098-01-01T00:00:00Z","snapshot_fresh":True}
    with pytest.raises(ValueError,match="revocation_head_initial_registry_sequence_invalid"):
        create_head(registry,attestor_id="Independent Registry Witness",trust_manifest_sha256="a"*64)
