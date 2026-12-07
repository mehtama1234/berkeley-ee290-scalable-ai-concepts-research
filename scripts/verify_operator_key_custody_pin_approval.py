#!/usr/bin/env python3
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.operator_key_custody_pin_approval import verify_rotation_pin_approval
p=argparse.ArgumentParser(description=__doc__)
p.add_argument("handoff",type=Path); p.add_argument("--evidence-root",type=Path,required=True)
p.add_argument("--receipt",required=True); p.add_argument("--signature",required=True); p.add_argument("--approver-public-key",required=True)
p.add_argument("--current-policy",required=True); p.add_argument("--current-policy-sha256",required=True)
p.add_argument("--proposed-policy",required=True); p.add_argument("--rollover-packet",required=True)
a=p.parse_args()
try:
 result=verify_rotation_pin_approval(a.handoff,a.evidence_root,a.receipt,a.signature,a.approver_public_key,a.current_policy,a.current_policy_sha256,a.proposed_policy,a.rollover_packet)
 print(json.dumps(result,sort_keys=True))
except Exception as e: print(json.dumps({"valid_handoff":False,"pin_approval_authenticated":False,"error":str(e)},sort_keys=True)); raise SystemExit(2)
