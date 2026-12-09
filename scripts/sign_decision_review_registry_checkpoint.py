#!/usr/bin/env python3
"""Sign one registry checkpoint with an operator-held Ed25519 key."""
from __future__ import annotations
import argparse, json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_registry_checkpoint import sign_checkpoint
from scripts.safe_artifact import atomic_create_artifact

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("checkpoint",type=Path); p.add_argument("--private-key",required=True,type=Path); p.add_argument("--output",required=True,type=Path); a=p.parse_args()
    try:
        value=sign_checkpoint(a.checkpoint,a.private_key); content=(json.dumps(value,sort_keys=True,indent=2)+"\n").encode(); atomic_create_artifact(a.output,content,mode=0o600)
    except Exception as exc:
        print(json.dumps({"signed":False,"error":str(exc)},sort_keys=True)); return 2
    print(json.dumps({"signed":True,"artifact_sha256":value["artifact_sha256"],"key_id":value["key_id"]},sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
