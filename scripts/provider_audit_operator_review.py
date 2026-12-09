#!/usr/bin/env python3
"""Create, sign, and verify attributable provider-audit operator review attestations."""
from __future__ import annotations
import argparse, base64, hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_registry_checkpoint import read_file, canonical_digest, MAX_BYTES, MAX_KEY_BYTES
from scripts.check_provider_audit_operator_review_packet import check_packet
from scripts.verify_external_governance_receipt import verify_receipt
from services.common.strict_json import decode_unique_json

KIND="provider_audit_operator_review_attestation"
SCHEMA=ROOT/"vision/schemas/provider-audit-operator-review-attestation-v1.schema.json"
DOMAIN=b"aetherstack-external-governance-receipt-v1\0"+KIND.encode()+b"\0"
ROLES=("decision_owner","security_reviewer","identity_reviewer","audit_custodian","data_steward")

def _load_schema():
    value=decode_unique_json(SCHEMA.read_text(encoding="utf-8")); Draft202012Validator.check_schema(value); return value

def create_attestation(packet_path:Path,evidence_root:Path,*,reviewer_role:str,reviewer_id:str,
                       disposition:str,rationale:str,trust_manifest_sha256:str,receipt_id:str,
                       supersedes_receipt_sha256:str|None=None)->dict:
    raw=read_file(packet_path,MAX_BYTES); packet=decode_unique_json(raw.decode("utf-8"))
    preflight=check_packet(raw,evidence_root)
    if preflight.get("ready_for_operator_review") is not True: raise ValueError("provider_audit_packet_not_ready_for_review")
    if reviewer_role not in ROLES or packet["review_assignments"].get(reviewer_role)!=reviewer_id:
        raise ValueError("reviewer_identity_does_not_match_packet_assignment")
    value={"schema":"aetherstack.provider-audit-operator-review-attestation/1","receipt_id":receipt_id,
      "packet_id":packet["packet_id"],"packet_sha256":hashlib.sha256(raw).hexdigest(),
      "reviewer_role":reviewer_role,"reviewer_id":reviewer_id,
      "reviewed_at":datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),
      "disposition":disposition,"rationale":rationale,"supersedes_receipt_sha256":supersedes_receipt_sha256,
      "trust_manifest_sha256":trust_manifest_sha256}
    value["receipt_sha256"]=canonical_digest(value)
    Draft202012Validator(_load_schema(),format_checker=FormatChecker()).validate(value)
    return value

def sign_attestation(receipt_path:Path,private_key_path:Path)->dict:
    receipt=decode_unique_json(read_file(receipt_path,MAX_BYTES).decode("utf-8"))
    Draft202012Validator(_load_schema(),format_checker=FormatChecker()).validate(receipt)
    if canonical_digest({k:v for k,v in receipt.items() if k!="receipt_sha256"})!=receipt["receipt_sha256"]:
        raise ValueError("operator_review_receipt_digest_mismatch")
    key=serialization.load_pem_private_key(read_file(private_key_path,MAX_KEY_BYTES),password=None)
    if not isinstance(key,Ed25519PrivateKey): raise ValueError("operator_review_requires_ed25519_private_key")
    der=key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    return {"schema":"aetherstack.external-governance-receipt-signature/1","algorithm":"Ed25519",
      "artifact_kind":KIND,"artifact_sha256":receipt["receipt_sha256"],"key_id":hashlib.sha256(der).hexdigest(),
      "signature_base64":base64.b64encode(key.sign(DOMAIN+receipt["receipt_sha256"].encode())).decode()}

def verify_attestation(receipt_path:Path,signature_path:Path,public_key_path:Path,trust_manifest_path:Path,
                       trust_manifest_sha256:str,packet_path:Path,evidence_root:Path)->dict:
    result=verify_receipt(receipt_path,signature_path,public_key_path,trust_manifest_path,trust_manifest_sha256,
      operator_review_packet_path=packet_path,operator_review_evidence_root=evidence_root)
    if result.get("receipt_type")!=KIND: raise ValueError("not_a_provider_audit_operator_review_attestation")
    return result

def _write(path:Path,value:dict):
    from scripts.safe_artifact import atomic_create_artifact
    atomic_create_artifact(path,(json.dumps(value,sort_keys=True,indent=2)+"\n").encode(),mode=0o600)

def main()->int:
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest="command",required=True)
    c=sub.add_parser("create"); c.add_argument("packet",type=Path); c.add_argument("--evidence-root",required=True,type=Path); c.add_argument("--reviewer-role",required=True,choices=ROLES); c.add_argument("--reviewer-id",required=True); c.add_argument("--disposition",required=True,choices=("reviewed","changes_requested")); c.add_argument("--rationale",required=True); c.add_argument("--trust-manifest-sha256",required=True); c.add_argument("--receipt-id",required=True); c.add_argument("--supersedes-receipt-sha256"); c.add_argument("--output",required=True,type=Path)
    s=sub.add_parser("sign"); s.add_argument("receipt",type=Path); s.add_argument("--private-key",required=True,type=Path); s.add_argument("--output",required=True,type=Path)
    v=sub.add_parser("verify"); v.add_argument("receipt",type=Path); v.add_argument("--signature",required=True,type=Path); v.add_argument("--public-key",required=True,type=Path); v.add_argument("--trust-manifest",required=True,type=Path); v.add_argument("--trust-manifest-sha256",required=True); v.add_argument("--packet",required=True,type=Path); v.add_argument("--evidence-root",required=True,type=Path)
    a=p.parse_args()
    try:
        if a.command=="create":
            value=create_attestation(a.packet,a.evidence_root,reviewer_role=a.reviewer_role,reviewer_id=a.reviewer_id,disposition=a.disposition,rationale=a.rationale,trust_manifest_sha256=a.trust_manifest_sha256,receipt_id=a.receipt_id,supersedes_receipt_sha256=a.supersedes_receipt_sha256); _write(a.output,value); result={"created":True,"receipt_sha256":value["receipt_sha256"],"supersedes_receipt_sha256":value["supersedes_receipt_sha256"],"production_access_granted":False}
        elif a.command=="sign":
            value=sign_attestation(a.receipt,a.private_key); _write(a.output,value); result={"signed":True,"key_id":value["key_id"],"production_access_granted":False}
        else:
            result=verify_attestation(a.receipt,a.signature,a.public_key,a.trust_manifest,a.trust_manifest_sha256,a.packet,a.evidence_root)
        print(json.dumps(result,sort_keys=True)); return 0
    except Exception as exc:
        print(json.dumps({"valid_receipt":False,"error":str(exc),"operator_review_completed":False,"production_access_granted":False},sort_keys=True)); return 2
if __name__=="__main__": raise SystemExit(main())
