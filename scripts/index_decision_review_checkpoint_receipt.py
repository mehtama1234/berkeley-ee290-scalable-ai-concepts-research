#!/usr/bin/env python3
"""Verify and append a custodian receipt to a local private JSONL index."""
from __future__ import annotations
import argparse, fcntl, hashlib, json, os, stat
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.import_decision_review_checkpoint_receipt import import_receipt
from scripts.decision_review_approval_registry import validate_registry, canonical_digest
MAX_BYTES=16*1024*1024

def append_receipt(path:Path, verified:dict)->dict:
    if verified.get("valid_receipt") is not True or verified.get("custodian_identity_authenticated") is not True:
        raise ValueError("only verified custodian receipts may be indexed")
    fd=os.open(path,os.O_RDWR|os.O_APPEND|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX); info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode): raise ValueError("receipt_index_must_be_regular_file")
        if stat.S_IMODE(info.st_mode)&0o077: raise ValueError("receipt_index_permissions_must_be_private")
        os.lseek(fd,0,os.SEEK_SET); parts=[]; total=0
        while True:
            block=os.read(fd,min(65536,MAX_BYTES+1-total))
            if not block: break
            parts.append(block); total+=len(block)
            if total>MAX_BYTES: raise ValueError("receipt_index_too_large")
        records=validate_registry(b"".join(parts))
        if any(entry.get("receipt_sha256")==verified["receipt_sha256"] for entry in records):
            raise ValueError("receipt_already_indexed")
        unsigned={
            "sequence":len(records)+1,"event":"external_checkpoint_receipt_imported",
            "receipt_sha256":verified["receipt_sha256"],"receipt_id":verified["receipt_id"],
            "custodian_id":verified["custodian_id"],"acceptance_reference":verified["acceptance_reference"],
            "checkpoint_sha256":verified["checkpoint_sha256"],"registry_sha256":verified["registry_sha256"],
            "entry_count":verified["entry_count"],"custodian_identity_authenticated":True,
            "external_storage_independently_observed":False,
            "previous_entry_sha256":records[-1]["entry_sha256"] if records else None,
            "authorization_changed":False,"data_rights_verified":False,
            "held_out_execution_authorized":False,"production_access_granted":False,
        }
        record={**unsigned,"entry_sha256":canonical_digest(unsigned)}
        encoded=(json.dumps(record,sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\n").encode()
        if total+len(encoded)>MAX_BYTES: raise ValueError("receipt_index_capacity_exceeded")
        view=memoryview(encoded)
        while view: view=view[os.write(fd,view):]
        os.fsync(fd); return record
    finally:
        fcntl.flock(fd,fcntl.LOCK_UN); os.close(fd)

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("receipt",type=Path); p.add_argument("index",type=Path)
    for name in ("receipt-signature","custodian-public-key","checkpoint","checkpoint-signature","checkpoint-public-key","registry","trust-manifest"):
        p.add_argument("--"+name,required=True,type=Path)
    p.add_argument("--trust-manifest-sha256",required=True)
    p.add_argument("--checkpoint-trust-manifest",type=Path)
    p.add_argument("--checkpoint-trust-manifest-sha256")
    a=p.parse_args()
    try:
        verified=import_receipt(a.receipt,a.receipt_signature,a.custodian_public_key,a.checkpoint,a.checkpoint_signature,
                                a.checkpoint_public_key,a.registry,a.trust_manifest,a.trust_manifest_sha256,
                                a.checkpoint_trust_manifest,a.checkpoint_trust_manifest_sha256)
        record=append_receipt(a.index,verified)
    except Exception as exc: print(json.dumps({"indexed":False,"error":str(exc)},sort_keys=True)); return 2
    print(json.dumps({"indexed":True,"sequence":record["sequence"],"entry_sha256":record["entry_sha256"],"authorization_changed":False},sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
