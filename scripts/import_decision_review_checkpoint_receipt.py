#!/usr/bin/env python3
"""Import and verify an external custodian's signed checkpoint acceptance receipt."""
from __future__ import annotations
import argparse, base64, binascii, hashlib, json
from pathlib import Path
import sys
from jsonschema import Draft202012Validator
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_registry_checkpoint import read_file, verify_checkpoint, canonical_digest, MAX_BYTES, MAX_KEY_BYTES, MAX_TRUST_BYTES
from scripts.verify_trial_readiness_export import verify_trust_manifest
from services.common.strict_json import decode_unique_json
KIND="decision_review_checkpoint_acceptance_receipt"

def import_receipt(receipt_path:Path, receipt_signature_path:Path, custodian_public_key_path:Path,
                   checkpoint_path:Path, checkpoint_signature_path:Path, checkpoint_public_key_path:Path,
                   registry_path:Path, trust_manifest_path:Path, trust_manifest_sha256:str,
                   checkpoint_trust_manifest_path:Path|None=None,
                   checkpoint_trust_manifest_sha256:str|None=None)->dict:
    if bool(checkpoint_trust_manifest_path)!=bool(checkpoint_trust_manifest_sha256):
        raise ValueError("checkpoint trust manifest and pin must be supplied together")
    checkpoint_trust_path=checkpoint_trust_manifest_path or trust_manifest_path
    checkpoint_trust_pin=checkpoint_trust_manifest_sha256 or trust_manifest_sha256
    cp_report=verify_checkpoint(checkpoint_path,checkpoint_signature_path,checkpoint_public_key_path,
                                registry_path,checkpoint_trust_path,checkpoint_trust_pin)
    cp=decode_unique_json(read_file(checkpoint_path,MAX_BYTES).decode())
    cp_signature_bytes=read_file(checkpoint_signature_path,MAX_BYTES)
    receipt=decode_unique_json(read_file(receipt_path,MAX_BYTES).decode())
    schema=decode_unique_json((ROOT/"vision/schemas/decision-review-checkpoint-acceptance-receipt-v1.schema.json").read_text())
    Draft202012Validator(schema).validate(receipt)
    observed=canonical_digest({key:value for key,value in receipt.items() if key!="receipt_sha256"})
    if observed!=receipt["receipt_sha256"]: raise ValueError("receipt_sha256_mismatch")
    if (receipt["checkpoint_sha256"]!=cp["checkpoint_sha256"]
            or receipt["checkpoint_signature_sha256"]!=hashlib.sha256(cp_signature_bytes).hexdigest()
            or receipt["registry_sha256"]!=cp["registry_sha256"]
            or receipt["entry_count"]!=cp["entry_count"]):
        raise ValueError("receipt_does_not_bind_verified_checkpoint")
    if receipt["custodian_id"]==cp["checkpoint_owner_id"]:
        raise ValueError("checkpoint_custodian_must_be_distinct_from_checkpoint_owner")
    envelope=decode_unique_json(read_file(receipt_signature_path,MAX_BYTES).decode())
    sig_schema=decode_unique_json((ROOT/"vision/schemas/decision-review-checkpoint-acceptance-signature-v1.schema.json").read_text())
    Draft202012Validator(sig_schema).validate(envelope)
    if envelope["artifact_kind"]!=KIND or envelope["artifact_sha256"]!=receipt["receipt_sha256"]:
        raise ValueError("receipt_signature_does_not_bind_receipt")
    key=serialization.load_pem_public_key(read_file(custodian_public_key_path,MAX_KEY_BYTES))
    if not isinstance(key,Ed25519PublicKey): raise ValueError("receipt_requires_ed25519_public_key")
    der=key.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id=hashlib.sha256(der).hexdigest()
    if key_id!=envelope["key_id"]: raise ValueError("receipt_signature_key_id_mismatch")
    if key_id==cp_report["checkpoint_signer_key_id"]: raise ValueError("custodian_and_checkpoint_owner_must_use_distinct_keys")
    try:
        signature=base64.b64decode(envelope["signature_base64"],validate=True)
        message=f"aetherstack-decision-review-checkpoint-acceptance-signature-v1\0{KIND}\0{receipt['receipt_sha256']}".encode()
        key.verify(signature,message)
    except (binascii.Error,ValueError): raise ValueError("receipt_signature_base64_malformed") from None
    except InvalidSignature: raise ValueError("custodian_receipt_signature_invalid") from None
    trust=verify_trust_manifest(read_file(trust_manifest_path,MAX_TRUST_BYTES),expected_sha256=trust_manifest_sha256,
                                key_id=key_id,artifact_kind=KIND)
    if trust["owner"]!=receipt["custodian_id"]: raise ValueError("pinned_signer_owner_does_not_match_custodian_id")
    return {
        "valid_receipt":True,"receipt_sha256":receipt["receipt_sha256"],"receipt_id":receipt["receipt_id"],
        "custodian_id":receipt["custodian_id"],"acceptance_reference":receipt["acceptance_reference"],
        "checkpoint_sha256":cp["checkpoint_sha256"],"registry_sha256":cp["registry_sha256"],
        "entry_count":cp["entry_count"],"custodian_identity_authenticated":True,
        "external_receipt_claim_verified":True,"external_storage_independently_observed":False,
        "authorization_changed":False,"data_rights_verified":False,
        "held_out_execution_authorized":False,"production_access_granted":False,
    }

def main()->int:
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("receipt",type=Path); p.add_argument("--receipt-signature",required=True,type=Path); p.add_argument("--custodian-public-key",required=True,type=Path)
    p.add_argument("--checkpoint",required=True,type=Path); p.add_argument("--checkpoint-signature",required=True,type=Path); p.add_argument("--checkpoint-public-key",required=True,type=Path)
    p.add_argument("--checkpoint-trust-manifest",type=Path); p.add_argument("--checkpoint-trust-manifest-sha256")
    p.add_argument("--registry",required=True,type=Path); p.add_argument("--trust-manifest",required=True,type=Path); p.add_argument("--trust-manifest-sha256",required=True); a=p.parse_args()
    try: report=import_receipt(a.receipt,a.receipt_signature,a.custodian_public_key,a.checkpoint,a.checkpoint_signature,a.checkpoint_public_key,a.registry,a.trust_manifest,a.trust_manifest_sha256,a.checkpoint_trust_manifest,a.checkpoint_trust_manifest_sha256)
    except Exception as exc: print(json.dumps({"valid_receipt":False,"error":str(exc)},sort_keys=True)); return 2
    print(json.dumps(report,sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
