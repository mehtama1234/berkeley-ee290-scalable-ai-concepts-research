#!/usr/bin/env python3
"""Sign a second-person compatibility approval with an operator-held Ed25519 key."""
from __future__ import annotations
import argparse, base64, hashlib, json, sys
from pathlib import Path
from jsonschema import Draft202012Validator
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.safe_artifact import atomic_create_artifact
from services.common.private_files import hash_file_no_follow
from services.common.strict_json import decode_unique_json
KIND="decision_review_compatibility_approval"
def digest(v): return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
def read(p,n):
    _,_,b=hash_file_no_follow(p,max_bytes=n,collect_bytes=True)
    if b is None: raise ValueError("input_read_failed")
    return b
def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("approval",type=Path); p.add_argument("--private-key",required=True,type=Path); p.add_argument("--output",required=True,type=Path); a=p.parse_args()
    try:
        value=decode_unique_json(read(a.approval,8*1024*1024).decode())
        schema=decode_unique_json((ROOT/"vision/schemas/decision-review-compatibility-approval-v1.schema.json").read_text()); Draft202012Validator(schema).validate(value)
        if digest({k:v for k,v in value.items() if k!="approval_sha256"})!=value["approval_sha256"]: raise ValueError("approval_sha256_mismatch")
        key=serialization.load_pem_private_key(read(a.private_key,64*1024),password=None)
        if not isinstance(key,Ed25519PrivateKey): raise ValueError("approval_signature_requires_Ed25519")
        der=key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo); kid=hashlib.sha256(der).hexdigest()
        msg=f"aetherstack-decision-review-compatibility-approval-signature-v1\0{KIND}\0{value['approval_sha256']}".encode()
        env={"schema":"aetherstack.decision-review-compatibility-approval-signature/1","algorithm":"Ed25519","artifact_kind":KIND,"artifact_sha256":value["approval_sha256"],"key_id":kid,"signature_base64":base64.b64encode(key.sign(msg)).decode()}
        es=decode_unique_json((ROOT/"vision/schemas/decision-review-compatibility-approval-signature-v1.schema.json").read_text()); Draft202012Validator(es).validate(env)
        data=(json.dumps(env,sort_keys=True,indent=2)+"\n").encode(); atomic_create_artifact(a.output,data,mode=0o600)
    except Exception as exc:
        print(json.dumps({"signed":False,"error":str(exc)},sort_keys=True)); return 2
    print(json.dumps({"signed":True,"artifact_kind":KIND,"artifact_sha256":value["approval_sha256"],"key_id":kid},sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
