#!/usr/bin/env python3
"""Check the sequence and hash chain of a local approval registry."""
from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_approval_registry import validate_registry, MAX_REGISTRY_BYTES
from services.common.private_files import hash_file_no_follow

def main():
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument("registry",type=Path); args=parser.parse_args()
    try:
        _,_,raw=hash_file_no_follow(args.registry,max_bytes=MAX_REGISTRY_BYTES,collect_bytes=True)
        if raw is None: raise ValueError("registry_read_failed")
        records=validate_registry(raw)
    except Exception as exc:
        print(json.dumps({"valid":False,"error":str(exc)},sort_keys=True)); return 2
    print(json.dumps({"valid":True,"entry_count":len(records),"last_entry_sha256":records[-1]["entry_sha256"] if records else None,
                      "registry_sha256":hashlib.sha256(raw).hexdigest(),"tamper_evident_only":True},sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
