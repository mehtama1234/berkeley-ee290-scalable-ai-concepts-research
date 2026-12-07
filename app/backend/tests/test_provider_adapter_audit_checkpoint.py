import hashlib, json, os
from datetime import datetime, timedelta, timezone
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from scripts.external_audit_retention import create_retention_attestation, verify_retention_attestation
from scripts.signer_rotation_controller import canonical_digest
from services.audit_retention.fake_provider import SyntheticRetentionProvider
from services.audit_retention.provider_adapter import read_only_audit_export_observation
from services.audit_retention.provider_adapter_audit_log import append_provider_adapter_audit_event
from services.audit_retention.provider_adapter_checkpoint import (build_provider_adapter_audit_export,
    create_provider_adapter_audit_checkpoint,verify_provider_adapter_audit_checkpoint_bytes,
    verify_provider_adapter_audit_export_bytes)
from test_audit_retention_provider_adapter import _seal_receipt
from test_audit_retention_provider_registry import _registration_fixture

def _key_files(tmp_path,name="checkpoint"):
    key=Ed25519PrivateKey.generate(); private=tmp_path/(name+"-private.pem"); public=tmp_path/(name+"-public.pem")
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    public.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    os.chmod(private,0o600); os.chmod(public,0o600)
    return key,private,public,hashlib.sha256(public.read_bytes()).hexdigest()

def _populated_log(tmp_path):
    _,intake,_,adapter,_,_,_,_,_,intake_path,acceptance_path,registry=_registration_fixture(tmp_path)
    registry.register(adapter,acceptance_path,intake_path)
    return intake,adapter,registry

def test_signed_export_verifies_exact_log_prefix_and_allows_later_appends(tmp_path):
    now=datetime.now(timezone.utc); intake,adapter,registry=_populated_log(tmp_path)
    key,private,public,pin=_key_files(tmp_path)
    checkpoint,log_raw=create_provider_adapter_audit_checkpoint(registry._audit_log_path,"independent-custodian",private,now=now)
    checkpoint_raw=(json.dumps(checkpoint,sort_keys=True,indent=2)+"\n").encode()
    export=build_provider_adapter_audit_export(checkpoint,log_raw)
    verified=verify_provider_adapter_audit_export_bytes(export,public,pin)
    assert verified["valid_checkpoint"] is True and verified["event_count"]==1
    assert verified["event_log_prefix"]==log_raw and verified["export_sha256"]==hashlib.sha256(export).hexdigest()
    assert verified["external_durability_verified"] is False
    append_provider_adapter_audit_event(registry._audit_log_path,actor_id="operator-claim",configuration_id="config-v1",
      action="observation_started",outcome="started",provider_id=intake["provider"]["provider_id"],
      acceptance_sha256=registry._acceptance_pin,intake_sha256=None,adapter_version=adapter.adapter_version)
    current=registry._audit_log_path.read_bytes()
    extended=verify_provider_adapter_audit_checkpoint_bytes(checkpoint_raw,current,public,pin)
    assert extended["ledger_has_appends"] is True and extended["current_event_count"]==2
    assert extended["event_log_prefix"]==log_raw
    from services.audit_retention.provider_adapter_checkpoint import restore_provider_adapter_audit_log_bytes
    restored,recovery=restore_provider_adapter_audit_log_bytes(export,public,pin)
    recovery_path=tmp_path/"recovered-provider-adapter-audit.jsonl"
    from scripts.safe_artifact import atomic_create_artifact
    atomic_create_artifact(recovery_path,restored,mode=0o600)
    assert restored==log_raw and recovery_path.read_bytes()==log_raw
    assert recovery["restored_event_count"]==1 and recovery["recovery_restores_checkpointed_prefix_only"] is True
    assert recovery["later_uncheckpointed_events_recovered"] is False
    assert recovery["external_durability_verified"] is False
    with pytest.raises(FileExistsError):
        atomic_create_artifact(recovery_path,b"replace attempt",mode=0o600)
    with pytest.raises(ValueError,match="history_truncated"):
        verify_provider_adapter_audit_checkpoint_bytes(checkpoint_raw,b"",public,pin)
    with pytest.raises(ValueError,match="pin_mismatch"):
        verify_provider_adapter_audit_export_bytes(export,public,"0"*64)
    with pytest.raises(ValueError,match="encoding_not_canonical"):
        verify_provider_adapter_audit_export_bytes(export+b"trailing",public,pin)
    bad_checkpoint={**checkpoint,"signature":{**checkpoint["signature"],"signature_base64":"A"*86+"=="}}
    with pytest.raises(ValueError,match="signature_invalid"):
        verify_provider_adapter_audit_export_bytes(build_provider_adapter_audit_export(bad_checkpoint,log_raw),public,pin)
    changed_log=log_raw.replace(b'"outcome":"accepted"',b'"outcome":"rejected"')
    with pytest.raises(ValueError,match="audit_chain_invalid"):
        verify_provider_adapter_audit_checkpoint_bytes(checkpoint_raw,changed_log,public,pin)

def test_signed_audit_export_flows_through_adapter_and_retention_attestation(tmp_path):
    now=datetime.now(timezone.utc); intake,_,registry=_populated_log(tmp_path)
    checkpoint_key,checkpoint_private,checkpoint_public,checkpoint_pin=_key_files(tmp_path)
    checkpoint,log_raw=create_provider_adapter_audit_checkpoint(registry._audit_log_path,"audit-custodian",checkpoint_private,now=now)
    checkpoint_raw=(json.dumps(checkpoint,sort_keys=True,indent=2)+"\n").encode()
    export_raw=build_provider_adapter_audit_export(checkpoint,log_raw)
    checkpoint_path=tmp_path/"provider-audit-checkpoint.json"; checkpoint_path.write_bytes(checkpoint_raw)
    export_path=tmp_path/"provider-audit-export.zip"; export_path.write_bytes(export_raw)
    provider_key,provider_private,provider_public,provider_pin=_key_files(tmp_path,"provider")
    intake["receipt_contract"]["signer_key_sha256"]=provider_pin
    observed_at=now-timedelta(seconds=1); retention_until=now+timedelta(days=60)
    receipt=_seal_receipt({"schema":"aetherstack.external-audit-provider-readback-observation/1",
      "provider_id":intake["provider"]["provider_id"],"external_receipt_id":intake["retention"]["external_receipt_id"],
      "object_identity":intake["retrieval"]["object_identity_reference"],"checkpoint_sha256":checkpoint["checkpoint_sha256"],
      "stored_artifact_sha256":hashlib.sha256(export_raw).hexdigest(),
      "retention_until":retention_until.isoformat().replace("+00:00","Z"),
      "observed_at":observed_at.isoformat().replace("+00:00","Z"),"retrieval_reference":"readback://provider-audit/1"},provider_key)
    adapter=SyntheticRetentionProvider(receipt["provider_id"],receipt["external_receipt_id"],receipt["object_identity"],receipt,export_raw)
    report=read_only_audit_export_observation(intake,adapter,export_path,checkpoint_public,checkpoint_pin,provider_public,now=now)
    assert report["observation_complete"] is True and report["checkpoint_history_prefix_verified"] is True
    assert report["provider_audit_export_sha256"]==hashlib.sha256(export_raw).hexdigest()
    assert report["audit_retention_gate_satisfied"] is False and report["production_access_granted"] is False
    evidence_path=tmp_path/"provider-receipt-evidence.json"; evidence_path.write_bytes(json.dumps(receipt,sort_keys=True).encode())
    observation_path=tmp_path/"provider-observation.json"; observation_path.write_bytes(evidence_path.read_bytes())
    attestor_key,attestor_private,attestor_public,attestor_pin=_key_files(tmp_path,"attestor")
    attestation=create_retention_attestation(checkpoint_path,export_path,evidence_path,observation_path,checkpoint_public,checkpoint_pin,
      provider_public,provider_pin,intake["provider"]["provider_id"],intake["retention"]["external_receipt_id"],
      "independent-custodian","readback://provider-audit/1",observed_at.isoformat().replace("+00:00","Z"),
      retention_until.isoformat().replace("+00:00","Z"),attestor_private,now=now)
    attestation_path=tmp_path/"retention-attestation.json"; attestation_path.write_text(json.dumps(attestation,sort_keys=True))
    verified=verify_retention_attestation(attestation_path,checkpoint_path,export_path,evidence_path,observation_path,
      checkpoint_public,checkpoint_pin,provider_public,provider_pin,attestor_public,attestor_pin,now=now)
    assert verified["valid_retention_attestation"] is True
    assert verified["provider_audit_export_verified"] is True and verified["retrieved_artifact_bytes_match"] is True
    assert verified["retrieved_checkpoint_bytes_match"] is False
    assert verified["provider_retention_independently_verified"] is False
    assert verified["production_access_granted"] is False
