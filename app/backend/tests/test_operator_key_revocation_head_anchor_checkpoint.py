import hashlib, json
import pytest
from datetime import datetime, timezone
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from scripts.operator_key_revocation_head_anchor_registry import append_head
from scripts.operator_key_revocation_head_anchor_checkpoint import create_checkpoint, sign_checkpoint, verify_checkpoint
from scripts.publish_trial_readiness_trust_manifest import validate_and_canonicalize

def _key_id(key):
    return hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()

def test_signed_checkpoint_binds_journal_and_requires_successor(tmp_path):
    now=datetime(2026,12,6,tzinfo=timezone.utc); journal=tmp_path/"anchors.jsonl"
    head={"valid_receipt":True,"succession_verified":True,"authorization_changed":False,"production_access_granted":False,
          "receipt_sha256":"1"*64,"registry_sha256":"2"*64,"registry_sequence":1,"attestor_id":"witness","attestor_key_id":"3"*64,"previous_head_receipt_sha256":None}
    append_head(journal,head,now=now)
    key=Ed25519PrivateKey.generate(); kid=_key_id(key); owner="Checkpoint Operator"
    policy={"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":"revocation-head-checkpoint-test","issued_at":"2026-01-01T00:00:00Z","expires_at":"2098-01-01T00:00:00Z","keys":[{"key_id":kid,"owner":owner,"allowed_artifacts":["operator_key_revocation_head_anchor_checkpoint"],"valid_from":"2020-01-01T00:00:00Z","valid_until":"2098-01-01T00:00:00Z","revoked":False}]}
    trust=tmp_path/"trust.json"; trust.write_bytes(validate_and_canonicalize(json.dumps(policy).encode())); trust_sha=hashlib.sha256(trust.read_bytes()).hexdigest()
    private=tmp_path/"private.pem"; private.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    public=tmp_path/"public.pem"; public.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    cp=create_checkpoint(journal,owner_id=owner,trust_manifest_sha256=trust_sha,now=now)
    with pytest.raises(ValueError,match="validity_out_of_range"):
        create_checkpoint(journal,owner_id=owner,trust_manifest_sha256=trust_sha,valid_for_seconds=7*86400+1,now=now)
    receipt=tmp_path/"checkpoint.json"; receipt.write_text(json.dumps(cp)); sig=tmp_path/"signature.json"; sig.write_text(json.dumps(sign_checkpoint(receipt,private)))
    result=verify_checkpoint(receipt,sig,public,trust,trust_sha,journal,now=now)
    assert result["journal_matches"] is True and result["rollback_protection_independently_verified"] is False
    second={**head,"receipt_sha256":"4"*64,"registry_sha256":"5"*64,"registry_sequence":2,"previous_head_receipt_sha256":head["receipt_sha256"]}
    append_head(journal,second,now=now)
    cp2=create_checkpoint(journal,owner_id=owner,trust_manifest_sha256=trust_sha,previous=cp,now=now)
    receipt2=tmp_path/"checkpoint-2.json"; receipt2.write_text(json.dumps(cp2)); sig2=tmp_path/"signature-2.json"; sig2.write_text(json.dumps(sign_checkpoint(receipt2,private)))
    with pytest.raises(ValueError,match="successor_required"):
        verify_checkpoint(receipt2,sig2,public,trust,trust_sha,journal,now=now)
    with pytest.raises(ValueError,match="successor_required"):
        verify_checkpoint(receipt2,sig2,public,trust,trust_sha,journal,previous=cp,now=now)
    assert verify_checkpoint(receipt2,sig2,public,trust,trust_sha,journal,previous=cp,previous_signature_path=sig,now=now)["checkpoint_sequence"]==2
    bad_previous_signature=tmp_path/"bad-previous-signature.json"; bad_previous_signature.write_text("{}")
    with pytest.raises(Exception):
        verify_checkpoint(receipt2,sig2,public,trust,trust_sha,journal,previous=cp,previous_signature_path=bad_previous_signature,now=now)
    journal.write_text(journal.read_text().replace('"registry_sequence":1','"registry_sequence":2'))
    try:
        verify_checkpoint(receipt,sig,public,trust,trust_sha,journal,now=now)
    except ValueError as exc:
        assert "anchor" in str(exc) or "journal" in str(exc)
    else:
        raise AssertionError("mutated journal was accepted")
