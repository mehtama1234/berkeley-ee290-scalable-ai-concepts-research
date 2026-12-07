#!/usr/bin/env python3
"""Create, sign, and verify a signed external monotonic-floor receipt contract."""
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
KIND="operator_key_revocation_head_anchor_floor_receipt"
SCHEMA=ROOT/"vision/schemas/operator-key-revocation-head-anchor-floor-receipt-v1.schema.json"
SIG_SCHEMA=ROOT/"vision/schemas/external-governance-receipt-signature-v1.schema.json"
MAX_SECONDS=3600
def _schema(p): return decode_unique_json(p.read_text())
def _time(v):
    d=datetime.fromisoformat(v.replace("Z","+00:00"))
    if d.tzinfo is None or d.utcoffset() is None: raise ValueError("anchor_floor_timezone_required")
    return d.astimezone(timezone.utc)
def create_receipt(checkpoint:dict,*,floor_sequence:int,service_id:str,trust_manifest_sha256:str,previous:dict|None=None,valid_for_seconds:int=900,now:datetime|None=None)->dict:
    if checkpoint.get("schema")!="aetherstack.operator-key-revocation-head-anchor-checkpoint/1": raise ValueError("anchor_floor_requires_checkpoint")
    if type(floor_sequence)is not int or floor_sequence<1 or type(valid_for_seconds)is not int or not 1<=valid_for_seconds<=MAX_SECONDS: raise ValueError("anchor_floor_sequence_or_validity_invalid")
    service=service_id.strip()
    if not service or len(service)>200: raise ValueError("anchor_floor_service_id_invalid")
    prior_sha=None
    if previous is None:
        if floor_sequence!=1: raise ValueError("anchor_floor_initial_sequence_invalid")
    else:
        Draft202012Validator(_schema(SCHEMA)).validate(previous)
        if (canonical_digest({k:v for k,v in previous.items() if k!="receipt_sha256"})!=previous["receipt_sha256"]
                or previous["floor_sequence"]+1!=floor_sequence or previous["service_id"]!=service
                or checkpoint["checkpoint_sequence"]<=previous["checkpoint_sequence"]):
            raise ValueError("anchor_floor_predecessor_invalid")
        prior_sha=previous["receipt_sha256"]
    instant=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    value={"schema":"aetherstack.operator-key-revocation-head-anchor-floor-receipt/1","floor_sequence":floor_sequence,
       "checkpoint_sequence":checkpoint["checkpoint_sequence"],"checkpoint_sha256":checkpoint["checkpoint_sha256"],"checkpoint_signer_key_id":checkpoint["signer_key_id"],"journal_sha256":checkpoint["journal_sha256"],
       "previous_floor_receipt_sha256":prior_sha,"service_id":service,"observed_at":instant.isoformat().replace("+00:00","Z"),
       "expires_at":(instant+timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00","Z"),"signer_trust_manifest_sha256":trust_manifest_sha256}
    value["receipt_sha256"]=canonical_digest(value); Draft202012Validator(_schema(SCHEMA)).validate(value); return value
def sign_receipt(path:Path,private_key_path:Path)->dict:
    value=decode_unique_json(read_file(path,MAX_BYTES).decode()); Draft202012Validator(_schema(SCHEMA)).validate(value)
    if canonical_digest({k:v for k,v in value.items() if k!="receipt_sha256"})!=value["receipt_sha256"]: raise ValueError("anchor_floor_digest_invalid")
    key=serialization.load_pem_private_key(read_file(private_key_path,MAX_KEY_BYTES),password=None)
    if not isinstance(key,Ed25519PrivateKey): raise ValueError("anchor_floor_requires_ed25519")
    kid=hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    msg=f"aetherstack-external-governance-receipt-v1\0{KIND}\0{value['receipt_sha256']}".encode()
    return {"schema":"aetherstack.external-governance-receipt-signature/1","algorithm":"Ed25519","artifact_kind":KIND,"artifact_sha256":value["receipt_sha256"],"key_id":kid,"signature_base64":base64.b64encode(key.sign(msg)).decode()}
def verify_receipt(path:Path,signature_path:Path,public_key_path:Path,trust_path:Path,trust_sha256:str,checkpoint:dict,*,previous:dict|None=None,previous_signature_path:Path|None=None,now:datetime|None=None)->dict:
    value=decode_unique_json(read_file(path,MAX_BYTES).decode()); Draft202012Validator(_schema(SCHEMA)).validate(value)
    if canonical_digest({k:v for k,v in value.items() if k!="receipt_sha256"})!=value["receipt_sha256"] or value["signer_trust_manifest_sha256"]!=trust_sha256: raise ValueError("anchor_floor_digest_or_policy_pin_invalid")
    pub=serialization.load_pem_public_key(read_file(public_key_path,MAX_KEY_BYTES))
    if not isinstance(pub,Ed25519PublicKey): raise ValueError("anchor_floor_requires_ed25519")
    kid=hashlib.sha256(pub.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    def verify_sig(sigpath, digest):
        sig=decode_unique_json(read_file(sigpath,MAX_BYTES).decode()); Draft202012Validator(_schema(SIG_SCHEMA)).validate(sig)
        if sig["artifact_kind"]!=KIND or sig["artifact_sha256"]!=digest or sig["key_id"]!=kid: raise ValueError("anchor_floor_signature_binding_invalid")
        try: pub.verify(base64.b64decode(sig["signature_base64"],validate=True),f"aetherstack-external-governance-receipt-v1\0{KIND}\0{digest}".encode())
        except (InvalidSignature,binascii.Error,ValueError): raise ValueError("anchor_floor_signature_invalid") from None
    verify_sig(signature_path,value["receipt_sha256"])
    trust=verify_trust_manifest(read_file(trust_path,MAX_TRUST_BYTES),expected_sha256=trust_sha256,key_id=kid,artifact_kind=KIND)
    if trust["owner"]!=value["service_id"]: raise ValueError("anchor_floor_signer_owner_mismatch")
    instant=(now or datetime.now(timezone.utc)).astimezone(timezone.utc); observed,expires=_time(value["observed_at"]),_time(value["expires_at"])
    if observed>instant or expires<=instant or expires<=observed or (expires-observed).total_seconds()>MAX_SECONDS: raise ValueError("anchor_floor_expired_or_invalid_window")
    if any(value[k]!=checkpoint.get(r) for k,r in {"checkpoint_sequence":"checkpoint_sequence","checkpoint_sha256":"checkpoint_sha256","checkpoint_signer_key_id":"signer_key_id","journal_sha256":"journal_sha256"}.items()): raise ValueError("anchor_floor_does_not_match_checkpoint")
    if kid==checkpoint.get("signer_key_id"): raise ValueError("anchor_floor_requires_checkpoint_signer_separation")
    if value["floor_sequence"]==1:
        if value["previous_floor_receipt_sha256"] is not None or previous is not None or previous_signature_path is not None: raise ValueError("anchor_floor_initial_chain_invalid")
    else:
        if (previous is None or previous_signature_path is None or previous["floor_sequence"]+1!=value["floor_sequence"]
                or value["previous_floor_receipt_sha256"]!=previous.get("receipt_sha256")
                or previous.get("service_id")!=value["service_id"]
                or value["checkpoint_sequence"]<=previous.get("checkpoint_sequence",0)):
            raise ValueError("anchor_floor_successor_required")
        Draft202012Validator(_schema(SCHEMA)).validate(previous)
        if previous.get("signer_trust_manifest_sha256")!=trust_sha256: raise ValueError("anchor_floor_predecessor_policy_pin_invalid")
        if canonical_digest({k:v for k,v in previous.items() if k!="receipt_sha256"})!=previous["receipt_sha256"]: raise ValueError("anchor_floor_predecessor_digest_invalid")
        prev_observed,prev_expires=_time(previous["observed_at"]),_time(previous["expires_at"])
        if prev_expires<=prev_observed or (prev_expires-prev_observed).total_seconds()>MAX_SECONDS: raise ValueError("anchor_floor_predecessor_window_invalid")
        verify_sig(previous_signature_path,previous["receipt_sha256"])
    return {"status":"verified_signed_monotonic_floor_receipt","floor_sequence":value["floor_sequence"],"receipt_sha256":value["receipt_sha256"],"signer_key_id":kid,"service_id":value["service_id"],"matches_checkpoint":True,"signer_policy_verified":True,"predecessor_verified":True,"external_monotonic_behavior_independently_verified":False}
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest="command",required=True)
    c=sub.add_parser("create"); c.add_argument("--checkpoint",type=Path,required=True); c.add_argument("--checkpoint-signer-key-id",required=True); c.add_argument("--floor-sequence",type=int,required=True); c.add_argument("--service-id",required=True); c.add_argument("--trust-manifest-sha256",required=True); c.add_argument("--previous-receipt",type=Path); c.add_argument("--valid-for-seconds",type=int,default=900); c.add_argument("--output",type=Path,required=True)
    s=sub.add_parser("sign"); s.add_argument("--receipt",type=Path,required=True); s.add_argument("--private-key",type=Path,required=True); s.add_argument("--output",type=Path,required=True)
    v=sub.add_parser("verify"); v.add_argument("--receipt",type=Path,required=True); v.add_argument("--signature",type=Path,required=True); v.add_argument("--public-key",type=Path,required=True); v.add_argument("--trust-manifest",type=Path,required=True); v.add_argument("--trust-manifest-sha256",required=True); v.add_argument("--checkpoint-report",type=Path,required=True); v.add_argument("--previous-receipt",type=Path); v.add_argument("--previous-signature",type=Path)
    a=p.parse_args(argv)
    try:
        if a.command=="sign": result=sign_receipt(a.receipt,a.private_key); atomic_create_artifact(a.output,(json.dumps(result,sort_keys=True,indent=2)+"\n").encode(),mode=0o600)
        elif a.command=="create":
            cp=json.loads(a.checkpoint.read_text()); cp["signer_key_id"]=a.checkpoint_signer_key_id; prev=json.loads(a.previous_receipt.read_text()) if a.previous_receipt else None; result=create_receipt(cp,floor_sequence=a.floor_sequence,service_id=a.service_id,trust_manifest_sha256=a.trust_manifest_sha256,previous=prev,valid_for_seconds=a.valid_for_seconds); atomic_create_artifact(a.output,(json.dumps(result,sort_keys=True,indent=2)+"\n").encode(),mode=0o600)
        else:
            cp=json.loads(a.checkpoint_report.read_text()); prev=json.loads(a.previous_receipt.read_text()) if a.previous_receipt else None; result=verify_receipt(a.receipt,a.signature,a.public_key,a.trust_manifest,a.trust_manifest_sha256,cp,previous=prev,previous_signature_path=a.previous_signature)
    except Exception as exc: print(json.dumps({"status":"blocked","error":str(exc)},sort_keys=True)); return 2
    print(json.dumps(result,sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
