#!/usr/bin/env python3
"""Create, sign, and verify independent attestations over revocation-registry head succession."""
from __future__ import annotations
import argparse, base64, hashlib, json, sys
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
KIND="operator_key_revocation_registry_head"
SCHEMA=ROOT/"vision/schemas/operator-key-revocation-registry-head-v1.schema.json"
SIGNATURE_SCHEMA=ROOT/"vision/schemas/external-governance-receipt-signature-v1.schema.json"
MAX_VALIDITY_SECONDS=24*60*60

def _time(value:str)->datetime:
    dt=datetime.fromisoformat(value.replace("Z","+00:00"))
    if dt.tzinfo is None or dt.utcoffset() is None: raise ValueError("revocation_head_timezone_required")
    return dt.astimezone(timezone.utc)

def _load_receipt(path:Path)->dict:
    receipt=decode_unique_json(read_file(path,MAX_BYTES).decode("utf-8"))
    Draft202012Validator(decode_unique_json(SCHEMA.read_text())).validate(receipt)
    if canonical_digest({k:v for k,v in receipt.items() if k!="receipt_sha256"})!=receipt["receipt_sha256"]:
        raise ValueError("revocation_head_receipt_digest_mismatch")
    return receipt

def create_head(registry_report:dict,*,attestor_id:str,trust_manifest_sha256:str,
                previous_receipt:dict|None=None,now:datetime|None=None)->dict:
    if registry_report.get("receipt_type")!="operator_key_revocation_registry" or registry_report.get("snapshot_fresh") is not True:
        raise ValueError("revocation_head_requires_fresh_verified_registry")
    attestor_id=attestor_id.strip()
    if not attestor_id or len(attestor_id)>200 or attestor_id==registry_report.get("identity_authority_id"):
        raise ValueError("revocation_head_attestor_must_be_distinct_identity")
    instant=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    prior_sha=None; prior_registry_sha=None
    if previous_receipt is None:
        if registry_report["registry_sequence"]!=1 or registry_report.get("previous_registry_sha256") is not None:
            raise ValueError("revocation_head_initial_registry_sequence_invalid")
    else:
        if (previous_receipt.get("schema")!="aetherstack.operator-key-revocation-registry-head/1"
                or previous_receipt.get("identity_authority_id")!=registry_report.get("identity_authority_id")
                or registry_report["registry_sequence"]!=previous_receipt["registry_sequence"]+1
                or registry_report.get("previous_registry_sha256")!=previous_receipt["registry_sha256"]):
            raise ValueError("revocation_head_registry_successor_not_contiguous")
        prior_sha=previous_receipt["receipt_sha256"]; prior_registry_sha=previous_receipt["registry_sha256"]
    value={"schema":"aetherstack.operator-key-revocation-registry-head/1",
        "receipt_id":f"revocation-head-{registry_report['registry_sequence']}",
        "identity_authority_id":registry_report["identity_authority_id"],
        "registry_sha256":registry_report["receipt_sha256"],"registry_sequence":registry_report["registry_sequence"],
        "previous_registry_sha256":prior_registry_sha,"previous_head_receipt_sha256":prior_sha,
        "attestor_id":attestor_id,"attested_at":instant.isoformat().replace("+00:00","Z"),
        "valid_until":min(_time(registry_report["valid_until"]),instant+timedelta(seconds=MAX_VALIDITY_SECONDS)).isoformat().replace("+00:00","Z"),
        "trust_manifest_sha256":trust_manifest_sha256}
    value["receipt_sha256"]=canonical_digest(value)
    Draft202012Validator(decode_unique_json(SCHEMA.read_text())).validate(value)
    return value

def sign_head(receipt_path:Path,private_key_path:Path)->dict:
    receipt=_load_receipt(receipt_path)
    key=serialization.load_pem_private_key(read_file(private_key_path,MAX_KEY_BYTES),password=None)
    if not isinstance(key,Ed25519PrivateKey): raise ValueError("revocation_head_requires_ed25519")
    der=key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id=hashlib.sha256(der).hexdigest()
    msg=f"aetherstack-external-governance-receipt-v1\0{KIND}\0{receipt['receipt_sha256']}".encode()
    return {"schema":"aetherstack.external-governance-receipt-signature/1","algorithm":"Ed25519",
        "artifact_kind":KIND,"artifact_sha256":receipt["receipt_sha256"],"key_id":key_id,
        "signature_base64":base64.b64encode(key.sign(msg)).decode("ascii")}

def _verify_one(receipt_path:Path,signature_path:Path,public_key_path:Path,trust_manifest_path:Path,
                trust_manifest_sha256:str,now:datetime,*,require_current:bool=True)->tuple[dict,str]:
    receipt=_load_receipt(receipt_path)
    envelope=decode_unique_json(read_file(signature_path,MAX_BYTES).decode("utf-8"))
    Draft202012Validator(decode_unique_json(SIGNATURE_SCHEMA.read_text())).validate(envelope)
    public=serialization.load_pem_public_key(read_file(public_key_path,MAX_KEY_BYTES))
    if not isinstance(public,Ed25519PublicKey): raise ValueError("revocation_head_requires_ed25519")
    der=public.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id=hashlib.sha256(der).hexdigest()
    if (envelope["artifact_kind"]!=KIND or envelope["artifact_sha256"]!=receipt["receipt_sha256"]
            or envelope["key_id"]!=key_id or receipt["trust_manifest_sha256"]!=trust_manifest_sha256):
        raise ValueError("revocation_head_signature_binding_invalid")
    try: public.verify(base64.b64decode(envelope["signature_base64"],validate=True),
        f"aetherstack-external-governance-receipt-v1\0{KIND}\0{receipt['receipt_sha256']}".encode())
    except Exception as exc:
        if isinstance(exc, (InvalidSignature, ValueError)): raise ValueError("revocation_head_signature_invalid") from None
        raise
    trusted=verify_trust_manifest(read_file(trust_manifest_path,MAX_TRUST_BYTES),
        expected_sha256=trust_manifest_sha256,key_id=key_id,artifact_kind=KIND)
    if trusted["owner"]!=receipt["attestor_id"]: raise ValueError("revocation_head_attestor_owner_mismatch")
    attested=_time(receipt["attested_at"]); expires=_time(receipt["valid_until"])
    if attested>now or (require_current and expires<=now) or expires<=attested or (expires-attested).total_seconds()>MAX_VALIDITY_SECONDS:
        raise ValueError("revocation_head_expired_or_invalid_window")
    return receipt,key_id

def verify_head(receipt_path:Path,signature_path:Path,public_key_path:Path,trust_manifest_path:Path,
                trust_manifest_sha256:str,registry_report:dict,*,identity_authority_key_id:str,
                previous_receipt_path:Path|None=None,previous_signature_path:Path|None=None,
                previous_registry_report:dict|None=None,now:datetime|None=None)->dict:
    instant=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    receipt,key_id=_verify_one(receipt_path,signature_path,public_key_path,trust_manifest_path,trust_manifest_sha256,instant)
    if key_id==identity_authority_key_id: raise ValueError("revocation_head_requires_distinct_identity_authority_key")
    if (registry_report.get("snapshot_fresh") is not True or receipt["identity_authority_id"]!=registry_report["identity_authority_id"]
            or receipt["registry_sha256"]!=registry_report["receipt_sha256"]
            or receipt["registry_sequence"]!=registry_report["registry_sequence"]
            or receipt["previous_registry_sha256"]!=registry_report.get("previous_registry_sha256")):
        raise ValueError("revocation_head_does_not_bind_verified_registry")
    if receipt["registry_sequence"]==1:
        if receipt["previous_head_receipt_sha256"] is not None or previous_receipt_path is not None or previous_signature_path is not None:
            raise ValueError("revocation_head_initial_predecessor_invalid")
    else:
        if (previous_receipt_path is None or previous_signature_path is None or receipt["previous_head_receipt_sha256"] is None):
            raise ValueError("revocation_head_predecessor_required")
        previous,previous_key_id=_verify_one(previous_receipt_path,previous_signature_path,public_key_path,
            trust_manifest_path,trust_manifest_sha256,instant,require_current=False)
        if previous_key_id!=key_id: raise ValueError("revocation_head_signer_changed_without_rotation_protocol")
        if (previous["registry_sequence"]+1!=receipt["registry_sequence"]
                or previous["receipt_sha256"]!=receipt["previous_head_receipt_sha256"]
                or previous["registry_sha256"]!=receipt["previous_registry_sha256"]
                or previous["identity_authority_id"]!=receipt["identity_authority_id"]
                or registry_report.get("previous_registry_sha256")!=previous["registry_sha256"]):
            raise ValueError("revocation_head_successor_chain_mismatch")
        if previous_registry_report is not None and (
                previous_registry_report.get("receipt_sha256")!=previous["registry_sha256"]
                or previous_registry_report.get("registry_sequence")!=previous["registry_sequence"]
                or previous_registry_report.get("identity_authority_id")!=previous["identity_authority_id"]):
            raise ValueError("revocation_head_predecessor_registry_report_mismatch")
    return {"valid_receipt":True,"receipt_type":KIND,"receipt_id":receipt["receipt_id"],
        "receipt_sha256":receipt["receipt_sha256"],"registry_sha256":receipt["registry_sha256"],
        "registry_sequence":receipt["registry_sequence"],"previous_head_receipt_sha256":receipt["previous_head_receipt_sha256"],
        "attestor_id":receipt["attestor_id"],"attestor_key_id":key_id,"valid_until":receipt["valid_until"],"attestation_current":True,
        "succession_verified":True,"latest_head_independently_verified":False,
        "rollback_protection_independently_verified":False,"authorization_changed":False,"production_access_granted":False}

def main(argv:list[str]|None=None)->int:
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest="command",required=True)
    create=sub.add_parser("create"); create.add_argument("--registry-report",type=Path,required=True); create.add_argument("--attestor-id",required=True); create.add_argument("--trust-manifest-sha256",required=True); create.add_argument("--previous-receipt",type=Path); create.add_argument("--output",type=Path,required=True)
    sign=sub.add_parser("sign"); sign.add_argument("--receipt",type=Path,required=True); sign.add_argument("--private-key",type=Path,required=True); sign.add_argument("--output",type=Path,required=True)
    verify=sub.add_parser("verify"); verify.add_argument("--registry-report",type=Path,required=True); verify.add_argument("--receipt",type=Path,required=True); verify.add_argument("--signature",type=Path,required=True); verify.add_argument("--public-key",type=Path,required=True); verify.add_argument("--trust-manifest",type=Path,required=True); verify.add_argument("--trust-manifest-sha256",required=True); verify.add_argument("--previous-registry-report",type=Path); verify.add_argument("--previous-receipt",type=Path); verify.add_argument("--previous-signature",type=Path)
    a=p.parse_args(argv)
    try:
        if a.command=="create":
            prior=decode_unique_json(read_file(a.previous_receipt,MAX_BYTES).decode()) if a.previous_receipt else None
            value=create_head(json.loads(a.registry_report.read_text()),attestor_id=a.attestor_id,trust_manifest_sha256=a.trust_manifest_sha256,previous_receipt=prior)
            atomic_create_artifact(a.output,(json.dumps(value,sort_keys=True,indent=2)+"\n").encode(),mode=0o600)
            result={"created":True,"registry_sequence":value["registry_sequence"],"registry_sha256":value["registry_sha256"]}
        elif a.command=="sign": result=sign_head(a.receipt,a.private_key)
        else:
            registry=json.loads(a.registry_report.read_text())
            previous_registry=json.loads(a.previous_registry_report.read_text()) if a.previous_registry_report else None
            result=verify_head(a.receipt,a.signature,a.public_key,a.trust_manifest,a.trust_manifest_sha256,
                registry,identity_authority_key_id=registry["signer_key_id"],
                previous_receipt_path=a.previous_receipt,previous_signature_path=a.previous_signature,
                previous_registry_report=previous_registry)
    except Exception as exc: print(json.dumps({"status":"blocked","error":str(exc)},sort_keys=True)); return 2
    print(json.dumps(result,sort_keys=True)); return 0

if __name__=="__main__": raise SystemExit(main())
