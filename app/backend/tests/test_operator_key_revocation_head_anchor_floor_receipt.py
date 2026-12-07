import hashlib, json
from datetime import datetime, timedelta, timezone
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from scripts.operator_key_revocation_head_anchor_floor_receipt import create_receipt, sign_receipt, verify_receipt
from scripts.publish_trial_readiness_trust_manifest import validate_and_canonicalize

def test_signed_floor_receipt_binds_checkpoint_and_keeps_external_claim_false(tmp_path):
    now=datetime(2026,12,6,tzinfo=timezone.utc); key=Ed25519PrivateKey.generate()
    kid=hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    service="Synthetic Monotonic Service"
    manifest={"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":"synthetic-floor-policy","issued_at":"2026-01-01T00:00:00Z","expires_at":"2098-01-01T00:00:00Z","keys":[{"key_id":kid,"owner":service,"allowed_artifacts":["operator_key_revocation_head_anchor_floor_receipt"],"valid_from":"2020-01-01T00:00:00Z","valid_until":"2098-01-01T00:00:00Z","revoked":False}]}
    trust=tmp_path/"trust.json"; trust.write_bytes(validate_and_canonicalize(json.dumps(manifest).encode())); trust_sha=hashlib.sha256(trust.read_bytes()).hexdigest()
    private=tmp_path/"private.pem"; private.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    public=tmp_path/"public.pem"; public.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    checkpoint={"schema":"aetherstack.operator-key-revocation-head-anchor-checkpoint/1","checkpoint_sequence":4,"checkpoint_sha256":"a"*64,"journal_sha256":"b"*64,"signer_key_id":"c"*64}
    receipt=create_receipt(checkpoint,floor_sequence=1,service_id=service,trust_manifest_sha256=trust_sha,now=now)
    receipt_path=tmp_path/"floor.json"; receipt_path.write_text(json.dumps(receipt)); signature_path=tmp_path/"floor-signature.json"; signature_path.write_text(json.dumps(sign_receipt(receipt_path,private)))
    result=verify_receipt(receipt_path,signature_path,public,trust,trust_sha,checkpoint,now=now)
    assert result["matches_checkpoint"] is True
    assert result["external_monotonic_behavior_independently_verified"] is False
    with pytest.raises(ValueError,match="expired_or_invalid_window"):
        verify_receipt(receipt_path,signature_path,public,trust,trust_sha,checkpoint,now=now+timedelta(seconds=901))
    with pytest.raises(ValueError,match="does_not_match_checkpoint"):
        verify_receipt(receipt_path,signature_path,public,trust,trust_sha,{**checkpoint,"checkpoint_sequence":3},now=now)
    same_key_checkpoint={**checkpoint,"signer_key_id":kid}
    same_key_receipt=create_receipt(same_key_checkpoint,floor_sequence=1,service_id=service,trust_manifest_sha256=trust_sha,now=now)
    same_key_path=tmp_path/"same-key-floor.json"; same_key_path.write_text(json.dumps(same_key_receipt)); same_key_sig=tmp_path/"same-key-floor-signature.json"; same_key_sig.write_text(json.dumps(sign_receipt(same_key_path,private)))
    with pytest.raises(ValueError,match="signer_separation"):
        verify_receipt(same_key_path,same_key_sig,public,trust,trust_sha,same_key_checkpoint,now=now)
    next_checkpoint={**checkpoint,"checkpoint_sequence":5,"checkpoint_sha256":"e"*64,"journal_sha256":"d"*64}
    next_receipt=create_receipt(next_checkpoint,floor_sequence=2,service_id=service,trust_manifest_sha256=trust_sha,previous=receipt,now=now)
    next_path=tmp_path/"floor-2.json"; next_path.write_text(json.dumps(next_receipt)); next_sig=tmp_path/"floor-2-signature.json"; next_sig.write_text(json.dumps(sign_receipt(next_path,private)))
    assert verify_receipt(next_path,next_sig,public,trust,trust_sha,next_checkpoint,previous=receipt,previous_signature_path=signature_path,now=now)["floor_sequence"]==2
    with pytest.raises(ValueError,match="predecessor_invalid"):
        create_receipt({**checkpoint,"checkpoint_sequence":4},floor_sequence=2,service_id=service,trust_manifest_sha256=trust_sha,previous=receipt,now=now)
