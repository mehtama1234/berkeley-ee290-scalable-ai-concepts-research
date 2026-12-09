#!/usr/bin/env python3
import argparse,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.operator_key_custody_handoff import verify_handoff
p=argparse.ArgumentParser(description=__doc__); p.add_argument("handoff",type=Path); p.add_argument("--evidence-root",required=True,type=Path); a=p.parse_args()
try: print(json.dumps(verify_handoff(a.handoff,a.evidence_root),sort_keys=True))
except Exception as e: print(json.dumps({"valid_handoff":False,"error":str(e)},sort_keys=True)); raise SystemExit(2)
