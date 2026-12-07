#!/usr/bin/env python3
"""Verify a checkpoint signature, pinned signer policy, and registry prefix."""
from __future__ import annotations
import argparse, json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_registry_checkpoint import verify_checkpoint

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("checkpoint",type=Path); p.add_argument("registry",type=Path); p.add_argument("--signature",required=True,type=Path); p.add_argument("--public-key",required=True,type=Path); p.add_argument("--trust-manifest",required=True,type=Path); p.add_argument("--trust-manifest-sha256",required=True); a=p.parse_args()
    try: result=verify_checkpoint(a.checkpoint,a.signature,a.public_key,a.registry,a.trust_manifest,a.trust_manifest_sha256)
    except Exception as exc:
        print(json.dumps({"valid_checkpoint":False,"error":str(exc)},sort_keys=True)); return 2
    print(json.dumps(result,sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
