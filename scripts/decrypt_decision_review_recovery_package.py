#!/usr/bin/env python3
import argparse,json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_recovery_encryption import decrypt_package
p=argparse.ArgumentParser(description=__doc__); p.add_argument("encrypted_package",type=Path); p.add_argument("--private-key",type=Path,required=True); p.add_argument("--output-directory",type=Path,required=True)
a=p.parse_args()
try: print(json.dumps(decrypt_package(a.encrypted_package,a.private_key,a.output_directory),sort_keys=True))
except Exception as e: print(json.dumps({"decrypted":False,"error":str(e)},sort_keys=True)); raise SystemExit(2)
