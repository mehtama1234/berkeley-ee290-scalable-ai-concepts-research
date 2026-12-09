#!/usr/bin/env python3
"""Create, sign, and verify accountable operator review evidence for a floor service."""
from __future__ import annotations
import argparse, base64, binascii, hashlib, json, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from jsonschema import Draft202012Validator
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_registry_checkpoint import MAX_BYTES, MAX_KEY_BYTES, MAX_TRUST_BYTES, canonical_digest, read_file
from scripts.safe_artifact import atomic_create_artifact
from scripts.verify_trial_readiness_export import verify_trust_manifest
from services.common.strict_json import decode_unique_json
KIND="operator_key_revocation_head_anchor_provider_review"
SCHEMA=ROOT/"vision/schemas/operator-key-revocation-head-anchor-provider-review-v1.schema.json"
SIG_SCHEMA=ROOT/"vision/schemas/external-governance-receipt-signature-v1.schema.json"
MAX_VALIDITY=90*86400
def _schema(p): return decode_unique_json(p.read_text())
def _time(v):
    d=datetime.fromisoformat(v.replace("Z","+00:00"))
    if d.tzinfo is None or d.utcoffset() is None: raise ValueError("provider_review_timezone_required")
    return d.astimezone(timezone.utc)
def create_review(floor_report:dict,*,review_id:str,reviewer_id:str,reviewer_role:str,provider_identity_reference:str,provider_identity_evidence_sha256:str,provider_identity_source_receipt_sha256:str,provider_identity_capture_attestation_sha256:str|None=None,persistence_evidence_reference:str,persistence_evidence_sha256:str,persistence_source_receipt_sha256:str,persistence_capture_attestation_sha256:str|None=None,anti_rollback_evidence_reference:str,anti_rollback_evidence_sha256:str,anti_rollback_source_receipt_sha256:str,anti_rollback_capture_attestation_sha256:str|None=None,recovery_drill_reference:str,recovery_drill_evidence_sha256:str,recovery_drill_source_receipt_sha256:str,recovery_drill_capture_attestation_sha256:str|None=None,trust_manifest_sha256:str,valid_for_seconds:int=30*86400,now:datetime|None=None)->dict:
    if floor_report.get("status")!="verified_signed_monotonic_floor_receipt" or floor_report.get("matches_checkpoint") is not True: raise ValueError("provider_review_requires_verified_floor_receipt")
    if type(valid_for_seconds)is not int or not 1<=valid_for_seconds<=MAX_VALIDITY: raise ValueError("provider_review_validity_invalid")
    instant=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    fields={"review_id":review_id,"reviewer_id":reviewer_id,"provider_identity_reference":provider_identity_reference,"provider_identity_evidence_sha256":provider_identity_evidence_sha256,"provider_identity_source_receipt_sha256":provider_identity_source_receipt_sha256,"provider_identity_capture_attestation_sha256":provider_identity_capture_attestation_sha256,"persistence_evidence_reference":persistence_evidence_reference,"persistence_evidence_sha256":persistence_evidence_sha256,"persistence_source_receipt_sha256":persistence_source_receipt_sha256,"persistence_capture_attestation_sha256":persistence_capture_attestation_sha256,"anti_rollback_evidence_reference":anti_rollback_evidence_reference,"anti_rollback_evidence_sha256":anti_rollback_evidence_sha256,"anti_rollback_source_receipt_sha256":anti_rollback_source_receipt_sha256,"anti_rollback_capture_attestation_sha256":anti_rollback_capture_attestation_sha256,"recovery_drill_reference":recovery_drill_reference,"recovery_drill_evidence_sha256":recovery_drill_evidence_sha256,"recovery_drill_source_receipt_sha256":recovery_drill_source_receipt_sha256,"recovery_drill_capture_attestation_sha256":recovery_drill_capture_attestation_sha256}
    digest_fields={k:v for k,v in fields.items() if k.endswith("sha256") and not k.endswith("capture_attestation_sha256")}
    if any(not isinstance(v,str) or len(v)!=64 or any(c not in "0123456789abcdef" for c in v) for v in digest_fields.values()): raise ValueError("provider_review_evidence_digest_invalid")
    capture_digests=[fields[k] for k in fields if k.endswith("capture_attestation_sha256")]
    if any(v is not None and (not isinstance(v,str) or len(v)!=64 or any(c not in "0123456789abcdef" for c in v)) for v in capture_digests): raise ValueError("provider_review_capture_attestation_digest_invalid")
    fields={k:(v.strip() if isinstance(v,str) else v) for k,v in fields.items()}
    if any(not v for k,v in fields.items() if not k.endswith("capture_attestation_sha256")): raise ValueError("provider_review_required_field_missing")
    value={"schema":"aetherstack.operator-key-revocation-head-anchor-provider-review/1",**fields,"floor_service_id":floor_report["service_id"],"floor_receipt_sha256":floor_report["receipt_sha256"],"reviewer_role":reviewer_role,"outage_behavior":"fail_closed","recovery_drill_result":"passed","reviewed_at":instant.isoformat().replace("+00:00","Z"),"valid_until":(instant+timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00","Z"),"signer_trust_manifest_sha256":trust_manifest_sha256}
    value["receipt_sha256"]=canonical_digest(value); Draft202012Validator(_schema(SCHEMA)).validate(value); return value
def sign_review(path:Path,private_key_path:Path)->dict:
    value=decode_unique_json(read_file(path,MAX_BYTES).decode()); Draft202012Validator(_schema(SCHEMA)).validate(value)
    if canonical_digest({k:v for k,v in value.items() if k!="receipt_sha256"})!=value["receipt_sha256"]: raise ValueError("provider_review_digest_invalid")
    key=serialization.load_pem_private_key(read_file(private_key_path,MAX_KEY_BYTES),password=None)
    if not isinstance(key,Ed25519PrivateKey): raise ValueError("provider_review_requires_ed25519")
    kid=hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    msg=f"aetherstack-external-governance-receipt-v1\0{KIND}\0{value['receipt_sha256']}".encode()
    return {"schema":"aetherstack.external-governance-receipt-signature/1","algorithm":"Ed25519","artifact_kind":KIND,"artifact_sha256":value["receipt_sha256"],"key_id":kid,"signature_base64":base64.b64encode(key.sign(msg)).decode()}
def verify_review(path:Path,signature_path:Path,public_key_path:Path,trust_path:Path,trust_sha256:str,floor_report:dict,*,now:datetime|None=None)->dict:
    value=decode_unique_json(read_file(path,MAX_BYTES).decode()); Draft202012Validator(_schema(SCHEMA)).validate(value)
    if canonical_digest({k:v for k,v in value.items() if k!="receipt_sha256"})!=value["receipt_sha256"] or value["signer_trust_manifest_sha256"]!=trust_sha256: raise ValueError("provider_review_digest_or_policy_pin_invalid")
    if (floor_report.get("status")!="verified_signed_monotonic_floor_receipt" or floor_report.get("matches_checkpoint") is not True
            or value["floor_service_id"]!=floor_report.get("service_id") or value["floor_receipt_sha256"]!=floor_report.get("receipt_sha256")):
        raise ValueError("provider_review_does_not_bind_verified_floor")
    pub=serialization.load_pem_public_key(read_file(public_key_path,MAX_KEY_BYTES))
    if not isinstance(pub,Ed25519PublicKey): raise ValueError("provider_review_requires_ed25519")
    kid=hashlib.sha256(pub.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    if kid==floor_report.get("signer_key_id"): raise ValueError("provider_review_requires_distinct_floor_signer")
    sig=decode_unique_json(read_file(signature_path,MAX_BYTES).decode()); Draft202012Validator(_schema(SIG_SCHEMA)).validate(sig)
    if sig["artifact_kind"]!=KIND or sig["artifact_sha256"]!=value["receipt_sha256"] or sig["key_id"]!=kid: raise ValueError("provider_review_signature_binding_invalid")
    try: pub.verify(base64.b64decode(sig["signature_base64"],validate=True),f"aetherstack-external-governance-receipt-v1\0{KIND}\0{value['receipt_sha256']}".encode())
    except (InvalidSignature,binascii.Error,ValueError): raise ValueError("provider_review_signature_invalid") from None
    trust=verify_trust_manifest(read_file(trust_path,MAX_TRUST_BYTES),expected_sha256=trust_sha256,key_id=kid,artifact_kind=KIND)
    if trust["owner"]!=value["reviewer_id"]: raise ValueError("provider_review_reviewer_policy_mismatch")
    instant=(now or datetime.now(timezone.utc)).astimezone(timezone.utc); reviewed,expires=_time(value["reviewed_at"]),_time(value["valid_until"])
    if reviewed>instant or expires<=instant or expires<=reviewed or (expires-reviewed).total_seconds()>MAX_VALIDITY: raise ValueError("provider_review_expired_or_invalid_window")
    return {"status":"verified_operator_provider_review_claim","receipt_sha256":value["receipt_sha256"],"reviewer_id":value["reviewer_id"],"reviewer_key_id":kid,"floor_service_id":value["floor_service_id"],"floor_receipt_sha256":value["floor_receipt_sha256"],"provider_identity_claim_reviewed":True,"persistence_claim_reviewed":True,"anti_rollback_claim_reviewed":True,"fail_closed_outage_claim_reviewed":True,"recovery_drill_claim_reviewed":True,"actual_provider_controls_independently_verified":False}
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest="command",required=True)
    c=sub.add_parser("create"); c.add_argument("--floor-report",type=Path,required=True); c.add_argument("--review-id",required=True); c.add_argument("--reviewer-id",required=True); c.add_argument("--reviewer-role",required=True); c.add_argument("--provider-identity-reference",required=True); c.add_argument("--provider-identity-evidence-sha256",required=True); c.add_argument("--provider-identity-source-receipt-sha256",required=True); c.add_argument("--provider-identity-capture-attestation-sha256"); c.add_argument("--persistence-evidence-reference",required=True); c.add_argument("--persistence-evidence-sha256",required=True); c.add_argument("--persistence-source-receipt-sha256",required=True); c.add_argument("--persistence-capture-attestation-sha256"); c.add_argument("--anti-rollback-evidence-reference",required=True); c.add_argument("--anti-rollback-evidence-sha256",required=True); c.add_argument("--anti-rollback-source-receipt-sha256",required=True); c.add_argument("--anti-rollback-capture-attestation-sha256"); c.add_argument("--recovery-drill-reference",required=True); c.add_argument("--recovery-drill-evidence-sha256",required=True); c.add_argument("--recovery-drill-source-receipt-sha256",required=True); c.add_argument("--recovery-drill-capture-attestation-sha256"); c.add_argument("--trust-manifest-sha256",required=True); c.add_argument("--valid-for-seconds",type=int,default=30*86400); c.add_argument("--output",type=Path,required=True)
    s=sub.add_parser("sign"); s.add_argument("--review",type=Path,required=True); s.add_argument("--private-key",type=Path,required=True); s.add_argument("--output",type=Path,required=True)
    v=sub.add_parser("verify"); v.add_argument("--review",type=Path,required=True); v.add_argument("--signature",type=Path,required=True); v.add_argument("--public-key",type=Path,required=True); v.add_argument("--trust-manifest",type=Path,required=True); v.add_argument("--trust-manifest-sha256",required=True); v.add_argument("--floor-report",type=Path,required=True)
    a=p.parse_args(argv)
    try:
        if a.command=="create":
            result=create_review(json.loads(a.floor_report.read_text()),review_id=a.review_id,reviewer_id=a.reviewer_id,reviewer_role=a.reviewer_role,provider_identity_reference=a.provider_identity_reference,provider_identity_evidence_sha256=a.provider_identity_evidence_sha256,provider_identity_source_receipt_sha256=a.provider_identity_source_receipt_sha256,provider_identity_capture_attestation_sha256=a.provider_identity_capture_attestation_sha256,persistence_evidence_reference=a.persistence_evidence_reference,persistence_evidence_sha256=a.persistence_evidence_sha256,persistence_source_receipt_sha256=a.persistence_source_receipt_sha256,persistence_capture_attestation_sha256=a.persistence_capture_attestation_sha256,anti_rollback_evidence_reference=a.anti_rollback_evidence_reference,anti_rollback_evidence_sha256=a.anti_rollback_evidence_sha256,anti_rollback_source_receipt_sha256=a.anti_rollback_source_receipt_sha256,anti_rollback_capture_attestation_sha256=a.anti_rollback_capture_attestation_sha256,recovery_drill_reference=a.recovery_drill_reference,recovery_drill_evidence_sha256=a.recovery_drill_evidence_sha256,recovery_drill_source_receipt_sha256=a.recovery_drill_source_receipt_sha256,recovery_drill_capture_attestation_sha256=a.recovery_drill_capture_attestation_sha256,trust_manifest_sha256=a.trust_manifest_sha256,valid_for_seconds=a.valid_for_seconds)
            atomic_create_artifact(a.output,(json.dumps(result,sort_keys=True,indent=2)+"\n").encode(),mode=0o600)
        elif a.command=="sign": result=sign_review(a.review,a.private_key); atomic_create_artifact(a.output,(json.dumps(result,sort_keys=True,indent=2)+"\n").encode(),mode=0o600)
        else: result=verify_review(a.review,a.signature,a.public_key,a.trust_manifest,a.trust_manifest_sha256,json.loads(a.floor_report.read_text()))
    except Exception as exc: print(json.dumps({"status":"blocked","error":str(exc)},sort_keys=True)); return 2
    print(json.dumps(result,sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
