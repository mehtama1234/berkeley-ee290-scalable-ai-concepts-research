#!/usr/bin/env python3
"""Validate the sequence and hash chain of an imported custodian-receipt index."""
from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_approval_registry import validate_registry
from services.common.private_files import hash_file_no_follow
MAX_BYTES=16*1024*1024
def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("index",type=Path); a=p.parse_args()
    try:
        digest,_,raw=hash_file_no_follow(a.index,max_bytes=MAX_BYTES,collect_bytes=True)
        if raw is None: raise ValueError("receipt_index_read_failed")
        records=validate_registry(raw)
    except Exception as exc: print(json.dumps({"valid":False,"error":str(exc)},sort_keys=True)); return 2
    print(json.dumps({"valid":True,"entry_count":len(records),"last_entry_sha256":records[-1]["entry_sha256"] if records else None,"index_sha256":digest,"tamper_evident_only":True},sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
