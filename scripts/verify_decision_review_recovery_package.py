#!/usr/bin/env python3
"""Validate a recovery-package inventory and optionally restore its verified snapshot."""
from __future__ import annotations
import argparse, json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_recovery_package import verify_manifest
from scripts.restore_decision_review_registry import restore_registry

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("manifest",type=Path)
    p.add_argument("--checkpoint-trust-manifest-sha256",required=True); p.add_argument("--custodian-trust-manifest-sha256",required=True)
    p.add_argument("--restore-to",type=Path); a=p.parse_args()
    try:
        manifest,files=verify_manifest(a.manifest,a.checkpoint_trust_manifest_sha256,a.custodian_trust_manifest_sha256)
        report={"valid_package":True,"package_manifest_sha256":manifest["package_manifest_sha256"],
                "checkpoint_sha256":manifest["checkpoint_sha256"],"registry_sha256":manifest["registry_sha256"],
                "roles_verified":sorted(files),"restore_performed":False,
                "authorization_changed":False}
        if a.restore_to is not None:
            report=restore_registry(
                files["registry_snapshot"],files["checkpoint"],a.restore_to,
                checkpoint_signature_path=files["checkpoint_signature"],
                checkpoint_public_key_path=files["checkpoint_public_key"],
                checkpoint_trust_manifest_path=files["checkpoint_trust_manifest"],
                checkpoint_trust_manifest_sha256=a.checkpoint_trust_manifest_sha256,
                retention_receipt_path=files["retention_receipt"],
                retention_signature_path=files["retention_signature"],
                custodian_public_key_path=files["custodian_public_key"],
                custodian_trust_manifest_path=files["custodian_trust_manifest"],
                custodian_trust_manifest_sha256=a.custodian_trust_manifest_sha256,
            )
            report.update({"valid_package":True,"package_manifest_sha256":manifest["package_manifest_sha256"],
                           "roles_verified":sorted(files),"restore_performed":True})
    except Exception as exc: print(json.dumps({"valid_package":False,"error":str(exc)},sort_keys=True)); return 2
    print(json.dumps(report,sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
