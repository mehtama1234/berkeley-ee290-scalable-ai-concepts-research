import hashlib, json
from datetime import datetime, timedelta, timezone
import pytest
from cryptography.hazmat.primitives import serialization
from services.audit_retention.registry import ProviderAdapterRegistry
from services.audit_retention.fake_provider import SyntheticRetentionProvider
from services.audit_retention.provider_adapter_audit_log import verify_provider_adapter_audit_log
from test_audit_retention_provider_adapter import _fixture, _seal_receipt
from test_external_audit_provider_adapter_acceptance import _completed_acceptance
from app.backend.tests.test_decision_feedback_audit_anchor import _keys, _proof
from scripts.decision_feedback_audit_anchor import create_anchor

def _registration_fixture(tmp_path):
    now=datetime.now(timezone.utc)
    intake,checkpoint,receipt,adapter,ledger,checkpoint_path,checkpoint_public,checkpoint_pin,provider_key,provider_public=_fixture(tmp_path,now)
    intake_raw=json.dumps(intake).encode(); intake_path=tmp_path/"reviewed-intake.json"; intake_path.write_bytes(intake_raw)
    acceptance=_completed_acceptance(intake)
    acceptance_raw=json.dumps(acceptance).encode(); acceptance_path=tmp_path/"reviewed-acceptance.json"; acceptance_path.write_bytes(acceptance_raw)
    audit_log=tmp_path/"private-audit"/"provider-adapter.jsonl"
    registry=ProviderAdapterRegistry(enabled=True,acceptance_sha256=hashlib.sha256(acceptance_raw).hexdigest(),
      audit_log_path=audit_log,actor_id="synthetic-test-operator",configuration_id="fixture-registry-v1")
    return now,intake,receipt,adapter,ledger,checkpoint_path,checkpoint_public,checkpoint_pin,provider_public,intake_path,acceptance_path,registry

def test_registration_is_disabled_by_default_even_with_a_complete_review_package(tmp_path):
    _,_,_,adapter,_,_,_,_,_,intake_path,acceptance_path,_=_registration_fixture(tmp_path)
    disabled=ProviderAdapterRegistry()
    with pytest.raises(ValueError,match="registration_disabled"):
        disabled.register(adapter,acceptance_path,intake_path)
    assert adapter.lookup_attempts==0 and adapter.readback_attempts==0

def test_registration_requires_configured_exact_acceptance_pin(tmp_path):
    _,_,_,adapter,_,_,_,_,_,intake_path,acceptance_path,_=_registration_fixture(tmp_path)
    audit_path=tmp_path/"pin-required.jsonl"
    with pytest.raises(ValueError,match="acceptance_pin_required"):
        ProviderAdapterRegistry(enabled=True,audit_log_path=audit_path,actor_id="operator",configuration_id="test").register(adapter,acceptance_path,intake_path)
    wrong_pin=ProviderAdapterRegistry(enabled=True,acceptance_sha256="0"*64,audit_log_path=audit_path,
      actor_id="operator",configuration_id="test")
    with pytest.raises(ValueError,match="acceptance_pin_mismatch"):
        wrong_pin.register(adapter,acceptance_path,intake_path)

def test_pinned_registration_and_observation_keep_production_gates_closed(tmp_path):
    now,intake,receipt,adapter,ledger,checkpoint_path,checkpoint_public,checkpoint_pin,provider_public,intake_path,acceptance_path,registry=_registration_fixture(tmp_path)
    registration=registry.register(adapter,acceptance_path,intake_path)
    assert registration["adapter_registered"] is True
    assert registration["provider_adapter_acceptance_sha256"]==hashlib.sha256(acceptance_path.read_bytes()).hexdigest()
    assert registration["provider_native_identity_verified"] is False
    assert registration["external_retention_verified"] is False
    assert registration["audit_retention_gate_satisfied"] is False
    assert registration["production_access_granted"] is False and registration["deployment_triggered"] is False
    report=registry.observe(intake["provider"]["provider_id"],checkpoint_path,ledger,checkpoint_public,checkpoint_pin,provider_public,now=now)
    assert report["observation_complete"] is True and report["adapter_registered"] is True
    assert report["adapter_claims_synthetic_evidence"] is True
    assert report["provider_identity_independently_verified"] is False
    assert report["external_retention_verified"] is False and report["audit_retention_gate_satisfied"] is False
    assert report["production_access_granted"] is False and report["deployment_triggered"] is False
    audit_path=registry._audit_log_path
    audit=verify_provider_adapter_audit_log(audit_path)
    assert audit["valid_chain"] is True and audit["event_count"]==3
    assert audit["administrator_resistant"] is False and audit["external_durability_verified"] is False
    entries=[json.loads(line) for line in audit_path.read_text().splitlines()]
    assert [(entry["action"],entry["outcome"]) for entry in entries]==[
      ("registration","accepted"),("observation_started","started"),("observation_complete","complete")]
    assert all(entry["actor_id_claim"]=="synthetic-test-operator" for entry in entries)
    assert all(entry["acceptance_sha256"]==registry._acceptance_pin for entry in entries)
    assert entries[-1]["source_artifact_sha256"]==report["checkpoint_artifact_sha256"]
    assert audit_path.stat().st_mode&0o777==0o600
    assert audit_path.parent.stat().st_mode&0o777==0o700

def test_registry_observes_feedback_anchor_with_pinned_provider_receipt_and_exact_readback(tmp_path):
    now,intake,_receipt,_adapter,_ledger,_checkpoint,_checkpoint_public,_checkpoint_pin,provider_public,intake_path,acceptance_path,registry=_registration_fixture(tmp_path)
    provider_private_path,provider_public,provider_pin=_keys(tmp_path/"anchor-provider")
    provider_key=serialization.load_pem_private_key(provider_private_path.read_bytes(),password=None)
    intake["receipt_contract"]["signer_key_sha256"]=provider_pin
    intake_path.write_text(json.dumps(intake))
    acceptance=_completed_acceptance(intake)
    acceptance_path.write_text(json.dumps(acceptance))
    registry=ProviderAdapterRegistry(enabled=True,acceptance_sha256=hashlib.sha256(acceptance_path.read_bytes()).hexdigest(),
      audit_log_path=registry._audit_log_path,actor_id="synthetic-test-operator",configuration_id="fixture-registry-v1")
    custodian_private,custodian_public,custodian_pin=_keys(tmp_path/"anchor-custodian")
    anchor=create_anchor(_proof(),"synthetic-feedback-custodian",custodian_private,sequence=1,now=now)
    anchor_raw=(json.dumps(anchor,sort_keys=True,separators=(",",":"))+"\n").encode()
    anchor_path=tmp_path/"feedback-anchor.json"; anchor_path.write_bytes(anchor_raw)
    observation={"schema":"aetherstack.external-audit-provider-readback-observation/1",
      "provider_id":intake["provider"]["provider_id"],
      "external_receipt_id":intake["retention"]["external_receipt_id"],
      "object_identity":intake["retrieval"]["object_identity_reference"],
      "checkpoint_sha256":anchor["anchor_sha256"],
      "stored_artifact_sha256":hashlib.sha256(anchor_raw).hexdigest(),
      "retention_until":(now+timedelta(days=45)).isoformat().replace("+00:00","Z"),
      "observed_at":(now-timedelta(seconds=1)).isoformat().replace("+00:00","Z"),
      "retrieval_reference":"readback://synthetic/feedback-anchor"}
    receipt=_seal_receipt(observation,provider_key)
    adapter=SyntheticRetentionProvider(receipt["provider_id"],receipt["external_receipt_id"],
        receipt["object_identity"],receipt,anchor_raw)
    registry.register(adapter,acceptance_path,intake_path)
    report=registry.observe_feedback_anchor(intake["provider"]["provider_id"],anchor_path,
      custodian_public,custodian_pin,anchor["anchor_sha256"],provider_public,now=now)
    assert report["feedback_audit_anchor_verified"] is True
    assert report["anchor_sequence"]==1 and report["anchor_history_continuity_checked"] is True
    assert report["readback_bytes_match"] is True and report["provider_receipt_signature_verified"] is True
    assert report["adapter_claims_synthetic_evidence"] is True
    assert report["provider_transport_identity_verified"] is False
    assert report["external_retention_verified"] is False
    assert report["audit_retention_gate_satisfied"] is False
    assert report["production_access_granted"] is False and report["deployment_triggered"] is False
    entries=[json.loads(line) for line in registry._audit_log_path.read_text().splitlines()]
    assert entries[-1]["source_artifact_sha256"]==hashlib.sha256(anchor_raw).hexdigest()
    with pytest.raises(ValueError,match="latest_pin_mismatch"):
        registry.observe_feedback_anchor(intake["provider"]["provider_id"],anchor_path,
          custodian_public,custodian_pin,"0"*64,provider_public,now=now)
    assert adapter.lookup_attempts==1 and adapter.readback_attempts==1

def test_registry_rejects_provider_and_intake_substitution_before_adapter_io(tmp_path):
    now,intake,receipt,adapter,ledger,checkpoint_path,checkpoint_public,checkpoint_pin,provider_public,intake_path,acceptance_path,registry=_registration_fixture(tmp_path)
    with pytest.raises(ValueError,match="does_not_match_reviewed_acceptance"):
        substitute=SyntheticRetentionProvider("other-provider",receipt["external_receipt_id"],receipt["object_identity"],receipt,b"x")
        registry.register(substitute,acceptance_path,intake_path)
    registry.register(adapter,acceptance_path,intake_path)
    changed=dict(intake); changed["provider"]={**intake["provider"],"provider_id":"substituted-provider"}
    intake_path.write_text(json.dumps(changed))
    with pytest.raises(ValueError,match="acceptance_incomplete|pin_mismatch"):
        registry.observe(intake["provider"]["provider_id"],checkpoint_path,ledger,checkpoint_public,checkpoint_pin,provider_public,now=now)
    assert adapter.lookup_attempts==0 and adapter.readback_attempts==0

def test_acceptance_bytes_must_remain_pinned_after_registration(tmp_path):
    _,_,_,adapter,_,_,_,_,_,intake_path,acceptance_path,registry=_registration_fixture(tmp_path)
    registry.register(adapter,acceptance_path,intake_path)
    acceptance_path.write_bytes(acceptance_path.read_bytes()+b" ")
    with pytest.raises(ValueError,match="acceptance_pin_mismatch"):
        registry.observe(adapter.provider_id,tmp_path/"checkpoint",tmp_path/"ledger",tmp_path/"key","0"*64,tmp_path/"provider-key")
    assert adapter.lookup_attempts==0 and adapter.readback_attempts==0

def test_adapter_cannot_open_gate_by_claiming_live_evidence(tmp_path):
    now,intake,receipt,adapter,ledger,checkpoint_path,checkpoint_public,checkpoint_pin,provider_public,intake_path,acceptance_path,registry=_registration_fixture(tmp_path)
    adapter.synthetic_evidence=False
    registry.register(adapter,acceptance_path,intake_path)
    report=registry.observe(intake["provider"]["provider_id"],checkpoint_path,ledger,checkpoint_public,checkpoint_pin,provider_public,now=now)
    assert report["adapter_claims_synthetic_evidence"] is False
    assert report["provider_identity_independently_verified"] is False
    assert report["provider_native_identity_verified"] is False
    assert report["external_retention_verified"] is False
    assert report["audit_retention_gate_satisfied"] is False
    assert report["production_access_granted"] is False and report["deployment_triggered"] is False

def test_registry_rejects_unknown_provider_without_adapter_calls(tmp_path):
    _,_,_,adapter,_,_,_,_,_,_,_,registry=_registration_fixture(tmp_path)
    with pytest.raises(ValueError,match="not_registered"):
        registry.observe("unknown",tmp_path/"checkpoint",tmp_path/"ledger",tmp_path/"key","0"*64,tmp_path/"provider-key")
    assert adapter.lookup_attempts==0 and adapter.readback_attempts==0

def test_failed_observation_is_recorded_without_provider_error_text(tmp_path):
    _,intake,_,adapter,ledger,checkpoint_path,checkpoint_public,checkpoint_pin,provider_public,intake_path,acceptance_path,registry=_registration_fixture(tmp_path)
    registry.register(adapter,acceptance_path,intake_path)
    adapter.readback_error="timeout"
    with pytest.raises(ValueError,match="provider_readback_timeout"):
        registry.observe(intake["provider"]["provider_id"],checkpoint_path,ledger,checkpoint_public,checkpoint_pin,provider_public)
    audit_path=registry._audit_log_path
    assert verify_provider_adapter_audit_log(audit_path)["event_count"]==3
    events=[json.loads(line) for line in audit_path.read_text().splitlines()]
    assert events[-2]["action"]=="observation_started" and events[-2]["outcome"]=="started"
    assert events[-1]["action"]=="observation_failed" and events[-1]["outcome"]=="failed"
    assert "timeout" not in audit_path.read_text()

def test_tampered_local_audit_chain_blocks_calls_and_verification(tmp_path):
    _,intake,_,adapter,ledger,checkpoint_path,checkpoint_public,checkpoint_pin,provider_public,intake_path,acceptance_path,registry=_registration_fixture(tmp_path)
    registry.register(adapter,acceptance_path,intake_path)
    audit_path=registry._audit_log_path
    lines=audit_path.read_text().splitlines(); item=json.loads(lines[0]); item["outcome"]="rejected"
    lines[0]=json.dumps(item,sort_keys=True,separators=(",",":")); audit_path.write_text("\n".join(lines)+"\n")
    with pytest.raises(ValueError,match="audit_chain_invalid"):
        verify_provider_adapter_audit_log(audit_path)
    with pytest.raises(ValueError,match="audit_chain_invalid"):
        registry.observe(intake["provider"]["provider_id"],checkpoint_path,ledger,checkpoint_public,checkpoint_pin,provider_public)
    assert adapter.lookup_attempts==0 and adapter.readback_attempts==0
