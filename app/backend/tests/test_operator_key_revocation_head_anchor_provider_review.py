import hashlib, json
from datetime import datetime, timedelta, timezone
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from scripts.operator_key_revocation_head_anchor_provider_review import create_review, sign_review, verify_review
from scripts.publish_trial_readiness_trust_manifest import validate_and_canonicalize

def _key_id(key):
    return hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()

def test_signed_provider_review_binds_floor_and_reports_claims_without_proving_controls(tmp_path):
    now=datetime(2026,12,6,tzinfo=timezone.utc); floor_key=Ed25519PrivateKey.generate(); reviewer_key=Ed25519PrivateKey.generate()
    floor_report={"status":"verified_signed_monotonic_floor_receipt","matches_checkpoint":True,"receipt_sha256":"a"*64,"service_id":"Synthetic Floor","signer_key_id":_key_id(floor_key)}
    reviewer="Accountable Synthetic Operator"; reviewer_id=_key_id(reviewer_key)
    policy={"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":"provider-review-policy","issued_at":"2026-01-01T00:00:00Z","expires_at":"2098-01-01T00:00:00Z","keys":[{"key_id":reviewer_id,"owner":reviewer,"allowed_artifacts":["operator_key_revocation_head_anchor_provider_review"],"valid_from":"2020-01-01T00:00:00Z","valid_until":"2098-01-01T00:00:00Z","revoked":False}]}
    trust=tmp_path/"trust.json"; trust.write_bytes(validate_and_canonicalize(json.dumps(policy).encode())); trust_sha=hashlib.sha256(trust.read_bytes()).hexdigest()
    private=tmp_path/"reviewer.pem"; private.write_bytes(reviewer_key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    public=tmp_path/"reviewer.pub"; public.write_bytes(reviewer_key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    review=create_review(floor_report,review_id="review-1",reviewer_id=reviewer,reviewer_role="security_operator",provider_identity_reference="evidence://provider-identity",provider_identity_evidence_sha256="1"*64,provider_identity_source_receipt_sha256="a"*64,persistence_evidence_reference="evidence://durable-state",persistence_evidence_sha256="2"*64,persistence_source_receipt_sha256="b"*64,anti_rollback_evidence_reference="evidence://anti-rollback",anti_rollback_evidence_sha256="3"*64,anti_rollback_source_receipt_sha256="c"*64,recovery_drill_reference="evidence://restore-drill",recovery_drill_evidence_sha256="4"*64,recovery_drill_source_receipt_sha256="d"*64,trust_manifest_sha256=trust_sha,now=now)
    receipt=tmp_path/"review.json"; receipt.write_text(json.dumps(review)); signature=tmp_path/"signature.json"; signature.write_text(json.dumps(sign_review(receipt,private)))
    result=verify_review(receipt,signature,public,trust,trust_sha,floor_report,now=now)
    assert result["status"]=="verified_operator_provider_review_claim"
    assert result["actual_provider_controls_independently_verified"] is False
    with pytest.raises(ValueError,match="does_not_bind_verified_floor"):
        verify_review(receipt,signature,public,trust,trust_sha,{**floor_report,"receipt_sha256":"b"*64},now=now)
    with pytest.raises(ValueError,match="expired_or_invalid_window"):
        verify_review(receipt,signature,public,trust,trust_sha,floor_report,now=now+timedelta(days=31))
    floor_private=tmp_path/"floor-private.pem"; floor_private.write_bytes(floor_key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    floor_public=tmp_path/"floor-public.pem"; floor_public.write_bytes(floor_key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    floor_signature=tmp_path/"floor-key-signature.json"; floor_signature.write_text(json.dumps(sign_review(receipt,floor_private)))
    with pytest.raises(ValueError,match="distinct_floor_signer"):
        verify_review(receipt,floor_signature,floor_public,trust,trust_sha,floor_report,now=now)
