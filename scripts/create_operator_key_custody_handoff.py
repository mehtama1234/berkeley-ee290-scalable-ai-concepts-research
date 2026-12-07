#!/usr/bin/env python3
import argparse,json,sys,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.operator_key_custody_handoff import create_handoff
p=argparse.ArgumentParser(description=__doc__); p.add_argument("--handoff-id",required=True); p.add_argument("--output",required=True,type=Path); a=p.parse_args()
try:
 raw=(json.dumps(create_handoff(a.handoff_id),sort_keys=True,indent=2)+"\n").encode(); a.output.parent.mkdir(parents=True,exist_ok=True); fd=os.open(a.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,"wb") as f: f.write(raw); f.flush(); os.fsync(f.fileno())
 print(json.dumps({"created":True,"handoff_id":a.handoff_id,"production_key_custody_ready":False,"production_access_granted":False},sort_keys=True))
except Exception as e: print(json.dumps({"created":False,"error":str(e)},sort_keys=True)); raise SystemExit(2)
