#!/usr/bin/env python3
"""Exercise signed provider-audit export and retention CLIs using synthetic fixtures."""
from __future__ import annotations
import base64, hashlib, json, os, subprocess, sys, tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_registry_checkpoint import canonical_digest
from scripts.check_external_audit_provider_intake import evaluate_intake
from services.audit_retention.provider_adapter import RECEIPT_DOMAIN
from services.audit_retention.provider_adapter_audit_log import append_provider_adapter_audit_event

def _key(directory:Path,name:str):
    key=Ed25519PrivateKey.generate(); private=directory/(name+"-private.pem"); public=directory/(name+"-public.pem")
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()))
    public.write_bytes(key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
    os.chmod(private,0o600); os.chmod(public,0o600)
    return key,private,public,hashlib.sha256(public.read_bytes()).hexdigest()

def _write(path:Path,value:dict):
    path.write_text(json.dumps(value,sort_keys=True,indent=2)+"\n"); os.chmod(path,0o600); return path

def _run(*args:object,expected:int=0)->dict:
    result=subprocess.run([sys.executable,*map(str,args)],cwd=ROOT,capture_output=True,text=True,timeout=30)
    if result.returncode!=expected: raise RuntimeError("provider_audit_smoke_command_failed")
    try: return json.loads(result.stdout)
    except Exception: raise RuntimeError("provider_audit_smoke_output_invalid") from None

def _intake(now:datetime,provider_pin:str)->dict:
    value=json.loads((ROOT/"vision/templates/external-audit-provider-intake-v1.json").read_text(encoding="utf-8"))
    value.update({"intake_id":"synthetic-provider-audit-smoke","status":"operator_reviewed"})
    value["provider"].update({"provider_id":"synthetic-store","account_reference":"synthetic/audit",
      "service_endpoint":"https://audit.vendor.test/v2","api_version":"v2","documentation_reference":"docs://synthetic/audit/v2"})
    value["authentication"].update({"mode":"workload_identity","identity_owner":"Synthetic Identity Owner",
      "credential_reference":"workload-identity://synthetic/audit-reader"})
    value["receipt_contract"].update({"format_reference":"schema://synthetic/retention-receipt/v1","signature_algorithm":"Ed25519",
      "signer_key_sha256":provider_pin,"trust_source_reference":"audit://synthetic/provider-signers",
      "provider_receipt_reference":"audit://synthetic/receipt-1"})
    value["retrieval"].update({"method":"authenticated_api","object_identity_reference":"object://synthetic/audit-export/1",
      "independent_readback_method":"second exact GET","readback_evidence_reference":"evidence://synthetic/readback/1"})
    value["retention"].update({"minimum_days":30,"deletion_protection":"compliance_lock",
      "legal_hold_behavior":"synthetic hold pauses expiry","policy_reference":"policy://synthetic/retention",
      "external_receipt_id":"synthetic-receipt-1"})
    value["recovery"].update({"owner":"Synthetic Recovery Owner","runbook_reference":"runbook://synthetic/recovery",
      "last_drill_at":(now-timedelta(days=1)).isoformat().replace("+00:00","Z"),"rpo_seconds":3600,"rto_seconds":14400,
      "drill_receipt_reference":"evidence://synthetic/recovery-drill"})
    value["owners"].update({"service_owner":"Synthetic Service Owner","audit_custodian":"Synthetic Audit Custodian",
      "security_reviewer":"Synthetic Security Reviewer","identity_owner":"Synthetic Identity Owner",
      "recovery_owner":"Synthetic Recovery Owner"})
    value["review"].update({"selected_at":(now-timedelta(hours=1)).isoformat().replace("+00:00","Z"),
      "decision_reference":"decision://synthetic/provider-selection","reviewer_ids":["Synthetic Security Reviewer","Synthetic Identity Owner"]})
    return value

def _seal_provider_receipt(value:dict,key:Ed25519PrivateKey)->dict:
    receipt={**value,"receipt_sha256":canonical_digest(value)}
    public_der=key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    receipt["signature"]={"schema":"aetherstack.external-audit-provider-retention-signature/1","algorithm":"Ed25519",
      "key_id":hashlib.sha256(public_der).hexdigest(),
      "signature_base64":base64.b64encode(key.sign(RECEIPT_DOMAIN+receipt["receipt_sha256"].encode())).decode()}
    return receipt

def run_smoke()->dict:
    with tempfile.TemporaryDirectory(prefix="aetherstack-provider-audit-smoke-") as temp:
        root=Path(temp); now=datetime.now(timezone.utc); audit_log=root/"private"/"provider-adapter.jsonl"
        _,checkpoint_private,checkpoint_public,checkpoint_pin=_key(root,"checkpoint")
        append_provider_adapter_audit_event(audit_log,actor_id="synthetic-smoke-operator",configuration_id="synthetic-smoke-v1",
          action="registration",outcome="accepted",provider_id="synthetic-store",acceptance_sha256="a"*64,
          intake_sha256="b"*64,adapter_version="synthetic-retention-provider/1")
        export_path=root/"provider-audit-export.zip"
        created=_run(ROOT/"scripts/provider_adapter_audit_checkpoint.py","export","--audit-log",audit_log,
          "--custodian-id","Synthetic Checkpoint Custodian","--private-key",checkpoint_private,"--output",export_path)
        if created.get("ok") is not True: raise RuntimeError("provider_audit_export_creation_failed")
        checked=_run(ROOT/"scripts/provider_adapter_audit_checkpoint.py","verify",export_path,
          "--public-key",checkpoint_public,"--public-key-sha256",checkpoint_pin)
        if checked.get("valid_checkpoint") is not True or checked.get("audit_retention_gate_satisfied") is not False:
            raise RuntimeError("provider_audit_export_verification_failed")
        checkpoint_path=root/"checkpoint.json"
        extracted=_run(ROOT/"scripts/provider_adapter_audit_checkpoint.py","extract-checkpoint",export_path,
          "--public-key",checkpoint_public,"--public-key-sha256",checkpoint_pin,"--output",checkpoint_path)
        if extracted.get("checkpoint_extracted") is not True: raise RuntimeError("provider_audit_checkpoint_extraction_failed")
        recovered_log=root/"recovered"/"provider-adapter.jsonl"
        restored=_run(ROOT/"scripts/provider_adapter_audit_checkpoint.py","restore-log",export_path,
          "--public-key",checkpoint_public,"--public-key-sha256",checkpoint_pin,"--output",recovered_log)
        if (restored.get("recovery_log_created") is not True or restored.get("restored_event_count")!=1
                or restored.get("external_durability_verified") is not False):
            raise RuntimeError("provider_audit_log_recovery_failed")
        recovered_check=_run(ROOT/"scripts/verify_provider_adapter_audit_log.py",recovered_log)
        if recovered_check.get("valid_chain") is not True or recovered_check.get("event_count")!=1:
            raise RuntimeError("provider_audit_recovered_log_chain_invalid")

        provider_key,_,provider_public,provider_pin=_key(root,"provider")
        intake=_intake(now,provider_pin)
        if evaluate_intake(json.dumps(intake).encode())["intake_complete"] is not True:
            raise RuntimeError("synthetic_provider_intake_invalid")
        expiry=now+timedelta(days=45); observed=now-timedelta(seconds=1)
        body={"schema":"aetherstack.external-audit-provider-readback-observation/1","provider_id":"synthetic-store",
          "external_receipt_id":"synthetic-receipt-1","object_identity":"object://synthetic/audit-export/1",
          "checkpoint_sha256":created["checkpoint_sha256"],"stored_artifact_sha256":hashlib.sha256(export_path.read_bytes()).hexdigest(),
          "retention_until":expiry.isoformat().replace("+00:00","Z"),"observed_at":observed.isoformat().replace("+00:00","Z"),
          "retrieval_reference":"readback://synthetic/audit-export/1"}
        receipt=_seal_provider_receipt(body,provider_key); receipt_path=_write(root/"provider-receipt.json",receipt)
        observation_path=_write(root/"provider-observation.json",receipt)
        _,attestor_private,attestor_public,attestor_pin=_key(root,"attestor")
        attestation_path=root/"retention-attestation.json"
        common=["--checkpoint",checkpoint_path,"--retrieved-checkpoint",export_path,
          "--provider-receipt-evidence",receipt_path,"--provider-observation",observation_path,
          "--checkpoint-public-key",checkpoint_public,"--checkpoint-public-key-sha256",checkpoint_pin,
          "--provider-public-key",provider_public,"--provider-public-key-sha256",provider_pin]
        attest=_run(ROOT/"scripts/external_audit_retention.py","attest",*common,"--provider-id","synthetic-store",
          "--external-receipt-id","synthetic-receipt-1","--custodian-id","Synthetic Retention Custodian",
          "--retrieval-reference",body["retrieval_reference"],"--retrieved-at",body["observed_at"],
          "--retention-until",body["retention_until"],"--private-key",attestor_private,"--output",attestation_path)
        if attest.get("ok") is not True: raise RuntimeError("provider_audit_retention_attestation_failed")
        verified=_run(ROOT/"scripts/external_audit_retention.py","verify",attestation_path,*common,
          "--attestor-public-key",attestor_public,"--attestor-public-key-sha256",attestor_pin)
        if (verified.get("valid_retention_attestation") is not True or verified.get("provider_audit_export_verified") is not True
                or verified.get("retrieved_artifact_bytes_match") is not True
                or verified.get("provider_retention_independently_verified") is not False):
            raise RuntimeError("provider_audit_retention_verification_failed")

        incomplete=dict(receipt); incomplete.pop("signature"); incomplete_path=_write(root/"incomplete-observation.json",incomplete)
        rejected=_run(ROOT/"scripts/external_audit_retention.py","attest","--checkpoint",checkpoint_path,
          "--retrieved-checkpoint",export_path,"--provider-receipt-evidence",receipt_path,"--provider-observation",incomplete_path,
          "--checkpoint-public-key",checkpoint_public,"--checkpoint-public-key-sha256",checkpoint_pin,
          "--provider-public-key",provider_public,"--provider-public-key-sha256",provider_pin,
          "--provider-id","synthetic-store","--external-receipt-id","synthetic-receipt-1",
          "--custodian-id","Synthetic Retention Custodian","--retrieval-reference",body["retrieval_reference"],
          "--retrieved-at",body["observed_at"],"--retention-until",body["retention_until"],
          "--private-key",attestor_private,"--output",root/"must-not-exist.json",expected=2)
        if (rejected.get("ok") is not False or rejected.get("external_release_authorized") is not False
                or rejected.get("deployment_triggered") is not False or (root/"must-not-exist.json").exists()):
            raise RuntimeError("incomplete_provider_evidence_did_not_fail_closed")
        return {"ok":True,"export_created":True,"export_verified":True,"checkpoint_extracted":True,
          "checkpointed_log_recovered":True,"recovered_log_chain_verified":True,
          "later_uncheckpointed_events_recovered":False,"external_durability_verified":False,
          "retention_attested":True,"retention_attestation_verified":True,"incomplete_provider_evidence_rejected":True,
          "provider_retention_independently_verified":False,"audit_retention_gate_satisfied":False,
          "production_access_granted":False,"deployment_triggered":False,"live_provider_used":False}

if __name__=="__main__":
    try: print(json.dumps(run_smoke(),sort_keys=True))
    except Exception: print(json.dumps({"ok":False,"error":"provider_audit_retention_smoke_failed","production_access_granted":False},sort_keys=True)); raise SystemExit(2)
