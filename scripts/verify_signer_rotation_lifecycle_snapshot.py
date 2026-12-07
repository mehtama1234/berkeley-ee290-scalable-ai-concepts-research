#!/usr/bin/env python3
"""Verify an immutable digest-pinned signer lifecycle review snapshot."""
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.signer_rotation_lifecycle_artifact import verify_snapshot
p=argparse.ArgumentParser(description=__doc__); p.add_argument("snapshot",type=Path); a=p.parse_args()
try:
 value=verify_snapshot(a.snapshot)
 report=value["lifecycle_review"]
 print(json.dumps({"valid_snapshot":True,"snapshot_sha256":value["snapshot_sha256"],
    "previous_snapshot_sha256":value["previous_snapshot_sha256"],"key_count":len(report["keys"]),
    "generation_count":len(report["generations"]),"comparison":value["comparison"],
    "all_generation_pin_provenance_authenticated":False,"policy_activation_observed":False,
    "production_key_custody_ready":False,"production_access_granted":False,"authorization_changed":False},sort_keys=True))
except Exception as e:
 print(json.dumps({"valid_snapshot":False,"error":str(e),"production_access_granted":False},sort_keys=True)); raise SystemExit(2)
