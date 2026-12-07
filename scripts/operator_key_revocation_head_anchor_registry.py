#!/usr/bin/env python3
"""Append and verify a monotonic local journal of independently signed revocation heads."""
from __future__ import annotations
import argparse, fcntl, hashlib, json, os, stat, sys
from datetime import datetime, timezone
from pathlib import Path
from jsonschema import Draft202012Validator
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_approval_registry import MAX_REGISTRY_BYTES, canonical_digest
from scripts.decision_review_registry_checkpoint import read_file
from scripts.verify_signer_rotation_workbench_mount import _read_only_mount
from services.common.strict_json import decode_unique_json
EVENT="operator_key_revocation_head_anchored"
SCHEMA=ROOT/"vision/schemas/operator-key-revocation-head-anchor-entry-v1.schema.json"
VALIDATOR=Draft202012Validator(decode_unique_json(SCHEMA.read_text()))

def validate_registry(raw:bytes)->list[dict]:
    if len(raw)>MAX_REGISTRY_BYTES: raise ValueError("revocation_head_anchor_registry_too_large")
    if not raw: return []
    if not raw.endswith(b"\n"): raise ValueError("revocation_head_anchor_registry_final_record_incomplete")
    records=[]; prev_entry=None; prev_head=None; prev_registry_sequence=0
    for seq,line in enumerate(raw.splitlines(),1):
        item=decode_unique_json(line.decode("utf-8")); VALIDATOR.validate(item)
        unsigned={key:value for key,value in item.items() if key!="entry_sha256"}
        if (item["sequence"]!=seq or item["event"]!=EVENT or item["previous_entry_sha256"]!=prev_entry
                or item["previous_head_receipt_sha256"]!=prev_head or item["registry_sequence"]!=prev_registry_sequence+1
                or item["entry_sha256"]!=canonical_digest(unsigned)):
            raise ValueError("revocation_head_anchor_registry_chain_invalid")
        prev_entry=item["entry_sha256"]; prev_head=item["head_receipt_sha256"]
        prev_registry_sequence=item["registry_sequence"]; records.append(item)
    return records

def append_head(path:Path,head_report:dict,*,now:datetime|None=None)->dict:
    if (head_report.get("valid_receipt") is not True or head_report.get("succession_verified") is not True
            or head_report.get("authorization_changed") is not False or head_report.get("production_access_granted") is not False):
        raise ValueError("only_verified_non_authorizing_revocation_heads_may_be_anchored")
    path=Path(path).absolute(); cursor=Path(path.anchor)
    for part in path.parts[1:]:
        cursor=cursor/part
        if cursor.is_symlink(): raise ValueError("revocation_head_anchor_registry_symlink_rejected")
    parent=path.parent.stat()
    if not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode)&0o022 or parent.st_uid not in {0,os.geteuid()}:
        raise ValueError("revocation_head_anchor_registry_parent_permissions_invalid")
    fd=os.open(path,os.O_RDWR|os.O_APPEND|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX); info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode)&0o077:
            raise ValueError("revocation_head_anchor_registry_file_permissions_invalid")
        os.lseek(fd,0,os.SEEK_SET); raw=bytearray()
        while len(raw)<=MAX_REGISTRY_BYTES:
            part=os.read(fd,min(65536,MAX_REGISTRY_BYTES+1-len(raw)))
            if not part: break
            raw.extend(part)
        if len(raw)>MAX_REGISTRY_BYTES: raise ValueError("revocation_head_anchor_registry_too_large")
        records=validate_registry(bytes(raw)); previous=records[-1] if records else None
        expected_sequence=(previous["registry_sequence"]+1) if previous else 1
        expected_previous=previous["head_receipt_sha256"] if previous else None
        if (head_report["registry_sequence"]!=expected_sequence
                or head_report["previous_head_receipt_sha256"]!=expected_previous):
            raise ValueError("revocation_head_anchor_must_advance_exact_current_journal_head")
        if previous and head_report["receipt_sha256"]==previous["head_receipt_sha256"]:
            raise ValueError("revocation_head_already_journal_head")
        unsigned={"schema":"aetherstack.operator-key-revocation-head-anchor-entry/1",
            "sequence":len(records)+1,"event":EVENT,"head_receipt_sha256":head_report["receipt_sha256"],
            "registry_sha256":head_report["registry_sha256"],"registry_sequence":head_report["registry_sequence"],
            "attestor_id":head_report["attestor_id"],"attestor_key_id":head_report["attestor_key_id"],
            "attested_at":(now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat().replace("+00:00","Z"),
            "previous_head_receipt_sha256":expected_previous,
            "previous_entry_sha256":previous["entry_sha256"] if previous else None,
            "authorization_changed":False,"production_access_granted":False}
        record={**unsigned,"entry_sha256":canonical_digest(unsigned)}
        encoded=(json.dumps(record,sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\n").encode()
        if len(raw)+len(encoded)>MAX_REGISTRY_BYTES: raise ValueError("revocation_head_anchor_registry_capacity_exceeded")
        view=memoryview(encoded)
        while view: view=view[os.write(fd,view):]
        os.fsync(fd); return record
    finally:
        fcntl.flock(fd,fcntl.LOCK_UN); os.close(fd)

def verify_registry_file(path:Path,head_report:dict,*,mountinfo_path:Path=Path("/proc/self/mountinfo"),statvfs_fn=None)->dict:
    path=Path(path)
    if not path.is_absolute(): raise ValueError("revocation_head_anchor_registry_path_must_be_absolute")
    cursor=Path(path.anchor)
    for part in path.parts[1:]:
        cursor=cursor/part
        if cursor.is_symlink(): raise ValueError("revocation_head_anchor_registry_symlink_rejected")
    if not path.is_file(): raise ValueError("revocation_head_anchor_registry_file_missing")
    parent,info=path.parent.stat(),path.stat()
    if (not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode)&0o022
            or info.st_uid!=parent.st_uid or info.st_uid not in {0,os.geteuid()}
            or not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode)&0o022):
        raise ValueError("revocation_head_anchor_registry_permissions_or_owner_invalid")
    mount=_read_only_mount(path,mountinfo_path,statvfs_fn or os.statvfs)
    raw=read_file(path,MAX_REGISTRY_BYTES); records=validate_registry(raw)
    head=records[-1] if records else None
    if (head is None or head["head_receipt_sha256"]!=head_report.get("receipt_sha256")
            or head["registry_sha256"]!=head_report.get("registry_sha256")
            or head["registry_sequence"]!=head_report.get("registry_sequence")
            or head["attestor_key_id"]!=head_report.get("attestor_key_id")):
        raise ValueError("revocation_head_anchor_journal_does_not_match_verified_head")
    return {"status":"verified_read_only_head_anchor_journal","registry_sha256":hashlib.sha256(raw).hexdigest(),
        "entry_count":len(records),"head_entry_sha256":head["entry_sha256"],
        "head_receipt_sha256":head["head_receipt_sha256"],"registry_sequence":head["registry_sequence"],
        "mount":mount,"matches_verified_head":True,"hash_chain_verified":True,
        "journal_origin_independently_authenticated":False,"rollback_protection_independently_verified":False}

def main(argv:list[str]|None=None)->int:
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest="command",required=True)
    append=sub.add_parser("append"); append.add_argument("--registry",type=Path,required=True); append.add_argument("--verified-head-report",type=Path,required=True)
    verify=sub.add_parser("verify"); verify.add_argument("--registry",type=Path,required=True); verify.add_argument("--verified-head-report",type=Path,required=True); verify.add_argument("--mountinfo",type=Path,default=Path("/proc/self/mountinfo"))
    a=p.parse_args(argv)
    try:
        report=json.loads(a.verified_head_report.read_text())
        result=append_head(a.registry,report) if a.command=="append" else verify_registry_file(a.registry,report,mountinfo_path=a.mountinfo)
    except Exception as exc: print(json.dumps({"status":"blocked","error":str(exc)},sort_keys=True)); return 2
    print(json.dumps(result,sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
