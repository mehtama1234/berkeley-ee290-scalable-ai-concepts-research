import base64, hashlib, json
from datetime import datetime, timedelta, timezone
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from test_external_audit_provider_intake import _completed_template
from services.audit_retention.fake_provider import SyntheticRetentionProvider
from services.audit_retention.provider_adapter import read_only_observation, RECEIPT_DOMAIN
from scripts.signer_rotation_controller import create_ledger_checkpoint
from scripts.decision_review_registry_checkpoint import canonical_digest

def _seal_receipt(body,key):
    receipt={k:v for k,v in body.items() if k not in {"receipt_sha256","signature"}}
    receipt["receipt_sha256"]=canonical_digest(receipt)
    der=key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    signature=key.sign(RECEIPT_DOMAIN+receipt["receipt_sha256"].encode())
    receipt["signature"]={"schema":"aetherstack.external-audit-provider-retention-signature/1","algorithm":"Ed25519",
      "key_id":hashlib.sha256(der).hexdigest(),"signature_base64":base64.b64encode(signature).decode()}
    return receipt

def _fixture(tmp_path,now=None):
    instant=now or datetime.now(timezone.utc)
    intake=_completed_template(); intake["retention"]["minimum_days"]=30
    ledger=tmp_path/"ledger.jsonl"; ledger.touch(); ledger.chmod(0o600)
    key=Ed25519PrivateKey.generate(); private=tmp_path/"checkpoint-private.pem"; public=tmp_path/"checkpoint-public.pem"
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    public.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    private.chmod(0o600); public.chmod(0o600)
    checkpoint_doc=create_ledger_checkpoint(ledger,"synthetic-auditor",private)
    checkpoint=json.dumps(checkpoint_doc,sort_keys=True,indent=2).encode()+b"\n"
    checkpoint_path=tmp_path/"checkpoint.json"; checkpoint_path.write_bytes(checkpoint); checkpoint_path.chmod(0o600)
    provider_key=Ed25519PrivateKey.generate(); provider_private=tmp_path/"provider-private.pem"; provider_public=tmp_path/"provider-public.pem"
    provider_private.write_bytes(provider_key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    provider_public.write_bytes(provider_key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    provider_private.chmod(0o600); provider_public.chmod(0o600)
    intake["receipt_contract"]["signature_algorithm"]="Ed25519"
    intake["receipt_contract"]["signer_key_sha256"]=hashlib.sha256(provider_public.read_bytes()).hexdigest()
    receipt={"schema":"aetherstack.external-audit-provider-readback-observation/1",
      "provider_id":intake["provider"]["provider_id"],"external_receipt_id":intake["retention"]["external_receipt_id"],
      "object_identity":intake["retrieval"]["object_identity_reference"],"checkpoint_sha256":checkpoint_doc["checkpoint_sha256"],
      "stored_artifact_sha256":hashlib.sha256(checkpoint).hexdigest(),
      "retention_until":(instant+timedelta(days=45)).isoformat().replace("+00:00","Z"),
      "observed_at":instant.isoformat().replace("+00:00","Z"),"retrieval_reference":"readback://synthetic/1"}
    receipt=_seal_receipt(receipt,provider_key)
    adapter=SyntheticRetentionProvider(receipt["provider_id"],receipt["external_receipt_id"],receipt["object_identity"],receipt,checkpoint)
    return intake,checkpoint,receipt,adapter,ledger,checkpoint_path,public,hashlib.sha256(public.read_bytes()).hexdigest(),provider_key,provider_public

def test_fake_provider_exercises_exact_readback_contract_but_never_satisfies_gate(tmp_path):
    now=datetime.now(timezone.utc); intake,checkpoint,receipt,adapter,ledger,checkpoint_path,public,pin,provider_key,provider_public=_fixture(tmp_path,now)
    report=read_only_observation(intake,adapter,checkpoint_path,ledger,public,pin,provider_public,now=now)
    assert report["observation_complete"] is True and report["readback_bytes_match"] is True
    assert report["adapter_claims_synthetic_evidence"] is True
    assert report["provider_receipt_signature_verified"] is True
    assert report["provider_transport_identity_verified"] is False
    assert report["checkpoint_signature_verified"] is True and report["checkpoint_history_prefix_verified"] is True
    assert report["external_retention_verified"] is False and report["audit_retention_gate_satisfied"] is False
    assert report["production_access_granted"] is False and report["deployment_triggered"] is False
    assert adapter.lookup_count==1 and adapter.readback_count==1
    assert adapter.lookup_ids==[intake["retention"]["external_receipt_id"]]
    assert adapter.object_ids==[intake["retrieval"]["object_identity_reference"]]

def test_provider_adapter_fails_closed_on_provider_object_digest_or_retention_mismatch(tmp_path):
    now=datetime.now(timezone.utc); intake,checkpoint,receipt,adapter,ledger,checkpoint_path,public,pin,provider_key,provider_public=_fixture(tmp_path,now)
    tampered={k:v for k,v in receipt.items() if k not in {"receipt_sha256","signature"}}; tampered["stored_artifact_sha256"]="0"*64
    adapter=SyntheticRetentionProvider(receipt["provider_id"],receipt["external_receipt_id"],receipt["object_identity"],_seal_receipt(tampered,provider_key),checkpoint)
    with pytest.raises(ValueError,match="source_binding_mismatch"):
        read_only_observation(intake,adapter,checkpoint_path,ledger,public,pin,provider_public,now=now)
    other=tmp_path/"other"; other.mkdir(); intake,checkpoint,receipt,adapter,ledger,checkpoint_path,public,pin,provider_key,provider_public=_fixture(other,now); adapter._checkpoint=b"different bytes"
    with pytest.raises(ValueError,match="readback_bytes_mismatch"):
        read_only_observation(intake,adapter,checkpoint_path,ledger,public,pin,provider_public,now=now)

def test_provider_adapter_rejects_stale_observation_and_incomplete_intake(tmp_path):
    now=datetime.now(timezone.utc); intake,checkpoint,receipt,adapter,ledger,checkpoint_path,public,pin,provider_key,provider_public=_fixture(tmp_path,now)
    stale={k:v for k,v in receipt.items() if k not in {"receipt_sha256","signature"}}; stale["observed_at"]=(now-timedelta(minutes=6)).isoformat().replace("+00:00","Z")
    adapter=SyntheticRetentionProvider(receipt["provider_id"],receipt["external_receipt_id"],receipt["object_identity"],_seal_receipt(stale,provider_key),checkpoint)
    with pytest.raises(ValueError,match="stale_or_expired"):
        read_only_observation(intake,adapter,checkpoint_path,ledger,public,pin,provider_public,now=now)
    intake["status"]="draft"
    with pytest.raises(ValueError,match="not_operator_reviewed"):
        read_only_observation(intake,adapter,checkpoint_path,ledger,public,pin,provider_public,now=now)

def test_provider_is_not_called_until_checkpoint_signature_and_history_verify(tmp_path):
    now=datetime.now(timezone.utc); intake,checkpoint,receipt,adapter,ledger,checkpoint_path,public,pin,provider_key,provider_public=_fixture(tmp_path,now)
    corrupted=json.loads(checkpoint_path.read_text()); corrupted["signature"]["signature_base64"]="A"*86+"=="
    checkpoint_path.write_text(json.dumps(corrupted)); checkpoint_path.chmod(0o600)
    with pytest.raises(ValueError,match="signature_invalid"):
        read_only_observation(intake,adapter,checkpoint_path,ledger,public,pin,provider_public,now=now)
    assert adapter.lookup_count==0 and adapter.readback_count==0

def test_provider_receipt_requires_exact_pinned_key_and_valid_signature(tmp_path):
    now=datetime.now(timezone.utc); intake,checkpoint,receipt,adapter,ledger,checkpoint_path,public,pin,provider_key,provider_public=_fixture(tmp_path,now)
    intake["receipt_contract"]["signer_key_sha256"]="0"*64
    with pytest.raises(ValueError,match="public_key_pin_mismatch"):
        read_only_observation(intake,adapter,checkpoint_path,ledger,public,pin,tmp_path/"provider-public.pem",now=now)
    intake["receipt_contract"]["signer_key_sha256"]=hashlib.sha256(provider_public.read_bytes()).hexdigest()
    invalid=dict(receipt); invalid["signature"]={**receipt["signature"],"signature_base64":"A"*86+"=="}
    adapter=SyntheticRetentionProvider(receipt["provider_id"],receipt["external_receipt_id"],receipt["object_identity"],invalid,checkpoint)
    with pytest.raises(ValueError,match="signature_invalid"):
        read_only_observation(intake,adapter,checkpoint_path,ledger,public,pin,provider_public,now=now)
    assert adapter.readback_count==0

@pytest.mark.parametrize("code",["unauthorized","forbidden","not_found","rate_limited","server_error","timeout"])
def test_adapter_conformance_lookup_failures_are_sanitized_and_never_read_objects(tmp_path,code):
    now=datetime.now(timezone.utc); intake,checkpoint,receipt,adapter,ledger,checkpoint_path,public,pin,provider_key,provider_public=_fixture(tmp_path,now)
    adapter=SyntheticRetentionProvider(receipt["provider_id"],receipt["external_receipt_id"],receipt["object_identity"],receipt,checkpoint,
      lookup_error=code)
    with pytest.raises(ValueError,match="provider_lookup_"+code) as caught:
        read_only_observation(intake,adapter,checkpoint_path,ledger,public,pin,provider_public,now=now)
    assert "secret" not in str(caught.value)
    assert adapter.lookup_ids==[intake["retention"]["external_receipt_id"]]
    assert adapter.lookup_attempts==1 and adapter.readback_attempts==0

@pytest.mark.parametrize("code",["unauthorized","forbidden","not_found","rate_limited","server_error","timeout"])
def test_adapter_conformance_readback_failures_are_sanitized_and_fail_closed(tmp_path,code):
    now=datetime.now(timezone.utc); intake,checkpoint,receipt,adapter,ledger,checkpoint_path,public,pin,provider_key,provider_public=_fixture(tmp_path,now)
    adapter=SyntheticRetentionProvider(receipt["provider_id"],receipt["external_receipt_id"],receipt["object_identity"],receipt,checkpoint,
      readback_error=code)
    with pytest.raises(ValueError,match="provider_readback_"+code) as caught:
        read_only_observation(intake,adapter,checkpoint_path,ledger,public,pin,provider_public,now=now)
    assert "secret" not in str(caught.value)
    assert adapter.lookup_attempts==1 and adapter.readback_attempts==1
    assert adapter.readback_count==0

def test_adapter_conformance_normalizes_unexpected_provider_exceptions(tmp_path):
    now=datetime.now(timezone.utc); intake,checkpoint,receipt,adapter,ledger,checkpoint_path,public,pin,provider_key,provider_public=_fixture(tmp_path,now)
    adapter.lookup_receipt=lambda _receipt_id: (_ for _ in ()).throw(RuntimeError("private response token"))
    with pytest.raises(ValueError,match="provider_lookup_failed") as caught:
        read_only_observation(intake,adapter,checkpoint_path,ledger,public,pin,provider_public,now=now)
    assert "private response token" not in str(caught.value)
