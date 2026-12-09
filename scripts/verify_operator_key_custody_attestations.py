#!/usr/bin/env python3
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.operator_key_custody_attestations import verify_handoff_attestations
p=argparse.ArgumentParser(description=__doc__); p.add_argument("handoff",type=Path); p.add_argument("--evidence-root",required=True,type=Path)
for name in ("custody-receipt","custody-signature","custody-signer-public-key","custody-trust-manifest","custody-trust-manifest-sha256","custody-subject-public-key","custody-control-id","restore-receipt","restore-signature","restore-signer-public-key","restore-trust-manifest","restore-trust-manifest-sha256","encrypted-package"):
 p.add_argument("--"+name,required=True)
a=p.parse_args()
try:
 r=verify_handoff_attestations(a.handoff,a.evidence_root,custody_receipt_ref=a.custody_receipt,custody_signature_ref=a.custody_signature,custody_signer_public_key_ref=a.custody_signer_public_key,custody_trust_manifest_ref=a.custody_trust_manifest,custody_trust_manifest_sha256=a.custody_trust_manifest_sha256,custody_subject_public_key_ref=a.custody_subject_public_key,custody_control_id=a.custody_control_id,restore_receipt_ref=a.restore_receipt,restore_signature_ref=a.restore_signature,restore_signer_public_key_ref=a.restore_signer_public_key,restore_trust_manifest_ref=a.restore_trust_manifest,restore_trust_manifest_sha256=a.restore_trust_manifest_sha256,encrypted_package_ref=a.encrypted_package)
 print(json.dumps(r,sort_keys=True))
except Exception as e: print(json.dumps({"valid_handoff":False,"error":str(e),"production_key_custody_ready":False,"production_access_granted":False},sort_keys=True)); raise SystemExit(2)
