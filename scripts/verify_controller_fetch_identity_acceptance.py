#!/usr/bin/env python3
"""Verify signed operator acceptance for a tenant-scoped read-only controller OIDC identity."""
from __future__ import annotations
import argparse, hashlib, json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_registry_checkpoint import MAX_BYTES, read_file
from scripts.verify_external_governance_receipt import verify_receipt
from services.common.strict_json import decode_unique_json

def verify(*,receipt_path,signature_path,public_key_path,trust_manifest_path,trust_manifest_sha256,
           revocation_runbook_path,revocation_runbook_version,environment_id,issuer,jwks_url,audience,
           service_subject,tenant_id):
    receipt=decode_unique_json(read_file(receipt_path,MAX_BYTES).decode("utf-8"))
    if not isinstance(receipt,dict): raise ValueError("controller_fetch_identity_receipt_must_be_object")
    auth=verify_receipt(receipt_path,signature_path,public_key_path,trust_manifest_path,trust_manifest_sha256)
    expected={"environment_id":environment_id,"issuer":issuer,"jwks_url":jwks_url,"audience":audience,
      "service_subject":service_subject,"tenant_namespace":hashlib.sha256(tenant_id.encode()).hexdigest(),
      "roles":["aetherstack:read"],"max_token_lifetime_seconds":300,
      "revocation_runbook_version":revocation_runbook_version,
      "revocation_runbook_sha256":hashlib.sha256(read_file(revocation_runbook_path,MAX_BYTES)).hexdigest(),
      "trust_manifest_sha256":trust_manifest_sha256}
    if any(receipt.get(k)!=v for k,v in expected.items()):
        raise ValueError("controller_fetch_identity_acceptance_configuration_mismatch")
    if auth.get("acceptance_current") is not True: raise ValueError("controller_fetch_identity_acceptance_expired")
    return {"valid_receipt":True,"controller_fetch_identity_accepted":True,"status":"verified_current",
      "receipt_id":auth["receipt_id"],"receipt_sha256":auth["receipt_sha256"],
      "reviewer_id":auth["reviewer_id"],"reviewed_at":auth["reviewed_at"],"expires_at":auth["expires_at"],
      **expected,"signature_verified":True,"trust_manifest_verified":True,
      "authorization_changed":False,"production_access_granted":False,"deployment_triggered":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("receipt","signature","public-key","trust-manifest","revocation-runbook"):
        p.add_argument(f"--{name}",required=True,type=Path)
    for name in ("trust-manifest-sha256","revocation-runbook-version","environment-id","issuer","jwks-url","audience","service-subject","tenant-id"):
        p.add_argument(f"--{name}",required=True)
    a=p.parse_args()
    try:
        result=verify(receipt_path=a.receipt,signature_path=a.signature,public_key_path=a.public_key,
          trust_manifest_path=a.trust_manifest,trust_manifest_sha256=a.trust_manifest_sha256,
          revocation_runbook_path=a.revocation_runbook,revocation_runbook_version=a.revocation_runbook_version,
          environment_id=a.environment_id,issuer=a.issuer,jwks_url=a.jwks_url,audience=a.audience,
          service_subject=a.service_subject,tenant_id=a.tenant_id)
    except Exception as exc: print(json.dumps({"valid_receipt":False,"controller_fetch_identity_accepted":False,"error":str(exc)},sort_keys=True)); return 2
    print(json.dumps(result,sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
