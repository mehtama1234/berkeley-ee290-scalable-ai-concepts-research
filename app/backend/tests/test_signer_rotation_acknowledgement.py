import hashlib, json, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from scripts.signer_rotation_lifecycle_artifact import create_snapshot
from scripts.signer_rotation_review_acknowledgement import create_acknowledgement, sign_acknowledgement
from scripts.publish_trial_readiness_trust_manifest import validate_and_canonicalize
from scripts.verify_external_governance_receipt import verify_receipt
from scripts.index_external_governance_receipt import append_governance_receipt


def _empty_lifecycle():
    return {"schema":"aetherstack.signer-rotation-lifecycle-review/1",
        "generations":[{"manifest_id":"policy-v1","sha256":"1"*64,"expires_at":"2098-01-01T00:00:00Z"},
                       {"manifest_id":"policy-v2","sha256":"2"*64,"expires_at":"2098-01-01T00:00:00Z"}],
        "keys":[],"lineage_findings":[],"all_generation_pin_provenance_authenticated":False,
        "rotation_approval_authenticated":False,"policy_activation_observed":False,
        "production_key_custody_ready":False,"production_access_granted":False,"authorization_changed":False}
def _fixture(tmp_path):
    snapshot=tmp_path/"lifecycle-review.json"
    artifact=create_snapshot(_empty_lifecycle(),captured_at="2026-12-06T00:00:00Z")
    snapshot.write_text(json.dumps(artifact))
    private=Ed25519PrivateKey.generate()
    public=private.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
    der=private.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id=hashlib.sha256(der).hexdigest()
    policy={"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":"review-approvers-v1",
      "issued_at":"2026-01-01T00:00:00Z","expires_at":"2098-01-01T00:00:00Z","keys":[{
       "key_id":key_id,"owner":"Rotation Reviewer","allowed_artifacts":["signer_rotation_review_acknowledgement"],
       "valid_from":"2020-01-01T00:00:00Z","valid_until":"2099-01-01T00:00:00Z","revoked":False}]}
    policy_bytes=validate_and_canonicalize(json.dumps(policy).encode())
    trust=tmp_path/"review-policy.json"; trust.write_bytes(policy_bytes)
    return snapshot,artifact,private,trust,hashlib.sha256(policy_bytes).hexdigest(),key_id


def test_signed_acknowledgement_binds_exact_snapshot_and_indexes_as_audit_only(tmp_path):
    snapshot,artifact,private,trust,pin,key_id=_fixture(tmp_path)
    receipt=create_acknowledgement(snapshot,"review-ack-001","Rotation Reviewer","changes_requested",
        "Reconcile the recovery recipient coverage before the next review.",pin)
    receipt_path=tmp_path/"ack.json"; receipt_path.write_text(json.dumps(receipt))
    private_path=tmp_path/"reviewer-private.pem"
    private_path.write_bytes(private.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    signature=sign_acknowledgement(receipt_path,private_path)
    signature_path=tmp_path/"ack.signature.json"; signature_path.write_text(json.dumps(signature))
    public_path=tmp_path/"reviewer-public.pem"; public_path.write_bytes(private.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    verified=verify_receipt(receipt_path,signature_path,public_path,trust,pin,lifecycle_snapshot_path=snapshot)
    assert verified["review_acknowledgement_authenticated"] is True
    assert verified["disposition"]=="changes_requested"
    assert verified["snapshot_sha256"]==artifact["snapshot_sha256"]
    assert verified["policy_activated"] is False and verified["production_access_granted"] is False
    index=tmp_path/"governance-events.jsonl"
    indexed=append_governance_receipt(index,verified)
    assert indexed["event"]=="signer_rotation_review_acknowledgement_imported"
    assert indexed["production_access_granted"] is False


def test_acknowledgement_rejects_substituted_snapshot_and_wrong_policy_pin(tmp_path):
    snapshot,artifact,private,trust,pin,key_id=_fixture(tmp_path)
    receipt=create_acknowledgement(snapshot,"review-ack-002","Rotation Reviewer","reviewed","Looks consistent.",pin)
    receipt_path=tmp_path/"ack.json"; receipt_path.write_text(json.dumps(receipt))
    private_path=tmp_path/"reviewer-private.pem"
    private_path.write_bytes(private.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    signature_path=tmp_path/"ack.signature.json"; signature_path.write_text(json.dumps(sign_acknowledgement(receipt_path,private_path)))
    public_path=tmp_path/"reviewer-public.pem"; public_path.write_bytes(private.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    different=tmp_path/"different-snapshot.json"
    different.write_text(json.dumps(create_snapshot(_empty_lifecycle(),captured_at="2026-12-06T00:00:01Z")))
    with pytest.raises(ValueError,match="does_not_bind_lifecycle_snapshot"):
        verify_receipt(receipt_path,signature_path,public_path,trust,pin,lifecycle_snapshot_path=different)
    with pytest.raises(ValueError,match="trust-manifest SHA-256 does not match"):
        verify_receipt(receipt_path,signature_path,public_path,trust,"0"*64,lifecycle_snapshot_path=snapshot)


def test_acknowledgement_cli_creates_private_receipt_and_signature(tmp_path):
    snapshot,artifact,private,trust,pin,key_id=_fixture(tmp_path)
    private_path=tmp_path/"reviewer-private.pem"
    private_path.write_bytes(private.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    receipt=tmp_path/"created-ack.json"; signature=tmp_path/"created-ack.signature.json"
    created=subprocess.run([sys.executable,str(ROOT/"scripts/create_signer_rotation_review_acknowledgement.py"),str(snapshot),
      "--receipt-id","cli-ack","--approver-id","Rotation Reviewer","--disposition","accepted_for_follow_up",
      "--rationale","Recorded for review only.","--trust-manifest-sha256",pin,"--output",str(receipt)],cwd=ROOT,capture_output=True,text=True)
    assert created.returncode==0,created.stderr+created.stdout
    signed=subprocess.run([sys.executable,str(ROOT/"scripts/sign_signer_rotation_review_acknowledgement.py"),str(receipt),
      "--private-key",str(private_path),"--output",str(signature)],cwd=ROOT,capture_output=True,text=True)
    assert signed.returncode==0,signed.stderr+signed.stdout
    assert receipt.stat().st_mode&0o777==0o600 and signature.stat().st_mode&0o777==0o600
    public_path=tmp_path/"reviewer-public.pem"
    public_path.write_bytes(private.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    assert verify_receipt(receipt,signature,public_path,trust,pin,lifecycle_snapshot_path=snapshot)["review_acknowledgement_authenticated"] is True
    blocked=subprocess.run([sys.executable,str(ROOT/"scripts/create_signer_rotation_review_acknowledgement.py"),str(snapshot),
      "--receipt-id","cli-ack","--approver-id","Rotation Reviewer","--disposition","accepted_for_follow_up",
      "--rationale","Recorded for review only.","--trust-manifest-sha256",pin,"--output",str(receipt)],cwd=ROOT,capture_output=True,text=True)
    assert blocked.returncode==2


def test_acknowledgement_reports_expiry_without_treating_expired_review_as_current(tmp_path):
    snapshot,artifact,private,trust,pin,key_id=_fixture(tmp_path)
    historical_now=datetime(2025,1,1,tzinfo=timezone.utc)
    receipt=create_acknowledgement(snapshot,"expired-review","Rotation Reviewer","reviewed",
        "Historical review only.",pin,expires_at="2025-01-02T00:00:00Z",now=historical_now)
    receipt_path=tmp_path/"expired-review.json"; receipt_path.write_text(json.dumps(receipt))
    private_path=tmp_path/"reviewer-private.pem"
    private_path.write_bytes(private.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    signature_path=tmp_path/"expired-review.signature.json"
    signature_path.write_text(json.dumps(sign_acknowledgement(receipt_path,private_path)))
    public_path=tmp_path/"reviewer-public.pem"
    public_path.write_bytes(private.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    verified=verify_receipt(receipt_path,signature_path,public_path,trust,pin,lifecycle_snapshot_path=snapshot)
    assert verified["review_acknowledgement_authenticated"] is True
    assert verified["acknowledgement_current"] is False
    assert verified["expires_at"]=="2025-01-02T00:00:00Z"
