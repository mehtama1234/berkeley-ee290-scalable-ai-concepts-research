#!/usr/bin/env python3
"""Create, sign, and verify a succession-linked checkpoint of the head anchor journal."""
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
from scripts.operator_key_revocation_head_anchor_registry import validate_registry
from scripts.safe_artifact import atomic_create_artifact
from scripts.verify_trial_readiness_export import verify_trust_manifest
from services.common.strict_json import decode_unique_json
KIND="operator_key_revocation_head_anchor_checkpoint"
SCHEMA=ROOT/"vision/schemas/operator-key-revocation-head-anchor-checkpoint-v1.schema.json"
SIG_SCHEMA=ROOT/"vision/schemas/external-governance-receipt-signature-v1.schema.json"
MAX_VALIDITY_SECONDS=7*86400
def _schema(p): return decode_unique_json(p.read_text())
def _digest(path): return hashlib.sha256(read_file(path,MAX_BYTES)).hexdigest()
def _time(value,label):
    try: parsed=datetime.fromisoformat(value.replace("Z","+00:00"))
    except (AttributeError,ValueError): raise ValueError(f"anchor_checkpoint_{label}_invalid") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None: raise ValueError(f"anchor_checkpoint_{label}_timezone_required")
    return parsed.astimezone(timezone.utc)
def create_checkpoint(journal_path:Path,*,owner_id:str,trust_manifest_sha256:str,valid_for_seconds:int=86400,previous:dict|None=None,now:datetime|None=None)->dict:
    records=validate_registry(read_file(journal_path,MAX_BYTES))
    if not records: raise ValueError("anchor_checkpoint_requires_nonempty_journal")
    if type(valid_for_seconds)is not int or not 1<=valid_for_seconds<=MAX_VALIDITY_SECONDS: raise ValueError("anchor_checkpoint_validity_out_of_range")
    owner=owner_id.strip()
    if not owner or len(owner)>200: raise ValueError("anchor_checkpoint_owner_invalid")
    if previous is not None:
        Draft202012Validator(_schema(SCHEMA)).validate(previous)
        if canonical_digest({k:v for k,v in previous.items() if k!="checkpoint_sha256"})!=previous["checkpoint_sha256"]:
            raise ValueError("anchor_checkpoint_predecessor_digest_invalid")
    seq=1 if previous is None else previous["checkpoint_sequence"]+1
    instant=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    obj={"schema":"aetherstack.operator-key-revocation-head-anchor-checkpoint/1","checkpoint_sequence":seq,
         "journal_sha256":_digest(journal_path),"entry_count":len(records),"head_receipt_sha256":records[-1]["head_receipt_sha256"],
         "previous_checkpoint_sha256":previous["checkpoint_sha256"] if previous else None,"checkpoint_owner_id":owner,
         "checkpointed_at":instant.isoformat().replace("+00:00","Z"),"valid_until":(instant+timedelta(seconds=valid_for_seconds)).isoformat().replace("+00:00","Z"),
         "signer_trust_manifest_sha256":trust_manifest_sha256}
    obj["checkpoint_sha256"]=canonical_digest(obj); Draft202012Validator(_schema(SCHEMA)).validate(obj); return obj
def sign_checkpoint(checkpoint_path:Path,private_key_path:Path)->dict:
    obj=decode_unique_json(read_file(checkpoint_path,MAX_BYTES).decode()); Draft202012Validator(_schema(SCHEMA)).validate(obj)
    if canonical_digest({k:v for k,v in obj.items() if k!="checkpoint_sha256"})!=obj["checkpoint_sha256"]: raise ValueError("anchor_checkpoint_digest_invalid")
    key=serialization.load_pem_private_key(read_file(private_key_path,MAX_KEY_BYTES),password=None)
    if not isinstance(key,Ed25519PrivateKey): raise ValueError("anchor_checkpoint_requires_ed25519")
    kid=hashlib.sha256(key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    msg=f"aetherstack-external-governance-receipt-v1\0{KIND}\0{obj['checkpoint_sha256']}".encode()
    return {"schema":"aetherstack.external-governance-receipt-signature/1","algorithm":"Ed25519","artifact_kind":KIND,"artifact_sha256":obj["checkpoint_sha256"],"key_id":kid,"signature_base64":base64.b64encode(key.sign(msg)).decode()}
def verify_checkpoint(checkpoint_path:Path,signature_path:Path,public_key_path:Path,trust_path:Path,trust_sha256:str,journal_path:Path,*,previous:dict|None=None,previous_signature_path:Path|None=None,now:datetime|None=None)->dict:
    cp=decode_unique_json(read_file(checkpoint_path,MAX_BYTES).decode()); Draft202012Validator(_schema(SCHEMA)).validate(cp)
    if canonical_digest({k:v for k,v in cp.items() if k!="checkpoint_sha256"})!=cp["checkpoint_sha256"] or cp["signer_trust_manifest_sha256"]!=trust_sha256: raise ValueError("anchor_checkpoint_digest_or_policy_pin_invalid")
    sig=decode_unique_json(read_file(signature_path,MAX_BYTES).decode()); Draft202012Validator(_schema(SIG_SCHEMA)).validate(sig)
    pub=serialization.load_pem_public_key(read_file(public_key_path,MAX_KEY_BYTES))
    if not isinstance(pub,Ed25519PublicKey): raise ValueError("anchor_checkpoint_requires_ed25519")
    kid=hashlib.sha256(pub.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).hexdigest()
    if sig["artifact_kind"]!=KIND or sig["artifact_sha256"]!=cp["checkpoint_sha256"] or sig["key_id"]!=kid: raise ValueError("anchor_checkpoint_signature_binding_invalid")
    try: pub.verify(base64.b64decode(sig["signature_base64"],validate=True),f"aetherstack-external-governance-receipt-v1\0{KIND}\0{cp['checkpoint_sha256']}".encode())
    except (InvalidSignature,binascii.Error,ValueError): raise ValueError("anchor_checkpoint_signature_invalid") from None
    trust=verify_trust_manifest(read_file(trust_path,MAX_TRUST_BYTES),expected_sha256=trust_sha256,key_id=kid,artifact_kind=KIND)
    if trust["owner"]!=cp["checkpoint_owner_id"]: raise ValueError("anchor_checkpoint_signer_owner_mismatch")
    records=validate_registry(read_file(journal_path,MAX_BYTES)); instant=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    checkpointed_at,expires=_time(cp["checkpointed_at"],"checkpointed_at"),_time(cp["valid_until"],"valid_until")
    if checkpointed_at>instant or expires<=instant or expires<=checkpointed_at or (expires-checkpointed_at).total_seconds()>MAX_VALIDITY_SECONDS:
        raise ValueError("anchor_checkpoint_expired_or_invalid_window")
    if cp["checkpoint_sequence"]==1:
        if cp["previous_checkpoint_sha256"] is not None or previous is not None or previous_signature_path is not None: raise ValueError("anchor_checkpoint_initial_chain_invalid")
    else:
        if previous is None or previous_signature_path is None or previous.get("checkpoint_sequence")+1!=cp["checkpoint_sequence"] or cp["previous_checkpoint_sha256"]!=previous.get("checkpoint_sha256"):
            raise ValueError("anchor_checkpoint_successor_required")
        Draft202012Validator(_schema(SCHEMA)).validate(previous)
        if canonical_digest({k:v for k,v in previous.items() if k!="checkpoint_sha256"})!=previous["checkpoint_sha256"] or previous["signer_trust_manifest_sha256"]!=trust_sha256:
            raise ValueError("anchor_checkpoint_predecessor_digest_or_policy_pin_invalid")
        previous_at,previous_expires=_time(previous["checkpointed_at"],"predecessor_checkpointed_at"),_time(previous["valid_until"],"predecessor_valid_until")
        if previous_at>instant or previous_expires<=previous_at or (previous_expires-previous_at).total_seconds()>MAX_VALIDITY_SECONDS:
            raise ValueError("anchor_checkpoint_predecessor_window_invalid")
        previous_sig=decode_unique_json(read_file(previous_signature_path,MAX_BYTES).decode()); Draft202012Validator(_schema(SIG_SCHEMA)).validate(previous_sig)
        if previous_sig["artifact_kind"]!=KIND or previous_sig["artifact_sha256"]!=previous["checkpoint_sha256"] or previous_sig["key_id"]!=kid:
            raise ValueError("anchor_checkpoint_predecessor_signature_binding_invalid")
        try: pub.verify(base64.b64decode(previous_sig["signature_base64"],validate=True),f"aetherstack-external-governance-receipt-v1\0{KIND}\0{previous['checkpoint_sha256']}".encode())
        except (InvalidSignature,binascii.Error,ValueError): raise ValueError("anchor_checkpoint_predecessor_signature_invalid") from None
        previous_trust=verify_trust_manifest(read_file(trust_path,MAX_TRUST_BYTES),expected_sha256=trust_sha256,key_id=kid,artifact_kind=KIND)
        if previous_trust["owner"]!=previous["checkpoint_owner_id"] or previous["checkpoint_owner_id"]!=cp["checkpoint_owner_id"]:
            raise ValueError("anchor_checkpoint_predecessor_signer_policy_invalid")
    if cp["journal_sha256"]!=_digest(journal_path) or cp["entry_count"]!=len(records) or cp["head_receipt_sha256"]!=records[-1]["head_receipt_sha256"]: raise ValueError("anchor_checkpoint_does_not_match_journal")
    return {"status":"verified_signed_anchor_checkpoint","checkpoint_sha256":cp["checkpoint_sha256"],"checkpoint_sequence":cp["checkpoint_sequence"],"journal_sha256":cp["journal_sha256"],"signer_key_id":kid,"journal_matches":True,"signer_trust_policy_verified":True,"independent_origin_verified":False,"rollback_protection_independently_verified":False}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest="command",required=True)
    c=sub.add_parser("create"); c.add_argument("--journal",type=Path,required=True); c.add_argument("--owner-id",required=True); c.add_argument("--trust-manifest-sha256",required=True); c.add_argument("--valid-for-seconds",type=int,default=86400); c.add_argument("--previous-checkpoint",type=Path); c.add_argument("--output",type=Path,required=True)
    s=sub.add_parser("sign"); s.add_argument("--checkpoint",type=Path,required=True); s.add_argument("--private-key",type=Path,required=True); s.add_argument("--output",type=Path,required=True)
    v=sub.add_parser("verify"); v.add_argument("--checkpoint",type=Path,required=True); v.add_argument("--signature",type=Path,required=True); v.add_argument("--public-key",type=Path,required=True); v.add_argument("--trust-manifest",type=Path,required=True); v.add_argument("--trust-manifest-sha256",required=True); v.add_argument("--journal",type=Path,required=True); v.add_argument("--previous-checkpoint",type=Path); v.add_argument("--previous-signature",type=Path)
    a=p.parse_args(argv)
    try:
        previous=decode_unique_json(read_file(a.previous_checkpoint,MAX_BYTES).decode()) if getattr(a,"previous_checkpoint",None) else None
        if a.command=="create":
            value=create_checkpoint(a.journal,owner_id=a.owner_id,trust_manifest_sha256=a.trust_manifest_sha256,valid_for_seconds=a.valid_for_seconds,previous=previous)
            atomic_create_artifact(a.output,(json.dumps(value,sort_keys=True,indent=2)+"\n").encode(),mode=0o600); result={"created":True,"checkpoint_sha256":value["checkpoint_sha256"],"checkpoint_sequence":value["checkpoint_sequence"]}
        elif a.command=="sign":
            value=sign_checkpoint(a.checkpoint,a.private_key); atomic_create_artifact(a.output,(json.dumps(value,sort_keys=True,indent=2)+"\n").encode(),mode=0o600); result={"signed":True,"artifact_sha256":value["artifact_sha256"],"key_id":value["key_id"]}
        else: result=verify_checkpoint(a.checkpoint,a.signature,a.public_key,a.trust_manifest,a.trust_manifest_sha256,a.journal,previous=previous,previous_signature_path=a.previous_signature)
    except Exception as exc: print(json.dumps({"status":"blocked","error":str(exc)},sort_keys=True)); return 2
    print(json.dumps(result,sort_keys=True)); return 0

if __name__=="__main__": raise SystemExit(main())
