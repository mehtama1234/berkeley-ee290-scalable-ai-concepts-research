#!/usr/bin/env python3
"""Bind a trust-manifest transition review to exact current and proposed file digests."""
from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path
import sys
from jsonschema import Draft202012Validator
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.review_trial_readiness_trust_transition import review_transition
from scripts.safe_artifact import atomic_create_artifact
from services.common.private_files import hash_file_no_follow
from services.common.strict_json import decode_unique_json

def digest(value): return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
def file_hash(path):
    sha,_,raw=hash_file_no_follow(path,max_bytes=1024*1024,collect_bytes=True)
    if raw is None: raise ValueError("manifest_read_failed")
    return sha,raw
def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("current",type=Path); p.add_argument("proposed",type=Path); p.add_argument("--current-manifest-sha256",required=True); p.add_argument("--proposed-manifest-sha256",required=True); p.add_argument("--output",required=True,type=Path); a=p.parse_args()
    try:
        current_sha,current_raw=file_hash(a.current); proposed_sha,proposed_raw=file_hash(a.proposed)
        if current_sha!=a.current_manifest_sha256 or proposed_sha!=a.proposed_manifest_sha256: raise ValueError("supplied_manifest_digest_mismatch")
        transition=review_transition(a.current,a.proposed)
        if transition["current"]["sha256"]!=current_sha or transition["proposed"]["sha256"]!=proposed_sha: raise ValueError("manifest_changed_during_review")
        current=decode_unique_json(current_raw.decode()); proposed=decode_unique_json(proposed_raw.decode())
        value={"schema":"aetherstack.trust-manifest-rollover-packet/1",
               "current":{"manifest_id":current["manifest_id"],"sha256":current_sha},
               "proposed":{"manifest_id":proposed["manifest_id"],"sha256":proposed_sha},
               "transition_review":transition,"exact_bytes_match_supplied_digests":True,
               "current_pin_provenance_authenticated":False,"proposed_pin_independently_approved":False,
               "proposed_manifest_activated":False,"authorization_changed":False}
        value["rollover_packet_sha256"]=digest(value)
        schema=decode_unique_json((ROOT/"vision/schemas/trust-manifest-rollover-packet-v1.schema.json").read_text()); Draft202012Validator(schema).validate(value)
        data=(json.dumps(value,sort_keys=True,indent=2)+"\n").encode(); atomic_create_artifact(a.output,data,mode=0o600)
    except Exception as exc: print(json.dumps({"created":False,"error":str(exc)},sort_keys=True)); return 2
    print(json.dumps({"created":True,"rollover_packet_sha256":value["rollover_packet_sha256"],"proposed_pin_independently_approved":False,"proposed_manifest_activated":False},sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
