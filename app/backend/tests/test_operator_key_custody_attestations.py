import base64, hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
from scripts.operator_key_custody_handoff import create_handoff
from scripts.operator_key_custody_attestations import verify_handoff_attestations
from scripts.decision_review_registry_checkpoint import canonical_digest
from scripts.decision_review_recovery_encryption import encrypt_package
from scripts.publish_trial_readiness_trust_manifest import validate_and_canonicalize
from scripts.verify_external_governance_receipt import verify_receipt
from scripts.index_external_governance_receipt import append_governance_receipt


def _private_pem(key):
    return key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())
def _public_pem(key):
    public=key.public_key() if hasattr(key,"public_key") else key
    return public.public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
def _key_id(key):
    der=key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    return hashlib.sha256(der).hexdigest()
def _policy(path,signer,owner,kind):
    body={"schema":"aetherstack.trial-readiness-trust-manifest/1","manifest_id":"fixture-"+kind,
          "issued_at":"2026-01-01T00:00:00Z","expires_at":"2098-01-01T00:00:00Z",
          "keys":[{"key_id":_key_id(signer),"owner":owner,"allowed_artifacts":[kind],
                    "valid_from":"2020-01-01T00:00:00Z","valid_until":"2099-01-01T00:00:00Z","revoked":False}]}
    raw=validate_and_canonicalize(json.dumps(body).encode()); path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()
def _write_signed_receipt(path,signature_path,signer,kind,body):
    body["receipt_sha256"]=canonical_digest(body)
    receipt=body["receipt_sha256"]
    msg=f"aetherstack-external-governance-receipt-v1\0{kind}\0{receipt}".encode()
    env={"schema":"aetherstack.external-governance-receipt-signature/1","algorithm":"Ed25519",
         "artifact_kind":kind,"artifact_sha256":receipt,"key_id":_key_id(signer),
         "signature_base64":base64.b64encode(signer.sign(msg)).decode()}
    path.write_text(json.dumps(body)); signature_path.write_text(json.dumps(env))
    return body


def _fixture(tmp_path,wrong_recipient=False):
    evidence=tmp_path/"evidence"; evidence.mkdir(parents=True)
    subject=X25519PrivateKey.generate(); subject_path=evidence/"successor-recipient.pub"
    subject_path.write_bytes(_public_pem(subject.public_key()))
    subject_key_id=_key_id(subject)
    custody_signer=Ed25519PrivateKey.generate(); custody_signer_path=evidence/"custody-approver.pub"
    custody_signer_path.write_bytes(_public_pem(custody_signer.public_key()))
    custody_policy=evidence/"custody-policy.json"
    custody_pin=_policy(custody_policy,custody_signer,"Independent Key Reviewer","operator_key_custody_attestation")
    custody_receipt=evidence/"custody-receipt.json"; custody_sig=evidence/"custody-receipt.sig.json"
    now=datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00","Z")
    _write_signed_receipt(custody_receipt,custody_sig,custody_signer,"operator_key_custody_attestation",{
        "schema":"aetherstack.operator-key-custody-attestation/1","receipt_id":"custody-001",
        "attestor_id":"Independent Key Reviewer","attestor_role":"Independent Pin Witness","attested_at":now,
        "key_owner_id":"Platform Key Custodian","key_id":subject_key_id,"key_algorithm":"X25519",
        "public_key_sha256":hashlib.sha256(subject_path.read_bytes()).hexdigest(),"provenance_method":"organization_hsm",
        "custody_scope":"successor recovery recipient key","access_review_reference":"review://access/1",
        "valid_until":"2098-01-01T00:00:00Z","trust_manifest_sha256":custody_pin})

    package_source=tmp_path/"synthetic-package"; package_source.mkdir(); (package_source/"fixture.txt").write_text("synthetic")
    recovery_package=evidence/"recovery.enc"
    # encrypt_package expects a PEM public key file, supplied separately from the local private test key.
    recipient_pub=evidence/"recipient.pub"; recipient_pub.write_bytes(_public_pem(subject.public_key()))
    encrypt_package(package_source,[recipient_pub],recovery_package)
    package_envelope=json.loads(recovery_package.read_text())
    recipient_id=("f"*64) if wrong_recipient else subject_key_id
    drill_signer=Ed25519PrivateKey.generate(); drill_pub=evidence/"recovery-custodian.pub"
    drill_pub.write_bytes(_public_pem(drill_signer.public_key()))
    drill_policy=evidence/"drill-policy.json"
    drill_pin=_policy(drill_policy,drill_signer,"Audit Recovery Custodian","recovery_recipient_restore_drill_receipt")
    drill_receipt=evidence/"restore-drill.json"; drill_sig=evidence/"restore-drill.sig.json"
    _write_signed_receipt(drill_receipt,drill_sig,drill_signer,"recovery_recipient_restore_drill_receipt",{
        "schema":"aetherstack.recovery-recipient-restore-drill-receipt/1","receipt_id":"restore-001",
        "custodian_id":"Audit Recovery Custodian","custodian_role":"Audit Recovery Custodian","performed_at":now,
        "package_sha256":hashlib.sha256(recovery_package.read_bytes()).hexdigest(),"recipient_key_id":recipient_id,
        "checkpoint_sha256":"1"*64,"registry_sha256":"2"*64,"restore_result":"restored_and_verified",
        "drill_reference":"recovery-drill://fixture/001","trust_manifest_sha256":drill_pin})

    handoff=create_handoff("attestation-fixture")
    for control in handoff["controls"]:
        if control["control_id"]=="successor_signer_provenance": ref=subject_path
        elif control["control_id"]=="recovery_recipient_coverage": ref=recovery_package
        else: continue
        raw=ref.read_bytes(); control.update({"evidence_status":"provided","evidence_reference":ref.name,
            "evidence_sha256":hashlib.sha256(raw).hexdigest()})
    handoff_path=evidence/"handoff.json"; handoff_path.write_text(json.dumps(handoff))
    return {"evidence":evidence,"handoff":handoff_path,"subject":subject_path,"package":recovery_package,
        "custody_receipt":custody_receipt,"custody_sig":custody_sig,"custody_pub":custody_signer_path,
        "custody_policy":custody_policy,"custody_pin":custody_pin,"drill_receipt":drill_receipt,
        "drill_sig":drill_sig,"drill_pub":drill_pub,"drill_policy":drill_policy,"drill_pin":drill_pin}

def _verify(f):
    return verify_handoff_attestations(f["handoff"],f["evidence"],custody_receipt_ref=f["custody_receipt"].name,
        custody_signature_ref=f["custody_sig"].name,custody_signer_public_key_ref=f["custody_pub"].name,
        custody_trust_manifest_ref=f["custody_policy"].name,custody_trust_manifest_sha256=f["custody_pin"],
        custody_subject_public_key_ref=f["subject"].name,custody_control_id="successor_signer_provenance",
        restore_receipt_ref=f["drill_receipt"].name,restore_signature_ref=f["drill_sig"].name,
        restore_signer_public_key_ref=f["drill_pub"].name,restore_trust_manifest_ref=f["drill_policy"].name,
        restore_trust_manifest_sha256=f["drill_pin"],encrypted_package_ref=f["package"].name)


def test_signed_custody_and_restore_drill_receipts_bind_handoff_evidence(tmp_path):
    fixture=_fixture(tmp_path); report=_verify(fixture)
    assert report["authenticated_control_statements"]["successor_signer_provenance"]["claim_authenticated"] is True
    assert report["authenticated_control_statements"]["successor_signer_provenance"]["physical_custody_independently_observed"] is False
    assert report["authenticated_control_statements"]["recovery_recipient_coverage"]["claim_authenticated"] is True
    assert report["authenticated_control_statements"]["recovery_recipient_coverage"]["restore_operation_independently_observed"] is False
    assert report["production_key_custody_ready"] is False and report["production_access_granted"] is False
    custody=verify_receipt(fixture["custody_receipt"],fixture["custody_sig"],fixture["custody_pub"],
        fixture["custody_policy"],fixture["custody_pin"],subject_public_key_path=fixture["subject"])
    recovery=verify_receipt(fixture["drill_receipt"],fixture["drill_sig"],fixture["drill_pub"],
        fixture["drill_policy"],fixture["drill_pin"],encrypted_package_path=fixture["package"])
    index=tmp_path/"governance-events.jsonl"
    assert append_governance_receipt(index,custody)["event"]=="operator_key_custody_attestation_imported"
    drill_event=append_governance_receipt(index,recovery)
    assert drill_event["event"]=="recovery_recipient_restore_drill_receipt_imported"
    assert drill_event["production_access_granted"] is False


def test_receipts_reject_wrong_package_recipient_and_changed_subject_key(tmp_path):
    bad_recipient=_fixture(tmp_path/"wrong",wrong_recipient=True)
    with pytest.raises(ValueError,match="recipient_not_in_encrypted_package"):
        _verify(bad_recipient)
    changed=_fixture(tmp_path/"changed")
    changed["subject"].write_bytes(_public_pem(X25519PrivateKey.generate().public_key()))
    with pytest.raises(ValueError,match="handoff_evidence_digest_mismatch"):
        _verify(changed)


def test_signed_custody_receipt_requires_independently_pinned_signer_policy(tmp_path):
    fixture=_fixture(tmp_path)
    with pytest.raises(ValueError,match="trust-manifest SHA-256 does not match"):
        fixture["custody_pin"]="0"*64
        _verify(fixture)
