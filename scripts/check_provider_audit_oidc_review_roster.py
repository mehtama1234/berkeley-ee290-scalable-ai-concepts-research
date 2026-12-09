#!/usr/bin/env python3
"""Preflight a pinned OIDC reviewer roster without asserting human identity proof."""
from __future__ import annotations
import argparse, hashlib, json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from app.backend.auth import AuthConfig, AuthConfigurationError
from app.backend.oidc_review_bindings import load_provider_audit_oidc_roster
from scripts.decision_review_registry_checkpoint import read_file, MAX_BYTES

def main()->int:
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument("roster",type=Path)
    parser.add_argument("--issuer",required=True); parser.add_argument("--audience",required=True)
    parser.add_argument("--sha256",required=True); args=parser.parse_args()
    try:
        raw=read_file(args.roster,MAX_BYTES).decode("utf-8")
        roster,digest=load_provider_audit_oidc_roster(AuthConfig(mode="oidc_api",issuer=args.issuer,
            audience=args.audience,jwks_url=args.issuer.rstrip("/")+"/jwks"),raw=raw,pinned_sha256=args.sha256)
        report={"valid_roster":True,"roster_id":roster["roster_id"],"issuer":roster["issuer"],
            "audience":roster["audience"],"roster_sha256":digest,"reviewer_binding_count":len(roster["bindings"]),
            "independent_pin_origin_verified":False,"production_access_granted":False,"deployment_triggered":False}
    except (OSError,UnicodeDecodeError,AuthConfigurationError,ValueError):
        report={"valid_roster":False,"error":"provider_audit_oidc_roster_preflight_failed",
            "independent_pin_origin_verified":False,"production_access_granted":False,"deployment_triggered":False}
    print(json.dumps(report,sort_keys=True)); return 0 if report["valid_roster"] else 3
if __name__=="__main__": raise SystemExit(main())
