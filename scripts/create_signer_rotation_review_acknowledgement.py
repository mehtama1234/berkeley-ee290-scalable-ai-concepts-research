#!/usr/bin/env python3
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.signer_rotation_review_acknowledgement import create_acknowledgement
from scripts.safe_artifact import atomic_create_artifact
p=argparse.ArgumentParser(description=__doc__); p.add_argument("snapshot",type=Path); p.add_argument("--receipt-id",required=True); p.add_argument("--approver-id",required=True)
p.add_argument("--disposition",required=True,choices=["reviewed","changes_requested","accepted_for_follow_up"]); p.add_argument("--rationale",required=True)
p.add_argument("--trust-manifest-sha256",required=True); p.add_argument("--expires-at"); p.add_argument("--decision",choices=["accept","revoke"],default="accept")
p.add_argument("--sequence",type=int,default=1); p.add_argument("--supersedes-receipt-sha256"); p.add_argument("--output",required=True,type=Path); a=p.parse_args()
try:
 value=create_acknowledgement(a.snapshot,a.receipt_id,a.approver_id,a.disposition,a.rationale,a.trust_manifest_sha256,
  expires_at=a.expires_at,decision=a.decision,sequence=a.sequence,supersedes_receipt_sha256=a.supersedes_receipt_sha256)
 atomic_create_artifact(a.output,(json.dumps(value,sort_keys=True,indent=2,ensure_ascii=False)+"\n").encode(),mode=0o600)
 print(json.dumps({"created":True,"receipt_sha256":value["receipt_sha256"],"snapshot_sha256":value["snapshot_sha256"],"policy_activated":False,"authorization_changed":False},sort_keys=True))
except Exception as e: print(json.dumps({"created":False,"error":str(e)},sort_keys=True)); raise SystemExit(2)
