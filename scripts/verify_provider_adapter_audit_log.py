#!/usr/bin/env python3
"""Verify the local provider-adapter audit hash chain."""
from __future__ import annotations
import argparse, json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from services.audit_retention.provider_adapter_audit_log import verify_provider_adapter_audit_log

def main()->int:
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument("audit_log",type=Path); args=parser.parse_args()
    try: report=verify_provider_adapter_audit_log(args.audit_log)
    except Exception as exc:
        print(json.dumps({"valid_chain":False,"error":str(exc),"external_durability_verified":False,
          "audit_retention_gate_satisfied":False,"production_access_granted":False},sort_keys=True)); return 3
    print(json.dumps(report,sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
