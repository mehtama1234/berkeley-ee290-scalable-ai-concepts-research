#!/usr/bin/env python3
import argparse,json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_recovery_encryption import encrypt_package
p=argparse.ArgumentParser(description=__doc__); p.add_argument("package_root",type=Path); p.add_argument("--recipient-public-key",type=Path,action="append",required=True); p.add_argument("--output",type=Path,required=True)
a=p.parse_args()
try: print(json.dumps(encrypt_package(a.package_root,a.recipient_public_key,a.output),sort_keys=True))
except Exception as e: print(json.dumps({"encrypted":False,"error":str(e)},sort_keys=True)); raise SystemExit(2)
