#!/usr/bin/env python3
"""Inventory exact recovery files under one package root."""
from __future__ import annotations
import argparse, json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_recovery_package import build_manifest
from scripts.safe_artifact import atomic_create_artifact

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--package-root",required=True,type=Path); p.add_argument("--output",required=True,type=Path)
    roles=("registry-snapshot","checkpoint","checkpoint-signature","checkpoint-public-key","checkpoint-trust-manifest","retention-receipt","retention-signature","custodian-public-key","custodian-trust-manifest","acceptance-receipt","acceptance-signature")
    for role in roles: p.add_argument("--"+role,type=Path,required=role not in {"acceptance-receipt","acceptance-signature"})
    p.add_argument("--checkpoint-trust-manifest-sha256",required=True); p.add_argument("--custodian-trust-manifest-sha256",required=True); a=p.parse_args()
    files={arg.replace("-","_"):getattr(a,arg.replace("-","_")) for arg in roles if getattr(a,arg.replace("-","_")) is not None}
    try:
        output=a.output.absolute(); output.relative_to(a.package_root.resolve(strict=True))
        manifest=build_manifest(a.package_root,files,a.checkpoint_trust_manifest_sha256,a.custodian_trust_manifest_sha256)
        content=(json.dumps(manifest,sort_keys=True,indent=2)+"\n").encode(); atomic_create_artifact(a.output,content,mode=0o600)
    except Exception as exc: print(json.dumps({"created":False,"error":str(exc)},sort_keys=True)); return 2
    print(json.dumps({"created":True,"package_manifest_sha256":manifest["package_manifest_sha256"],"checkpoint_sha256":manifest["checkpoint_sha256"],"registry_sha256":manifest["registry_sha256"],"authorization_changed":False},sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
