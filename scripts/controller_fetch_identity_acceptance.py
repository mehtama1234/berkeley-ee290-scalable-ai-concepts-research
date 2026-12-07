#!/usr/bin/env python3
"""Create and sign an expiring identity-owner acceptance for the read-only controller fetcher."""
from __future__ import annotations
import argparse, base64, hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from jsonschema import Draft202012Validator, FormatChecker
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_registry_checkpoint import MAX_BYTES, MAX_KEY_BYTES, canonical_digest, read_file
from scripts.safe_artifact import atomic_create_artifact
from services.common.strict_json import decode_unique_json
KIND="controller_fetch_identity_acceptance"
DOMAIN=f"aetherstack-external-governance-receipt-v1\0{KIND}\0".encode()
SCHEMA_PATH=ROOT/"vision/schemas/controller-fetch-identity-acceptance-v1.schema.json"

def create_receipt(*,receipt_id,environment_id,reviewer_id,issuer,jwks_url,audience,service_subject,
                   tenant_namespace,revocation_runbook_version,revocation_runbook_path,trust_manifest_sha256,
                   expires_at,rationale,supersedes_receipt_sha256=None):
    value={"schema":"aetherstack.controller-fetch-identity-acceptance/1","receipt_id":receipt_id.strip(),
      "environment_id":environment_id.strip(),"reviewer_id":reviewer_id.strip(),"reviewer_role":"platform_identity_owner",
      "issuer":issuer.strip(),"jwks_url":jwks_url.strip(),"audience":audience.strip(),
      "service_subject":service_subject.strip(),"tenant_namespace":tenant_namespace,
      "roles":["aetherstack:read"],"max_token_lifetime_seconds":300,
      "revocation_runbook_version":revocation_runbook_version.strip(),
      "revocation_runbook_sha256":hashlib.sha256(read_file(revocation_runbook_path,MAX_BYTES)).hexdigest(),
      "reviewed_at":datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),"expires_at":expires_at,
      "rationale":rationale.strip(),"trust_manifest_sha256":trust_manifest_sha256,
      "supersedes_receipt_sha256":supersedes_receipt_sha256}
    value["receipt_sha256"]=canonical_digest(value)
    schema=decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator(schema,format_checker=FormatChecker()).validate(value)
    expiry=datetime.fromisoformat(expires_at.replace("Z","+00:00"))
    if expiry.tzinfo is None or expiry<=datetime.now(timezone.utc) or (expiry-datetime.now(timezone.utc)).total_seconds()>90*86400:
        raise ValueError("controller_identity_acceptance_expiry_must_be_within_90_days")
    return value

def sign_receipt(receipt_path:Path,private_key_path:Path):
    receipt=decode_unique_json(read_file(receipt_path,MAX_BYTES).decode("utf-8"))
    schema=decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator(schema,format_checker=FormatChecker()).validate(receipt)
    if canonical_digest({k:v for k,v in receipt.items() if k!="receipt_sha256"})!=receipt["receipt_sha256"]:
        raise ValueError("controller_identity_acceptance_digest_mismatch")
    key=serialization.load_pem_private_key(read_file(private_key_path,MAX_KEY_BYTES),password=None)
    if not isinstance(key,Ed25519PrivateKey): raise ValueError("controller_identity_acceptance_requires_ed25519")
    der=key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    return {"schema":"aetherstack.external-governance-receipt-signature/1","algorithm":"Ed25519",
      "artifact_kind":KIND,"artifact_sha256":receipt["receipt_sha256"],"key_id":hashlib.sha256(der).hexdigest(),
      "signature_base64":base64.b64encode(key.sign(DOMAIN+receipt["receipt_sha256"].encode())).decode()}

def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest="command",required=True)
    c=sub.add_parser("create")
    for name in ("receipt-id","environment-id","reviewer-id","issuer","jwks-url","audience","service-subject","tenant-namespace","revocation-runbook-version","revocation-runbook","trust-manifest-sha256","expires-at","rationale"):
        c.add_argument(f"--{name}",required=True,type=Path if name=="revocation-runbook" else str)
    c.add_argument("--supersedes-receipt-sha256"); c.add_argument("--output",required=True,type=Path)
    s=sub.add_parser("sign"); s.add_argument("receipt",type=Path); s.add_argument("--private-key",required=True,type=Path); s.add_argument("--output",required=True,type=Path)
    a=p.parse_args()
    try:
        if a.command=="create":
            value=create_receipt(receipt_id=a.receipt_id,environment_id=a.environment_id,reviewer_id=a.reviewer_id,
              issuer=a.issuer,jwks_url=a.jwks_url,audience=a.audience,service_subject=a.service_subject,
              tenant_namespace=a.tenant_namespace,revocation_runbook_version=a.revocation_runbook_version,
              revocation_runbook_path=a.revocation_runbook,trust_manifest_sha256=a.trust_manifest_sha256,
              expires_at=a.expires_at,rationale=a.rationale,supersedes_receipt_sha256=a.supersedes_receipt_sha256)
        else: value=sign_receipt(a.receipt,a.private_key)
        atomic_create_artifact(a.output,(json.dumps(value,sort_keys=True,indent=2)+"\n").encode(),mode=0o600)
    except Exception as exc: print(json.dumps({"ok":False,"error":str(exc)},sort_keys=True)); return 2
    print(json.dumps({"ok":True,"receipt_sha256":value.get("receipt_sha256",value.get("artifact_sha256")),"production_access_granted":False},sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
