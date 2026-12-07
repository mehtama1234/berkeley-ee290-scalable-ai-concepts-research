#!/usr/bin/env python3
"""Create, sign, and verify source-bound Lab 09 calibration review attestations."""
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
from scripts.check_lab09_calibration_review_packet import create_packet, check_packet
from scripts.verify_external_governance_receipt import verify_receipt
from services.common.strict_json import decode_unique_json

KIND="lab09_calibration_review_attestation"
SCHEMA=ROOT/"vision/schemas/lab09-calibration-review-attestation-v1.schema.json"
DOMAIN=b"aetherstack-external-governance-receipt-v1\0"+KIND.encode()+b"\0"
def schema(): return decode_unique_json(SCHEMA.read_text(encoding="utf-8"))
def create_attestation(packet_path:Path,estimate_path:Path,input_path:Path,source_root:Path,*,reviewer_id:str,disposition:str,rationale:str,trust_manifest_sha256:str,receipt_id:str,supersedes_receipt_sha256:str|None=None)->dict:
    packet=decode_unique_json(read_file(packet_path,MAX_BYTES).decode())
    check_packet(packet_path,estimate_path,input_path,source_root)
    if packet["reviewer_id"]!=reviewer_id: raise ValueError("reviewer_does_not_match_packet_assignment")
    value={"schema":"aetherstack.lab09-calibration-review-attestation/1","receipt_id":receipt_id,"packet_id":packet["packet_id"],
      "packet_sha256":packet["packet_sha256"],"reviewer_id":reviewer_id,"reviewed_at":datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),
      "disposition":disposition,"rationale":rationale,"supersedes_receipt_sha256":supersedes_receipt_sha256,
      "trust_manifest_sha256":trust_manifest_sha256}
    value["receipt_sha256"]=canonical_digest(value)
    Draft202012Validator(schema(),format_checker=FormatChecker()).validate(value)
    return value
def sign_attestation(receipt_path:Path,private_key_path:Path)->dict:
    receipt=decode_unique_json(read_file(receipt_path,MAX_BYTES).decode())
    Draft202012Validator(schema(),format_checker=FormatChecker()).validate(receipt)
    if canonical_digest({k:v for k,v in receipt.items() if k!="receipt_sha256"})!=receipt["receipt_sha256"]: raise ValueError("receipt_digest_mismatch")
    key=serialization.load_pem_private_key(read_file(private_key_path,MAX_KEY_BYTES),password=None)
    if not isinstance(key,Ed25519PrivateKey): raise ValueError("review_requires_ed25519_private_key")
    der=key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    return {"schema":"aetherstack.external-governance-receipt-signature/1","algorithm":"Ed25519","artifact_kind":KIND,
      "artifact_sha256":receipt["receipt_sha256"],"key_id":hashlib.sha256(der).hexdigest(),
      "signature_base64":base64.b64encode(key.sign(DOMAIN+receipt["receipt_sha256"].encode())).decode()}
def verify_attestation(receipt_path:Path,signature_path:Path,public_key_path:Path,trust_manifest_path:Path,trust_manifest_sha256:str,
                       packet_path:Path,estimate_path:Path,input_path:Path,source_root:Path)->dict:
    packet=decode_unique_json(read_file(packet_path,MAX_BYTES).decode())
    result=verify_receipt(receipt_path,signature_path,public_key_path,trust_manifest_path,trust_manifest_sha256,
      lab09_review_packet_path=packet_path,lab09_review_estimate_path=estimate_path,lab09_review_input_path=input_path,lab09_review_source_root=source_root)
    if result.get("receipt_type")!=KIND: raise ValueError("not_a_lab09_calibration_review_attestation")
    if result.get("reviewer_id")!=packet["reviewer_id"]: raise ValueError("reviewer_does_not_match_packet_assignment")
    return result
def _write(path:Path,value:dict):
    from scripts.safe_artifact import atomic_create_artifact
    atomic_create_artifact(path,(json.dumps(value,sort_keys=True,indent=2)+"\n").encode(),mode=0o600)
def main()->int:
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest="command",required=True)
    c=sub.add_parser("packet"); c.add_argument("estimate",type=Path); c.add_argument("input",type=Path); c.add_argument("--source-root",required=True,type=Path); c.add_argument("--reviewer-id",required=True); c.add_argument("--packet-id",required=True); c.add_argument("--output",required=True,type=Path)
    a=sub.add_parser("create"); a.add_argument("packet",type=Path); a.add_argument("estimate",type=Path); a.add_argument("input",type=Path); a.add_argument("--source-root",required=True,type=Path); a.add_argument("--reviewer-id",required=True); a.add_argument("--disposition",choices=("accepted","changes_requested"),required=True); a.add_argument("--rationale",required=True); a.add_argument("--trust-manifest-sha256",required=True); a.add_argument("--receipt-id",required=True); a.add_argument("--supersedes-receipt-sha256"); a.add_argument("--output",required=True,type=Path)
    s=sub.add_parser("sign"); s.add_argument("receipt",type=Path); s.add_argument("--private-key",required=True,type=Path); s.add_argument("--output",required=True,type=Path)
    v=sub.add_parser("verify"); v.add_argument("receipt",type=Path); v.add_argument("--signature",required=True,type=Path); v.add_argument("--public-key",required=True,type=Path); v.add_argument("--trust-manifest",required=True,type=Path); v.add_argument("--trust-manifest-sha256",required=True); v.add_argument("--packet",required=True,type=Path); v.add_argument("--estimate",required=True,type=Path); v.add_argument("--input",required=True,type=Path); v.add_argument("--source-root",required=True,type=Path)
    x=p.parse_args()
    try:
      if x.command=="packet":
        value=create_packet(x.estimate,x.input,x.source_root,reviewer_id=x.reviewer_id,packet_id=x.packet_id); _write(x.output,value); out={"created":True,"packet_sha256":value["packet_sha256"],"promotion_eligible":False}
      elif x.command=="create":
        value=create_attestation(x.packet,x.estimate,x.input,x.source_root,reviewer_id=x.reviewer_id,disposition=x.disposition,rationale=x.rationale,trust_manifest_sha256=x.trust_manifest_sha256,receipt_id=x.receipt_id,supersedes_receipt_sha256=x.supersedes_receipt_sha256); _write(x.output,value); out={"created":True,"receipt_sha256":value["receipt_sha256"],"production_access_granted":False}
      elif x.command=="sign":
        value=sign_attestation(x.receipt,x.private_key); _write(x.output,value); out={"signed":True,"key_id":value["key_id"],"production_access_granted":False}
      else: out=verify_attestation(x.receipt,x.signature,x.public_key,x.trust_manifest,x.trust_manifest_sha256,x.packet,x.estimate,x.input,x.source_root)
      print(json.dumps(out,sort_keys=True)); return 0
    except Exception as exc:
      print(json.dumps({"valid_receipt":False,"error":str(exc),"promotion_eligible":False,"production_access_granted":False},sort_keys=True)); return 2
if __name__=="__main__": raise SystemExit(main())
