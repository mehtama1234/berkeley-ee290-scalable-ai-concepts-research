#!/usr/bin/env python3
"""Create or verify a signed, append-tolerant provider audit export bundle."""
from __future__ import annotations
import argparse, hashlib, json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_registry_checkpoint import read_file, MAX_BYTES
from scripts.safe_artifact import atomic_create_artifact
from services.audit_retention.provider_adapter_checkpoint import (MAX_EXPORT_BYTES,
    create_provider_adapter_audit_checkpoint, build_provider_adapter_audit_export,
    verify_provider_adapter_audit_export_bytes, restore_provider_adapter_audit_log_bytes)

def main()->int:
    parser=argparse.ArgumentParser(description=__doc__); sub=parser.add_subparsers(dest="command",required=True)
    create=sub.add_parser("export"); create.add_argument("--audit-log",required=True,type=Path); create.add_argument("--custodian-id",required=True); create.add_argument("--private-key",required=True,type=Path); create.add_argument("--output",required=True,type=Path)
    verify=sub.add_parser("verify"); verify.add_argument("export",type=Path); verify.add_argument("--public-key",required=True,type=Path); verify.add_argument("--public-key-sha256",required=True)
    extract=sub.add_parser("extract-checkpoint"); extract.add_argument("export",type=Path); extract.add_argument("--public-key",required=True,type=Path); extract.add_argument("--public-key-sha256",required=True); extract.add_argument("--output",required=True,type=Path)
    restore=sub.add_parser("restore-log",help="restore a verified checkpoint prefix into a new private audit-log file"); restore.add_argument("export",type=Path); restore.add_argument("--public-key",required=True,type=Path); restore.add_argument("--public-key-sha256",required=True); restore.add_argument("--output",required=True,type=Path)
    args=parser.parse_args()
    try:
        if args.command=="export":
            checkpoint,log_raw=create_provider_adapter_audit_checkpoint(args.audit_log,args.custodian_id,args.private_key)
            export_raw=build_provider_adapter_audit_export(checkpoint,log_raw)
            atomic_create_artifact(args.output,export_raw,mode=0o600)
            report={"created":True,"checkpoint_sha256":checkpoint["checkpoint_sha256"],
              "event_log_sha256":checkpoint["event_log_sha256"],"event_count":checkpoint["event_count"],
              "export_sha256":hashlib.sha256(export_raw).hexdigest(),"output":str(args.output)}
        elif args.command=="restore-log":
            log_raw,report=restore_provider_adapter_audit_log_bytes(
                read_file(args.export,MAX_EXPORT_BYTES),args.public_key,args.public_key_sha256)
            atomic_create_artifact(args.output,log_raw,mode=0o600)
            report={**report,"recovery_log_created":True,"output":str(args.output)}
        else:
            verified=verify_provider_adapter_audit_export_bytes(read_file(args.export,MAX_EXPORT_BYTES),args.public_key,args.public_key_sha256)
            if args.command=="extract-checkpoint":
                atomic_create_artifact(args.output,verified["checkpoint_artifact_bytes"],mode=0o600)
                report={"checkpoint_extracted":True,"checkpoint_sha256":verified["checkpoint_sha256"],
                  "checkpoint_artifact_sha256":verified["checkpoint_artifact_sha256"],"output":str(args.output)}
            else: report={k:v for k,v in verified.items() if k not in {"export_artifact_bytes","checkpoint_artifact_bytes","event_log_prefix"}}
        print(json.dumps({"ok":True,**report,"external_durability_verified":False,
          "audit_retention_gate_satisfied":False,"production_access_granted":False,"deployment_triggered":False},sort_keys=True))
        return 0
    except Exception as exc:
        print(json.dumps({"ok":False,"error":str(exc),"external_durability_verified":False,
          "audit_retention_gate_satisfied":False,"production_access_granted":False,"deployment_triggered":False},sort_keys=True))
        return 2
if __name__=="__main__": raise SystemExit(main())
