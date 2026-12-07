#!/usr/bin/env python3
"""Create and verify a short-lived read-only runtime pointer to an independent signed revocation head."""
from __future__ import annotations
import argparse, hashlib, json, os, stat, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from jsonschema import Draft202012Validator
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_registry_checkpoint import MAX_BYTES, read_file
from scripts.safe_artifact import atomic_create_artifact
from scripts.verify_signer_rotation_workbench_mount import _read_only_mount
from services.common.strict_json import decode_unique_json
SCHEMA=ROOT/"vision/schemas/operator-key-revocation-head-runtime-pin-v1.schema.json"
MAX_VALIDITY_SECONDS=24*60*60

def _time(value:str)->datetime:
    dt=datetime.fromisoformat(value.replace("Z","+00:00"))
    if dt.tzinfo is None or dt.utcoffset() is None: raise ValueError("revocation_head_runtime_pin_timezone_required")
    return dt.astimezone(timezone.utc)

def create_pin(head_report:dict,*,pinned_by:str,approval_reference:str,valid_for_seconds:int,
               now:datetime|None=None)->dict:
    if head_report.get("receipt_type")!="operator_key_revocation_registry_head" or head_report.get("attestation_current") is not True:
        raise ValueError("revocation_head_runtime_pin_requires_current_verified_head")
    if type(valid_for_seconds) is not int or not 1<=valid_for_seconds<=MAX_VALIDITY_SECONDS:
        raise ValueError("revocation_head_runtime_pin_validity_must_be_at_most_24_hours")
    owner,ref=pinned_by.strip(),approval_reference.strip()
    if not owner or len(owner)>200 or not ref or len(ref)>500: raise ValueError("revocation_head_runtime_pin_review_fields_invalid")
    instant=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    expires=min(instant+timedelta(seconds=valid_for_seconds),_time(head_report["valid_until"]))
    if expires<=instant: raise ValueError("revocation_head_runtime_pin_head_already_expired")
    value={"schema":"aetherstack.operator-key-revocation-head-runtime-pin/1",
        "head_receipt_sha256":head_report["receipt_sha256"],"registry_sha256":head_report["registry_sha256"],
        "registry_sequence":head_report["registry_sequence"],"pinned_at":instant.isoformat().replace("+00:00","Z"),
        "expires_at":expires.isoformat().replace("+00:00","Z"),"pinned_by":owner,"approval_reference":ref}
    Draft202012Validator(decode_unique_json(SCHEMA.read_text())).validate(value)
    return value

def verify_pin_file(path:Path,head_report:dict,*,mountinfo_path:Path=Path("/proc/self/mountinfo"),
                    statvfs_fn=None,now:datetime|None=None)->dict:
    path=Path(path)
    if not path.is_absolute(): raise ValueError("revocation_head_runtime_pin_path_must_be_absolute")
    cursor=Path(path.anchor)
    for part in path.parts[1:]:
        cursor=cursor/part
        if cursor.is_symlink(): raise ValueError("revocation_head_runtime_pin_symlink_rejected")
    if not path.is_file(): raise ValueError("revocation_head_runtime_pin_file_missing")
    parent,info=path.parent.stat(),path.stat()
    if (not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode)&0o022
            or info.st_uid!=parent.st_uid or info.st_uid not in {0,os.geteuid()}
            or not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode)&0o022):
        raise ValueError("revocation_head_runtime_pin_permissions_or_owner_invalid")
    mount=_read_only_mount(path,mountinfo_path,statvfs_fn or os.statvfs)
    raw=read_file(path,MAX_BYTES); value=decode_unique_json(raw.decode("utf-8"))
    Draft202012Validator(decode_unique_json(SCHEMA.read_text())).validate(value)
    if (head_report.get("receipt_type")!="operator_key_revocation_registry_head"
            or any(value[key]!=head_report.get(report_key) for key,report_key in {
                "head_receipt_sha256":"receipt_sha256","registry_sha256":"registry_sha256",
                "registry_sequence":"registry_sequence"}.items())):
        raise ValueError("revocation_head_runtime_pin_does_not_match_verified_head")
    instant=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    pinned,expires=_time(value["pinned_at"]),_time(value["expires_at"])
    if pinned>instant or expires<=pinned or (expires-pinned).total_seconds()>MAX_VALIDITY_SECONDS or instant>=expires:
        raise ValueError("revocation_head_runtime_pin_expired_or_invalid_window")
    if expires>_time(head_report["valid_until"]): raise ValueError("revocation_head_runtime_pin_outlives_head")
    return {"status":"verified_read_only_registry_head_runtime_pin","pin_file_sha256":hashlib.sha256(raw).hexdigest(),
        "head_receipt_sha256":value["head_receipt_sha256"],"registry_sha256":value["registry_sha256"],
        "registry_sequence":value["registry_sequence"],"expires_at":value["expires_at"],"mount":mount,
        "matches_verified_head":True,"pin_origin_independently_authenticated":False,
        "rollback_protection_independently_verified":False}

def main(argv:list[str]|None=None)->int:
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest="command",required=True)
    create=sub.add_parser("create"); create.add_argument("--head-report",type=Path,required=True); create.add_argument("--pinned-by",required=True); create.add_argument("--approval-reference",required=True); create.add_argument("--valid-for-seconds",type=int,required=True); create.add_argument("--output",type=Path,required=True)
    verify=sub.add_parser("verify"); verify.add_argument("--pin-file",type=Path,required=True); verify.add_argument("--head-report",type=Path,required=True); verify.add_argument("--mountinfo",type=Path,default=Path("/proc/self/mountinfo"))
    a=p.parse_args(argv)
    try:
        report=json.loads(a.head_report.read_text())
        if a.command=="create":
            value=create_pin(report,pinned_by=a.pinned_by,approval_reference=a.approval_reference,valid_for_seconds=a.valid_for_seconds)
            atomic_create_artifact(a.output,(json.dumps(value,sort_keys=True,indent=2)+"\n").encode(),mode=0o600)
            result={"created":True,"head_receipt_sha256":value["head_receipt_sha256"],"registry_sequence":value["registry_sequence"]}
        else: result=verify_pin_file(a.pin_file,report,mountinfo_path=a.mountinfo)
    except Exception as exc: print(json.dumps({"status":"blocked","error":str(exc)},sort_keys=True)); return 2
    print(json.dumps(result,sort_keys=True)); return 0

if __name__=="__main__": raise SystemExit(main())
