#!/usr/bin/env python3
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.signer_rotation_review_acknowledgement import sign_acknowledgement
from scripts.safe_artifact import atomic_create_artifact
p=argparse.ArgumentParser(description=__doc__); p.add_argument("receipt",type=Path); p.add_argument("--private-key",required=True,type=Path); p.add_argument("--output",required=True,type=Path); a=p.parse_args()
try:
 envelope=sign_acknowledgement(a.receipt,a.private_key)
 atomic_create_artifact(a.output,(json.dumps(envelope,sort_keys=True,indent=2)+"\n").encode(),mode=0o600)
 print(json.dumps({"signed":True,"artifact_kind":envelope["artifact_kind"],"artifact_sha256":envelope["artifact_sha256"],"key_id":envelope["key_id"],"authorization_changed":False},sort_keys=True))
except Exception as e: print(json.dumps({"signed":False,"error":str(e)},sort_keys=True)); raise SystemExit(2)
