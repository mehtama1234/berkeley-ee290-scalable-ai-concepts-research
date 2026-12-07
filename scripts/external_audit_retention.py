#!/usr/bin/env python3
"""Create and verify provider-neutral, custodian-signed audit retention attestations."""
from __future__ import annotations
import argparse, base64, hashlib, json, secrets, sys
from datetime import datetime, timezone
from pathlib import Path
from jsonschema import Draft202012Validator
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_registry_checkpoint import canonical_digest, read_file, MAX_BYTES, MAX_KEY_BYTES
from scripts.verify_external_governance_receipt import verify_receipt
from services.common.strict_json import decode_unique_json
from services.audit_retention.provider_adapter import verify_provider_retention_receipt
from services.audit_retention.provider_adapter_checkpoint import (CHECKPOINT_SCHEMA_ID as PROVIDER_AUDIT_CHECKPOINT_SCHEMA,
    MAX_EXPORT_BYTES,verify_provider_adapter_audit_checkpoint_signature,verify_provider_adapter_audit_export_bytes)
from scripts.decision_feedback_audit_anchor import SCHEMA_ID as FEEDBACK_AUDIT_ANCHOR_SCHEMA, verify_anchor_signature

ATTESTATION_SCHEMA=ROOT/"vision/schemas/external-audit-retention-attestation-v1.schema.json"
CHECKPOINT_SCHEMA=ROOT/"vision/schemas/signer-rotation-intent-ledger-checkpoint-v1.schema.json"
OBSERVATION_SCHEMA=ROOT/"vision/schemas/external-audit-provider-readback-observation-v1.schema.json"
CHECKPOINT_DOMAIN=b"aetherstack-signer-rotation-intent-ledger-checkpoint-v1\0"
ATTESTATION_DOMAIN=b"aetherstack-external-audit-retention-attestation-v1\0"

def _checkpoint_digest(checkpoint):
    return checkpoint["anchor_sha256"] if checkpoint.get("schema")==FEEDBACK_AUDIT_ANCHOR_SCHEMA else checkpoint["checkpoint_sha256"]

def _schema(path):
    value=decode_unique_json(path.read_text(encoding="utf-8")); Draft202012Validator.check_schema(value); return value
def _time(value):
    try: result=datetime.fromisoformat(value.replace("Z","+00:00"))
    except (AttributeError,ValueError): raise ValueError("retention_timestamp_invalid") from None
    if result.utcoffset() is None: raise ValueError("retention_timestamp_requires_timezone")
    return result.astimezone(timezone.utc)
def _read_json(path):
    raw=read_file(path,MAX_BYTES); value=decode_unique_json(raw.decode("utf-8"))
    if not isinstance(value,dict): raise ValueError("retention_input_must_be_object")
    return raw,value
def _validate_provider_observation(path:Path,checkpoint:dict,checkpoint_raw:bytes,provider_id:str,receipt_id:str,
                                  retrieval_reference:str,retrieved_at:str,retention_until:str,
                                  provider_public_key_path:Path,provider_public_key_sha256:str,
                                  expected_stored_artifact_sha256:str)->tuple[bytes,dict,str]:
    raw,value=_read_json(path)
    value,provider_key_id=verify_provider_retention_receipt(raw,provider_public_key_path,provider_public_key_sha256)
    if (value["provider_id"]!=provider_id or value["external_receipt_id"]!=receipt_id
            or value["checkpoint_sha256"]!=_checkpoint_digest(checkpoint)
            or value["stored_artifact_sha256"]!=expected_stored_artifact_sha256
            or value["retrieval_reference"]!=retrieval_reference):
        raise ValueError("provider_observation_does_not_match_retention_claim")
    if _time(value["observed_at"])!=_time(retrieved_at) or _time(value["retention_until"])!=_time(retention_until):
        raise ValueError("provider_observation_timestamp_or_retention_mismatch")
    return raw,value,provider_key_id
def _verify_checkpoint_signature(checkpoint_path:Path,public_key_path:Path,expected_public_key_sha256:str):
    raw,checkpoint=_read_json(checkpoint_path)
    if checkpoint.get("schema")==PROVIDER_AUDIT_CHECKPOINT_SCHEMA:
        checkpoint,key_id=verify_provider_adapter_audit_checkpoint_signature(raw,public_key_path,expected_public_key_sha256)
        return raw,checkpoint,key_id
    if checkpoint.get("schema")==FEEDBACK_AUDIT_ANCHOR_SCHEMA:
        verify_anchor_signature(checkpoint,public_key_path,expected_public_key_sha256,
          expected_anchor_sha256=checkpoint["anchor_sha256"])
        return raw,checkpoint,checkpoint["signature"]["key_id"]
    Draft202012Validator(_schema(CHECKPOINT_SCHEMA)).validate(checkpoint)
    if canonical_digest({k:v for k,v in checkpoint.items() if k not in {"checkpoint_sha256","signature"}})!=checkpoint["checkpoint_sha256"]:
        raise ValueError("ledger_checkpoint_digest_mismatch")
    public_raw=read_file(public_key_path,MAX_KEY_BYTES)
    if hashlib.sha256(public_raw).hexdigest()!=expected_public_key_sha256: raise ValueError("checkpoint_public_key_pin_mismatch")
    public=serialization.load_pem_public_key(public_raw)
    if not isinstance(public,Ed25519PublicKey): raise ValueError("checkpoint_requires_ed25519_public_key")
    der=public.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id=hashlib.sha256(der).hexdigest()
    if key_id!=checkpoint["signature"]["key_id"]: raise ValueError("ledger_checkpoint_signer_key_mismatch")
    try: public.verify(base64.b64decode(checkpoint["signature"]["signature_base64"],validate=True),CHECKPOINT_DOMAIN+checkpoint["checkpoint_sha256"].encode())
    except (InvalidSignature,ValueError): raise ValueError("ledger_checkpoint_signature_invalid") from None
    return raw,checkpoint,key_id

def _verify_retrieved_artifact(checkpoint:dict,checkpoint_raw:bytes,retrieved_raw:bytes,
        checkpoint_public_key_path:Path,checkpoint_public_key_sha256:str)->tuple[str,bool]:
    if checkpoint.get("schema")==PROVIDER_AUDIT_CHECKPOINT_SCHEMA:
        exported=verify_provider_adapter_audit_export_bytes(retrieved_raw,checkpoint_public_key_path,checkpoint_public_key_sha256)
        if (exported["checkpoint_sha256"]!=checkpoint["checkpoint_sha256"]
                or exported["checkpoint_artifact_sha256"]!=hashlib.sha256(checkpoint_raw).hexdigest()):
            raise ValueError("provider_audit_export_checkpoint_binding_mismatch")
        return hashlib.sha256(retrieved_raw).hexdigest(),False
    if checkpoint.get("schema")==FEEDBACK_AUDIT_ANCHOR_SCHEMA:
        if retrieved_raw!=checkpoint_raw: raise ValueError("feedback_audit_anchor_readback_bytes_mismatch")
        return hashlib.sha256(checkpoint_raw).hexdigest(),True
    if retrieved_raw!=checkpoint_raw: raise ValueError("retrieved_checkpoint_bytes_mismatch")
    return hashlib.sha256(checkpoint_raw).hexdigest(),True
def create_retention_attestation(checkpoint_path:Path,retrieved_checkpoint_path:Path,provider_receipt_evidence_path:Path,provider_observation_path:Path,
        checkpoint_public_key_path:Path,checkpoint_public_key_sha256:str,provider_public_key_path:Path,provider_public_key_sha256:str,provider_id:str,external_receipt_id:str,
        custodian_id:str,retrieval_reference:str,retrieved_at:str,retention_until:str,private_key_path:Path,*,now=None):
    instant=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    checkpoint_raw,checkpoint,checkpoint_key_id=_verify_checkpoint_signature(checkpoint_path,checkpoint_public_key_path,checkpoint_public_key_sha256)
    retrieved_raw=read_file(retrieved_checkpoint_path,MAX_EXPORT_BYTES if checkpoint.get("schema")==PROVIDER_AUDIT_CHECKPOINT_SCHEMA else MAX_BYTES)
    expected_stored_artifact_sha256,retrieved_checkpoint_bytes_match=_verify_retrieved_artifact(checkpoint,checkpoint_raw,retrieved_raw,
      checkpoint_public_key_path,checkpoint_public_key_sha256)
    proof_raw=read_file(provider_receipt_evidence_path,MAX_BYTES)
    provider=provider_id.strip(); receipt_id=external_receipt_id.strip(); custodian=custodian_id.strip(); reference=retrieval_reference.strip()
    if not all((provider,receipt_id,custodian,reference)): raise ValueError("retention_receipt_identity_fields_required")
    retrieved=_time(retrieved_at); retention=_time(retention_until)
    if retrieved>instant or retention<=instant or retention<=retrieved: raise ValueError("retention_window_or_retrieval_time_invalid")
    observation_raw,_,provider_key_id=_validate_provider_observation(provider_observation_path,checkpoint,checkpoint_raw,provider,receipt_id,reference,
      retrieved.isoformat().replace("+00:00","Z"),retention.isoformat().replace("+00:00","Z"),provider_public_key_path,provider_public_key_sha256,
      expected_stored_artifact_sha256)
    key=serialization.load_pem_private_key(read_file(private_key_path,MAX_KEY_BYTES),password=None)
    if not isinstance(key,Ed25519PrivateKey): raise ValueError("retention_attestation_requires_ed25519_private_key")
    der=key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id=hashlib.sha256(der).hexdigest()
    if key_id==checkpoint_key_id: raise ValueError("retention_custodian_key_must_be_distinct_from_checkpoint_signer")
    value={"schema":"aetherstack.external-audit-retention-attestation/1","attestation_id":secrets.token_urlsafe(24),
      "provider_id":provider,"external_receipt_id":receipt_id,"custodian_id":custodian,
      "recorded_at":instant.isoformat().replace("+00:00","Z"),"retrieved_at":retrieved.isoformat().replace("+00:00","Z"),
      "retention_until":retention.isoformat().replace("+00:00","Z"),"checkpoint_sha256":_checkpoint_digest(checkpoint),
      "checkpoint_artifact_sha256":hashlib.sha256(checkpoint_raw).hexdigest(),
      "retrieved_artifact_sha256":hashlib.sha256(retrieved_raw).hexdigest(),
      "provider_receipt_evidence_sha256":hashlib.sha256(proof_raw).hexdigest(),
      "provider_observation_sha256":hashlib.sha256(observation_raw).hexdigest(),"provider_signer_key_id":provider_key_id,
      "object_identity":decode_unique_json(observation_raw.decode("utf-8"))["object_identity"],"retrieval_reference":reference}
    value["attestation_sha256"]=canonical_digest(value)
    signature=key.sign(ATTESTATION_DOMAIN+value["attestation_sha256"].encode())
    value["signature"]={"schema":"aetherstack.external-audit-retention-attestation-signature/1","algorithm":"Ed25519",
      "key_id":key_id,"signature_base64":base64.b64encode(signature).decode()}
    Draft202012Validator(_schema(ATTESTATION_SCHEMA)).validate(value)
    return value
def verify_retention_attestation(attestation_path:Path,checkpoint_path:Path,retrieved_checkpoint_path:Path,
        provider_receipt_evidence_path:Path,provider_observation_path:Path,checkpoint_public_key_path:Path,checkpoint_public_key_sha256:str,
        provider_public_key_path:Path,provider_public_key_sha256:str,
        attestor_public_key_path:Path,attestor_public_key_sha256:str,*,custody_receipt_path:Path|None=None,
        custody_signature_path:Path|None=None,custody_signer_public_key_path:Path|None=None,
        custody_trust_manifest_path:Path|None=None,custody_trust_manifest_sha256:str|None=None,now=None):
    custody_inputs=(custody_receipt_path,custody_signature_path,custody_signer_public_key_path,custody_trust_manifest_path,custody_trust_manifest_sha256)
    if any(custody_inputs) and not all(custody_inputs): raise ValueError("custodian_key_custody_inputs_must_be_supplied_together")
    _,attestation=_read_json(attestation_path); Draft202012Validator(_schema(ATTESTATION_SCHEMA)).validate(attestation)
    if canonical_digest({k:v for k,v in attestation.items() if k not in {"attestation_sha256","signature"}})!=attestation["attestation_sha256"]:
        raise ValueError("retention_attestation_digest_mismatch")
    checkpoint_raw,checkpoint,checkpoint_key_id=_verify_checkpoint_signature(checkpoint_path,checkpoint_public_key_path,checkpoint_public_key_sha256)
    retrieved_raw=read_file(retrieved_checkpoint_path,MAX_EXPORT_BYTES if checkpoint.get("schema")==PROVIDER_AUDIT_CHECKPOINT_SCHEMA else MAX_BYTES)
    expected_stored_artifact_sha256,retrieved_checkpoint_bytes_match=_verify_retrieved_artifact(checkpoint,checkpoint_raw,retrieved_raw,
      checkpoint_public_key_path,checkpoint_public_key_sha256)
    proof_raw=read_file(provider_receipt_evidence_path,MAX_BYTES)
    observation_raw,observation,provider_key_id=_validate_provider_observation(provider_observation_path,checkpoint,checkpoint_raw,
      attestation["provider_id"],attestation["external_receipt_id"],attestation["retrieval_reference"],
      attestation["retrieved_at"],attestation["retention_until"],provider_public_key_path,provider_public_key_sha256,
      expected_stored_artifact_sha256)
    if (attestation["checkpoint_sha256"]!=_checkpoint_digest(checkpoint)
            or attestation["checkpoint_artifact_sha256"]!=hashlib.sha256(checkpoint_raw).hexdigest()
            or attestation["retrieved_artifact_sha256"]!=hashlib.sha256(retrieved_raw).hexdigest()
            or attestation["provider_receipt_evidence_sha256"]!=hashlib.sha256(proof_raw).hexdigest()
            or attestation["provider_observation_sha256"]!=hashlib.sha256(observation_raw).hexdigest()
            or attestation["provider_signer_key_id"]!=provider_key_id
            or attestation["object_identity"]!=observation["object_identity"]
            or expected_stored_artifact_sha256!=attestation["retrieved_artifact_sha256"]): raise ValueError("retention_attestation_source_binding_mismatch")
    public_raw=read_file(attestor_public_key_path,MAX_KEY_BYTES)
    if hashlib.sha256(public_raw).hexdigest()!=attestor_public_key_sha256: raise ValueError("retention_attestor_public_key_pin_mismatch")
    public=serialization.load_pem_public_key(public_raw)
    if not isinstance(public,Ed25519PublicKey): raise ValueError("retention_attestation_requires_ed25519_public_key")
    der=public.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id=hashlib.sha256(der).hexdigest()
    if key_id!=attestation["signature"]["key_id"]: raise ValueError("retention_attestor_key_id_mismatch")
    if key_id==checkpoint_key_id: raise ValueError("retention_custodian_key_must_be_distinct_from_checkpoint_signer")
    try: public.verify(base64.b64decode(attestation["signature"]["signature_base64"],validate=True),ATTESTATION_DOMAIN+attestation["attestation_sha256"].encode())
    except (InvalidSignature,ValueError): raise ValueError("retention_attestation_signature_invalid") from None
    instant=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    recorded=_time(attestation["recorded_at"]); retrieved=_time(attestation["retrieved_at"]); until=_time(attestation["retention_until"])
    if recorded>instant or retrieved>recorded or until<=retrieved: raise ValueError("retention_attestation_time_order_invalid")
    custody_verified=False; custody_owner=None; custody_receipt_id=None
    if all(custody_inputs):
        custody=verify_receipt(custody_receipt_path,custody_signature_path,custody_signer_public_key_path,
            custody_trust_manifest_path,custody_trust_manifest_sha256,subject_public_key_path=attestor_public_key_path)
        if custody.get("receipt_type")!="operator_key_custody_attestation" or custody.get("key_id")!=key_id:
            raise ValueError("custody_receipt_does_not_bind_retention_attestor_key")
        if custody.get("key_owner_id")!=attestation["custodian_id"]:
            raise ValueError("custody_receipt_owner_does_not_match_retention_custodian")
        custody_verified=True; custody_owner=custody["key_owner_id"]; custody_receipt_id=custody["receipt_id"]
    return {"valid_retention_attestation":True,"attestation_sha256":attestation["attestation_sha256"],
      "provider_id_claim":attestation["provider_id"],"external_receipt_id":attestation["external_receipt_id"],
      "custodian_id_claim":attestation["custodian_id"],"retention_until":attestation["retention_until"],
      "retention_window_current":until>instant,"checkpoint_sha256":_checkpoint_digest(checkpoint),
      "retrieved_checkpoint_bytes_match":retrieved_checkpoint_bytes_match,"retrieved_artifact_bytes_match":True,
      "provider_audit_export_verified":checkpoint.get("schema")==PROVIDER_AUDIT_CHECKPOINT_SCHEMA,
      "feedback_audit_anchor_verified":checkpoint.get("schema")==FEEDBACK_AUDIT_ANCHOR_SCHEMA,
      "provider_receipt_evidence_sha256":attestation["provider_receipt_evidence_sha256"],
      "provider_observation_sha256":attestation["provider_observation_sha256"],"object_identity":attestation["object_identity"],
      "provider_receipt_signature_verified":True,"provider_signer_key_id":provider_key_id,
      "custodian_statement_authenticated":True,"custodian_key_owner_independently_pinned":custody_verified,
      "custodian_key_owner_id_claim":custody_owner,"custodian_key_custody_receipt_id":custody_receipt_id,
      "provider_identity_independently_verified":False,
      "provider_retention_independently_verified":False,"external_release_authorized":False,
      "deployment_triggered":False,"production_access_granted":False}
def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest="command",required=True)
    c=sub.add_parser("attest"); c.add_argument("--checkpoint",required=True,type=Path); c.add_argument("--retrieved-checkpoint",required=True,type=Path); c.add_argument("--provider-receipt-evidence",required=True,type=Path); c.add_argument("--provider-observation",required=True,type=Path); c.add_argument("--checkpoint-public-key",required=True,type=Path); c.add_argument("--checkpoint-public-key-sha256",required=True); c.add_argument("--provider-public-key",required=True,type=Path); c.add_argument("--provider-public-key-sha256",required=True); c.add_argument("--provider-id",required=True); c.add_argument("--external-receipt-id",required=True); c.add_argument("--custodian-id",required=True); c.add_argument("--retrieval-reference",required=True); c.add_argument("--retrieved-at",required=True); c.add_argument("--retention-until",required=True); c.add_argument("--private-key",required=True,type=Path); c.add_argument("--output",required=True,type=Path)
    v=sub.add_parser("verify"); v.add_argument("attestation",type=Path); v.add_argument("--checkpoint",required=True,type=Path); v.add_argument("--retrieved-checkpoint",required=True,type=Path); v.add_argument("--provider-receipt-evidence",required=True,type=Path); v.add_argument("--provider-observation",required=True,type=Path); v.add_argument("--checkpoint-public-key",required=True,type=Path); v.add_argument("--checkpoint-public-key-sha256",required=True); v.add_argument("--provider-public-key",required=True,type=Path); v.add_argument("--provider-public-key-sha256",required=True); v.add_argument("--attestor-public-key",required=True,type=Path); v.add_argument("--attestor-public-key-sha256",required=True)
    for name in ("custody-receipt","custody-signature","custody-signer-public-key","custody-trust-manifest","custody-trust-manifest-sha256"):
        v.add_argument("--"+name,type=Path if name!="custody-trust-manifest-sha256" else str)
    a=p.parse_args()
    try:
        if a.command=="attest":
            from scripts.safe_artifact import atomic_create_artifact
            result=create_retention_attestation(a.checkpoint,a.retrieved_checkpoint,a.provider_receipt_evidence,a.provider_observation,a.checkpoint_public_key,a.checkpoint_public_key_sha256,a.provider_public_key,a.provider_public_key_sha256,a.provider_id,a.external_receipt_id,a.custodian_id,a.retrieval_reference,a.retrieved_at,a.retention_until,a.private_key)
            atomic_create_artifact(a.output,(json.dumps(result,sort_keys=True,indent=2)+"\n").encode(),mode=0o600)
            report={"created":True,"attestation_sha256":result["attestation_sha256"],"output":str(a.output),"provider_retention_independently_verified":False}
        else: report=verify_retention_attestation(a.attestation,a.checkpoint,a.retrieved_checkpoint,a.provider_receipt_evidence,a.provider_observation,a.checkpoint_public_key,a.checkpoint_public_key_sha256,a.provider_public_key,a.provider_public_key_sha256,a.attestor_public_key,a.attestor_public_key_sha256,
            custody_receipt_path=a.custody_receipt,custody_signature_path=a.custody_signature,custody_signer_public_key_path=a.custody_signer_public_key,
            custody_trust_manifest_path=a.custody_trust_manifest,custody_trust_manifest_sha256=a.custody_trust_manifest_sha256)
    except Exception as exc: print(json.dumps({"ok":False,"error":str(exc),"external_release_authorized":False,"deployment_triggered":False},sort_keys=True)); return 2
    print(json.dumps({"ok":True,**report},sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
