#!/usr/bin/env python3
"""Create, sign, and verify tenant-scoped Lab 09 proposal decisions."""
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
from scripts.propose_lab09_calibration import create_proposal
from scripts.verify_external_governance_receipt import verify_receipt
from services.common.strict_json import decode_unique_json

KIND="lab09_configuration_proposal_acceptance"
SCHEMA=ROOT/"vision/schemas/lab09-configuration-proposal-acceptance-v1.schema.json"
DOMAIN=b"aetherstack-external-governance-receipt-v1\0"+KIND.encode()+b"\0"

def _schema(): return decode_unique_json(SCHEMA.read_text(encoding="utf-8"))

def _recompute_proposal(proposal_path:Path,estimate_path:Path,input_path:Path,source_root:Path,
    calibration_receipt_path:Path,calibration_signature_path:Path,calibration_public_key_path:Path,
    calibration_trust_manifest_path:Path,calibration_trust_manifest_sha256:str,calibration_packet_path:Path)->dict:
    value=decode_unique_json(read_file(proposal_path,MAX_BYTES).decode())
    rebuilt=create_proposal(estimate_path,input_path,source_root,calibration_receipt_path,calibration_signature_path,
        calibration_public_key_path,calibration_trust_manifest_path,calibration_trust_manifest_sha256,
        calibration_packet_path,proposal_id=value["proposal_id"])
    if rebuilt!=value: raise ValueError("proposal_does_not_match_accepted_source_pins")
    return value

def create_acceptance(proposal_path:Path,estimate_path:Path,input_path:Path,source_root:Path,
    calibration_receipt_path:Path,calibration_signature_path:Path,calibration_public_key_path:Path,
    calibration_trust_manifest_path:Path,calibration_trust_manifest_sha256:str,calibration_packet_path:Path,
    operator_public_key_path:Path,identity_binding_receipt_path:Path,identity_binding_signature_path:Path,
    identity_authority_public_key_path:Path,identity_trust_manifest_path:Path,identity_trust_manifest_sha256:str,
    revocation_registry_receipt_path:Path,revocation_registry_signature_path:Path,*,
    tenant_id:str,operator_id:str,operator_role_claim:str,disposition:str,rationale:str,
    trust_manifest_sha256:str,receipt_id:str,supersedes_receipt_sha256:str|None=None)->dict:
    proposal=_recompute_proposal(proposal_path,estimate_path,input_path,source_root,calibration_receipt_path,
        calibration_signature_path,calibration_public_key_path,calibration_trust_manifest_path,
        calibration_trust_manifest_sha256,calibration_packet_path)
    operator_binding=verify_receipt(identity_binding_receipt_path,identity_binding_signature_path,
        identity_authority_public_key_path,identity_trust_manifest_path,identity_trust_manifest_sha256,
        subject_public_key_path=operator_public_key_path,revocation_registry_receipt_path=revocation_registry_receipt_path,
        revocation_registry_signature_path=revocation_registry_signature_path)
    if (operator_binding.get("receipt_type")!="operator_key_identity_binding"
            or operator_binding.get("subject_id")!=operator_id
            or operator_binding.get("tenant_namespace")!=hashlib.sha256(tenant_id.encode("utf-8")).hexdigest()
            or operator_binding.get("role")!=operator_role_claim):
        raise ValueError("lab09_operator_identity_binding_mismatch")
    value={"schema":"aetherstack.lab09-configuration-proposal-acceptance/1","receipt_id":receipt_id,
      "proposal_id":proposal["proposal_id"],"proposal_sha256":proposal["proposal_sha256"],"tenant_id":tenant_id,
      "operator_id":operator_id,"operator_role_claim":operator_role_claim,
      "reviewed_at":datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),"disposition":disposition,
      "rationale":rationale,"supersedes_receipt_sha256":supersedes_receipt_sha256,
      "trust_manifest_sha256":trust_manifest_sha256}
    value["receipt_sha256"]=canonical_digest(value)
    Draft202012Validator(_schema(),format_checker=FormatChecker()).validate(value)
    return value

def sign_acceptance(receipt_path:Path,private_key_path:Path)->dict:
    receipt=decode_unique_json(read_file(receipt_path,MAX_BYTES).decode())
    Draft202012Validator(_schema(),format_checker=FormatChecker()).validate(receipt)
    if canonical_digest({k:v for k,v in receipt.items() if k!="receipt_sha256"})!=receipt["receipt_sha256"]:
        raise ValueError("proposal_acceptance_receipt_digest_mismatch")
    key=serialization.load_pem_private_key(read_file(private_key_path,MAX_KEY_BYTES),password=None)
    if not isinstance(key,Ed25519PrivateKey): raise ValueError("proposal_acceptance_requires_ed25519_private_key")
    der=key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    return {"schema":"aetherstack.external-governance-receipt-signature/1","algorithm":"Ed25519",
      "artifact_kind":KIND,"artifact_sha256":receipt["receipt_sha256"],
      "key_id":hashlib.sha256(der).hexdigest(),
      "signature_base64":base64.b64encode(key.sign(DOMAIN+receipt["receipt_sha256"].encode())).decode()}

def verify_acceptance(receipt_path:Path,signature_path:Path,public_key_path:Path,trust_manifest_path:Path,
    trust_manifest_sha256:str,proposal_path:Path,estimate_path:Path,input_path:Path,source_root:Path,
    calibration_receipt_path:Path,calibration_signature_path:Path,calibration_public_key_path:Path,
    calibration_trust_manifest_path:Path,calibration_trust_manifest_sha256:str,calibration_packet_path:Path,
    identity_binding_receipt_path:Path,identity_binding_signature_path:Path,identity_authority_public_key_path:Path,
    identity_trust_manifest_path:Path,identity_trust_manifest_sha256:str,
    revocation_registry_receipt_path:Path,revocation_registry_signature_path:Path)->dict:
    result=verify_receipt(receipt_path,signature_path,public_key_path,trust_manifest_path,trust_manifest_sha256,
      lab09_acceptance_proposal_path=proposal_path,lab09_acceptance_estimate_path=estimate_path,
      lab09_acceptance_input_path=input_path,lab09_acceptance_source_root=source_root,
      lab09_acceptance_calibration_receipt_path=calibration_receipt_path,
      lab09_acceptance_calibration_signature_path=calibration_signature_path,
      lab09_acceptance_calibration_public_key_path=calibration_public_key_path,
      lab09_acceptance_calibration_trust_manifest_path=calibration_trust_manifest_path,
      lab09_acceptance_calibration_trust_manifest_sha256=calibration_trust_manifest_sha256,
      lab09_acceptance_calibration_packet_path=calibration_packet_path,
      lab09_acceptance_identity_binding_receipt_path=identity_binding_receipt_path,
      lab09_acceptance_identity_binding_signature_path=identity_binding_signature_path,
      lab09_acceptance_identity_authority_public_key_path=identity_authority_public_key_path,
      lab09_acceptance_identity_trust_manifest_path=identity_trust_manifest_path,
      lab09_acceptance_identity_trust_manifest_sha256=identity_trust_manifest_sha256,
      lab09_acceptance_revocation_registry_receipt_path=revocation_registry_receipt_path,
      lab09_acceptance_revocation_registry_signature_path=revocation_registry_signature_path)
    if result.get("receipt_type")!=KIND: raise ValueError("not_a_lab09_configuration_proposal_acceptance")
    return result

def _write(path:Path,value:dict):
    from scripts.safe_artifact import atomic_create_artifact
    atomic_create_artifact(path,(json.dumps(value,sort_keys=True,indent=2)+"\n").encode(),mode=0o600)

def _inputs(p):
    fields=("proposal","estimate","input","receipt","signature","reviewer-public-key","reviewer-trust-manifest","reviewer-packet")
    for field in fields: p.add_argument("--"+field,required=True,type=Path)
    p.add_argument("--source-root",required=True,type=Path)
    p.add_argument("--reviewer-trust-manifest-sha256",required=True)
    for name in ("identity-binding","identity-binding-signature","identity-authority-public-key","identity-trust-manifest","revocation-registry","revocation-registry-signature"):
        p.add_argument("--"+name,required=True,type=Path)
    p.add_argument("--identity-trust-manifest-sha256",required=True)

def main()->int:
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest="command",required=True)
    c=sub.add_parser("create"); _inputs(c)
    c.add_argument("--tenant-id",required=True); c.add_argument("--operator-id",required=True)
    c.add_argument("--operator-role-claim",choices=("decision_owner","trial_owner","data_steward"),required=True)
    c.add_argument("--disposition",choices=("accepted","changes_requested"),required=True); c.add_argument("--rationale",required=True)
    c.add_argument("--trust-manifest-sha256",required=True); c.add_argument("--receipt-id",required=True)
    c.add_argument("--operator-public-key",required=True,type=Path)
    c.add_argument("--supersedes-receipt-sha256"); c.add_argument("--output",required=True,type=Path)
    s=sub.add_parser("sign"); s.add_argument("receipt",type=Path); s.add_argument("--private-key",required=True,type=Path); s.add_argument("--output",required=True,type=Path)
    v=sub.add_parser("verify"); _inputs(v)
    v.add_argument("--acceptance-receipt",required=True,type=Path); v.add_argument("--acceptance-signature",required=True,type=Path)
    v.add_argument("--acceptance-public-key",required=True,type=Path)
    v.add_argument("--acceptance-trust-manifest",required=True,type=Path); v.add_argument("--acceptance-trust-manifest-sha256",required=True)
    a=p.parse_args()
    try:
      if a.command=="create":
        value=create_acceptance(a.proposal,a.estimate,a.input,a.source_root,a.receipt,a.signature,a.reviewer_public_key,
          a.reviewer_trust_manifest,a.reviewer_trust_manifest_sha256,a.reviewer_packet,tenant_id=a.tenant_id,
          operator_public_key_path=a.operator_public_key,identity_binding_receipt_path=a.identity_binding,
          identity_binding_signature_path=a.identity_binding_signature,identity_authority_public_key_path=a.identity_authority_public_key,
          identity_trust_manifest_path=a.identity_trust_manifest,identity_trust_manifest_sha256=a.identity_trust_manifest_sha256,
          revocation_registry_receipt_path=a.revocation_registry,revocation_registry_signature_path=a.revocation_registry_signature,
          operator_id=a.operator_id,operator_role_claim=a.operator_role_claim,disposition=a.disposition,rationale=a.rationale,
          trust_manifest_sha256=a.trust_manifest_sha256,receipt_id=a.receipt_id,
          supersedes_receipt_sha256=a.supersedes_receipt_sha256); _write(a.output,value)
        result={"created":True,"receipt_sha256":value["receipt_sha256"],"recommendation_activation_eligible":False}
      elif a.command=="sign":
        value=sign_acceptance(a.receipt,a.private_key); _write(a.output,value); result={"signed":True,"key_id":value["key_id"],"production_access_granted":False}
      else:
        result=verify_acceptance(a.acceptance_receipt,a.acceptance_signature,a.acceptance_public_key,
          a.acceptance_trust_manifest,a.acceptance_trust_manifest_sha256,
          a.proposal,a.estimate,a.input,a.source_root,a.receipt,a.signature,a.reviewer_public_key,
          a.reviewer_trust_manifest,a.reviewer_trust_manifest_sha256,a.reviewer_packet,a.identity_binding,
          a.identity_binding_signature,a.identity_authority_public_key,a.identity_trust_manifest,a.identity_trust_manifest_sha256,
          a.revocation_registry,a.revocation_registry_signature)
      print(json.dumps(result,sort_keys=True)); return 0
    except Exception as exc:
      print(json.dumps({"valid_receipt":False,"error":str(exc),"recommendation_activation_eligible":False,
        "held_out_execution_authorized":False,"production_access_granted":False},sort_keys=True)); return 2
if __name__=="__main__": raise SystemExit(main())
