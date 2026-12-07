#!/usr/bin/env python3
"""Validate and securely export a tenant-scoped OIDC reviewer binding report."""
from __future__ import annotations
import argparse, hashlib, json, os, re, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_registry_checkpoint import read_file
from services.common.strict_json import decode_unique_json

MAX_REPORT_BYTES=4*1024*1024
ROLES={"decision_owner","security_reviewer","identity_reviewer","audit_custodian","data_steward"}
REQUIRED_ROW={"audit_id","occurred_at","actor_sub","tenant_id","packet_id","packet_sha256","receipt_id",
 "receipt_sha256","reviewer_role","reviewer_id","oidc_issuer","oidc_subject","role_claim",
 "review_roster_sha256","identity_authenticated","offline_receipt_bytes_verified","authorization_changed",
 "production_access_granted","current_roster_binding"}

def canonical_export(source:Path)->tuple[bytes,str]:
    raw=read_file(source,MAX_REPORT_BYTES)
    report=decode_unique_json(raw.decode("utf-8"))
    if (not isinstance(report,dict) or report.get("schema")!="aetherstack.provider-audit-review-identity-bindings/1"
        or not re.fullmatch(r"[0-9a-f]{64}",str(report.get("packet_sha256","")))
        or not re.fullmatch(r"[0-9a-f]{64}",str(report.get("current_roster_sha256","")))
        or report.get("roster_digest_pin_matched") is not True
        or report.get("roster_independently_controlled") is not False
        or report.get("offline_receipt_bytes_verified") is not False
        or report.get("authorization_changed") is not False
        or report.get("production_access_granted") is not False
        or not isinstance(report.get("tenant_id"),str) or not report["tenant_id"]
        or not isinstance(report.get("current_roster_issuer"),str) or not report["current_roster_issuer"]
        or not isinstance(report.get("identity_bindings"),list)):
        raise ValueError("identity_binding_report_invalid_or_unsafe")
    packet_sha=report["packet_sha256"]
    for row in report["identity_bindings"]:
        if (not isinstance(row,dict) or not REQUIRED_ROW.issubset(row)
            or row.get("tenant_id")!=report["tenant_id"] or row.get("packet_sha256")!=packet_sha
            or row.get("oidc_subject")!=row.get("actor_sub")
            or row.get("reviewer_role") not in ROLES
            or row.get("identity_authenticated") is not True
            or row.get("offline_receipt_bytes_verified") is not False
            or row.get("authorization_changed") is not False or row.get("production_access_granted") is not False
            or not re.fullmatch(r"[0-9a-f]{64}",str(row.get("receipt_sha256","")))
            or not isinstance(row.get("current_roster_binding"),bool)
            or not re.fullmatch(r"[0-9a-f]{64}",str(row.get("review_roster_sha256","")))
            or (row["current_roster_binding"] and (row.get("oidc_issuer")!=report["current_roster_issuer"]
                or row.get("review_roster_sha256")!=report["current_roster_sha256"]))):
            raise ValueError("identity_binding_report_row_invalid_or_out_of_scope")
    canonical=(json.dumps(report,sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\n").encode("utf-8")
    return canonical,hashlib.sha256(canonical).hexdigest()

def main(argv=None)->int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report",type=Path,help="JSON response captured from the authenticated tenant-scoped API")
    parser.add_argument("--output",required=True,type=Path,help="New owner-only JSON file; existing paths are refused")
    args=parser.parse_args(argv)
    try:
        content,digest=canonical_export(args.report)
        fd=os.open(args.output,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_NOFOLLOW",0),0o600)
        try:
            with os.fdopen(fd,"wb") as target:
                target.write(content); target.flush(); os.fsync(target.fileno())
        except BaseException:
            try: args.output.unlink()
            except OSError: pass
            raise
    except Exception as exc:
        print(json.dumps({"exported":False,"error":str(exc)},sort_keys=True)); return 2
    print(json.dumps({"exported":True,"output":str(args.output),"sha256":digest,"bytes":len(content)},sort_keys=True))
    return 0
if __name__=="__main__": raise SystemExit(main())
