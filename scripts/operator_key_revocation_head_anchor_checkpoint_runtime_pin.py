#!/usr/bin/env python3
"""Create and verify a short-lived read-only pin to a signed head-anchor checkpoint."""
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
SCHEMA=ROOT/"vision/schemas/operator-key-revocation-head-anchor-checkpoint-runtime-pin-v1.schema.json"
MAX_SECONDS=86400
def _time(s):
    v=datetime.fromisoformat(s.replace("Z","+00:00"))
    if v.tzinfo is None or v.utcoffset() is None: raise ValueError("anchor_checkpoint_runtime_pin_timezone_required")
    return v.astimezone(timezone.utc)
def create_pin(checkpoint:dict,*,pinned_by:str,approval_reference:str,valid_for_seconds:int=3600,now:datetime|None=None)->dict:
    if checkpoint.get("schema")!="aetherstack.operator-key-revocation-head-anchor-checkpoint/1": raise ValueError("anchor_checkpoint_runtime_pin_requires_checkpoint")
    if type(valid_for_seconds)is not int or not 1<=valid_for_seconds<=MAX_SECONDS: raise ValueError("anchor_checkpoint_runtime_pin_validity_invalid")
    owner,ref=pinned_by.strip(),approval_reference.strip()
    if not owner or len(owner)>200 or not ref or len(ref)>500: raise ValueError("anchor_checkpoint_runtime_pin_review_fields_invalid")
    instant=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    value={"schema":"aetherstack.operator-key-revocation-head-anchor-checkpoint-runtime-pin/1","checkpoint_sha256":checkpoint["checkpoint_sha256"],"checkpoint_sequence":checkpoint["checkpoint_sequence"],"journal_sha256":checkpoint["journal_sha256"],"pinned_at":instant.isoformat().replace("+00:00","Z"),"expires_at":min(instant+timedelta(seconds=valid_for_seconds),_time(checkpoint["valid_until"])).isoformat().replace("+00:00","Z"),"pinned_by":owner,"approval_reference":ref}
    if _time(value["expires_at"])<=instant: raise ValueError("anchor_checkpoint_runtime_pin_checkpoint_expired")
    Draft202012Validator(decode_unique_json(SCHEMA.read_text())).validate(value); return value
def verify_pin_file(path:Path,checkpoint_report:dict,*,mountinfo_path:Path=Path("/proc/self/mountinfo"),statvfs_fn=None,now:datetime|None=None)->dict:
    path=Path(path)
    if not path.is_absolute(): raise ValueError("anchor_checkpoint_runtime_pin_path_must_be_absolute")
    cur=Path(path.anchor)
    for part in path.parts[1:]:
        cur=cur/part
        if cur.is_symlink(): raise ValueError("anchor_checkpoint_runtime_pin_symlink_rejected")
    if not path.is_file(): raise ValueError("anchor_checkpoint_runtime_pin_missing")
    parent,info=path.parent.stat(),path.stat()
    if (not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode)&0o022 or info.st_uid!=parent.st_uid or info.st_uid not in {0,os.geteuid()} or not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode)&0o022): raise ValueError("anchor_checkpoint_runtime_pin_owner_or_mode_invalid")
    mount=_read_only_mount(path,mountinfo_path,statvfs_fn or os.statvfs); value=decode_unique_json(read_file(path,MAX_BYTES).decode()); Draft202012Validator(decode_unique_json(SCHEMA.read_text())).validate(value)
    if any(value[k]!=checkpoint_report.get(r) for k,r in {"checkpoint_sha256":"checkpoint_sha256","checkpoint_sequence":"checkpoint_sequence","journal_sha256":"journal_sha256"}.items()): raise ValueError("anchor_checkpoint_runtime_pin_mismatch")
    instant=(now or datetime.now(timezone.utc)).astimezone(timezone.utc); pinned,expires=_time(value["pinned_at"]),_time(value["expires_at"])
    if pinned>instant or expires<=instant or expires<=pinned or (expires-pinned).total_seconds()>MAX_SECONDS: raise ValueError("anchor_checkpoint_runtime_pin_expired_or_invalid")
    return {"status":"verified_read_only_anchor_checkpoint_runtime_pin","pin_file_sha256":hashlib.sha256(read_file(path,MAX_BYTES)).hexdigest(),"checkpoint_sha256":value["checkpoint_sha256"],"checkpoint_sequence":value["checkpoint_sequence"],"journal_sha256":value["journal_sha256"],"expires_at":value["expires_at"],"mount":mount,"matches_checkpoint":True,"pin_origin_independently_authenticated":False,"rollback_protection_independently_verified":False}
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest="command",required=True)
    c=sub.add_parser("create"); c.add_argument("--checkpoint",type=Path,required=True); c.add_argument("--pinned-by",required=True); c.add_argument("--approval-reference",required=True); c.add_argument("--valid-for-seconds",type=int,default=3600); c.add_argument("--output",type=Path,required=True)
    v=sub.add_parser("verify"); v.add_argument("--pin-file",type=Path,required=True); v.add_argument("--checkpoint-report",type=Path,required=True); v.add_argument("--mountinfo",type=Path,default=Path("/proc/self/mountinfo"))
    a=p.parse_args(argv)
    try:
        report=json.loads(a.checkpoint.read_text()) if a.command=="create" else json.loads(a.checkpoint_report.read_text())
        if a.command=="create":
            value=create_pin(report,pinned_by=a.pinned_by,approval_reference=a.approval_reference,valid_for_seconds=a.valid_for_seconds); atomic_create_artifact(a.output,(json.dumps(value,sort_keys=True,indent=2)+"\n").encode(),mode=0o600); result={"created":True,"checkpoint_sha256":value["checkpoint_sha256"],"checkpoint_sequence":value["checkpoint_sequence"]}
        else: result=verify_pin_file(a.pin_file,report,mountinfo_path=a.mountinfo)
    except Exception as exc: print(json.dumps({"status":"blocked","error":str(exc)},sort_keys=True)); return 2
    print(json.dumps(result,sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
