"""Private local hash-chain log for provider adapter registration and reads.

The chain detects accidental or partial edits but is not administrator-resistant
and does not prove durable external retention.
"""
from __future__ import annotations
import fcntl, hashlib, json, os, secrets, stat
from datetime import datetime, timezone
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker
from services.common.private_files import open_private_directory, prepare_private_directory
from services.common.strict_json import decode_unique_json
from scripts.decision_review_registry_checkpoint import canonical_digest

MAX_AUDIT_LOG_BYTES=16*1024*1024
ZERO_HASH="0"*64
SCHEMA="aetherstack.provider-adapter-audit-entry/1"
SCHEMA_PATH=Path(__file__).resolve().parents[2]/"vision/schemas/provider-adapter-audit-entry-v1.schema.json"
_SCHEMA=decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))
Draft202012Validator.check_schema(_SCHEMA)
_VALIDATOR=Draft202012Validator(_SCHEMA,format_checker=FormatChecker())
FIELDS={"schema","sequence","event_id","recorded_at","actor_id_claim","configuration_id_claim","action","outcome",
  "provider_id_claim","acceptance_sha256","intake_sha256","adapter_version_claim","previous_entry_sha256","entry_sha256"}
SOURCE_FIELD="source_artifact_sha256"
ACTIONS={"registration","observation_started","observation_complete","observation_failed"}
OUTCOMES={"accepted","rejected","started","complete","failed"}
VALID_ACTION_OUTCOMES={("registration","accepted"),("registration","rejected"),
  ("observation_started","started"),("observation_complete","complete"),("observation_failed","failed")}

def _read_fd(fd:int)->bytes:
    os.lseek(fd,0,os.SEEK_SET); blocks=[]; total=0
    while True:
        block=os.read(fd,65536)
        if not block: break
        total+=len(block)
        if total>MAX_AUDIT_LOG_BYTES: raise ValueError("provider_adapter_audit_log_too_large")
        blocks.append(block)
    return b"".join(blocks)

def _entries(raw:bytes)->tuple[list[dict],str]:
    if raw and not raw.endswith(b"\n"): raise ValueError("provider_adapter_audit_log_truncated")
    entries=[]; previous=ZERO_HASH; seen=set()
    for line in raw.splitlines():
        try: item=decode_unique_json(line.decode("utf-8"))
        except Exception: raise ValueError("provider_adapter_audit_entry_invalid") from None
        if list(_VALIDATOR.iter_errors(item)): raise ValueError("provider_adapter_audit_entry_invalid")
        if not isinstance(item,dict) or set(item) not in (FIELDS,FIELDS|{SOURCE_FIELD}):
            raise ValueError("provider_adapter_audit_entry_invalid")
        digest=item.get("entry_sha256")
        unsigned={k:v for k,v in item.items() if k!="entry_sha256"}
        if (item.get("schema")!=SCHEMA or type(item.get("sequence")) is not int or item["sequence"]!=len(entries)+1
                or not isinstance(item.get("event_id"),str) or not item["event_id"] or item["event_id"] in seen
                or item.get("action") not in ACTIONS or item.get("outcome") not in OUTCOMES
                or (item.get("action"),item.get("outcome")) not in VALID_ACTION_OUTCOMES
                or item.get("previous_entry_sha256")!=previous or not isinstance(digest,str)
                or len(digest)!=64 or canonical_digest(unsigned)!=digest):
            raise ValueError("provider_adapter_audit_chain_invalid")
        if SOURCE_FIELD in item and (item.get("action")!="observation_complete"
                or not isinstance(item[SOURCE_FIELD],str) or len(item[SOURCE_FIELD])!=64
                or any(c not in "0123456789abcdef" for c in item[SOURCE_FIELD])):
            raise ValueError("provider_adapter_audit_source_digest_invalid")
        for field in ("actor_id_claim","configuration_id_claim"):
            if not isinstance(item.get(field),str) or not item[field] or len(item[field])>200: raise ValueError("provider_adapter_audit_entry_invalid")
        for field in ("provider_id_claim","adapter_version_claim"):
            value=item.get(field)
            if value is not None and (not isinstance(value,str) or not value or len(value)>200): raise ValueError("provider_adapter_audit_entry_invalid")
        for field in ("acceptance_sha256","intake_sha256"):
            value=item.get(field)
            if value is not None and (not isinstance(value,str) or len(value)!=64 or any(c not in "0123456789abcdef" for c in value)):
                raise ValueError("provider_adapter_audit_entry_invalid")
        try:
            timestamp=datetime.fromisoformat(item["recorded_at"].replace("Z","+00:00"))
            if timestamp.utcoffset() is None: raise ValueError
        except (AttributeError,ValueError,TypeError): raise ValueError("provider_adapter_audit_timestamp_invalid") from None
        seen.add(item["event_id"]); entries.append(item); previous=digest
    return entries,previous

def _open(path:Path,flags:int,mode:int=0o600):
    path=Path(path)
    if not path.name or path.name in {".",".."} or ".." in path.parts: raise ValueError("provider_adapter_audit_path_invalid")
    if flags & os.O_CREAT: prepare_private_directory(path.parent)
    parent_fd=open_private_directory(path.parent)
    try:
        fd=os.open(path.name,flags|getattr(os,"O_NOFOLLOW",0)|getattr(os,"O_NONBLOCK",0),mode,dir_fd=parent_fd)
    except BaseException:
        os.close(parent_fd); raise
    st=os.fstat(fd)
    if not stat.S_ISREG(st.st_mode) or st.st_mode&0o077:
        os.close(fd); os.close(parent_fd); raise ValueError("provider_adapter_audit_log_must_be_private_regular_file")
    return parent_fd,fd

def append_provider_adapter_audit_event(path:Path,*,actor_id:str,configuration_id:str,action:str,outcome:str,
        provider_id:str|None,acceptance_sha256:str|None,intake_sha256:str|None,adapter_version:str|None,
        source_artifact_sha256:str|None=None)->dict:
    if action not in ACTIONS or outcome not in OUTCOMES: raise ValueError("provider_adapter_audit_event_type_invalid")
    if source_artifact_sha256 is not None and (action!="observation_complete" or not isinstance(source_artifact_sha256,str) or len(source_artifact_sha256)!=64
            or any(c not in "0123456789abcdef" for c in source_artifact_sha256)):
        raise ValueError("provider_adapter_audit_source_digest_invalid")
    parent_fd,fd=_open(path,os.O_RDWR|os.O_CREAT)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX)
        raw=_read_fd(fd); entries,previous=_entries(raw)
        item={"schema":SCHEMA,"sequence":len(entries)+1,"event_id":secrets.token_urlsafe(18),
          "recorded_at":datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),
          "actor_id_claim":actor_id,"configuration_id_claim":configuration_id,"action":action,"outcome":outcome,
          "provider_id_claim":provider_id,"acceptance_sha256":acceptance_sha256,"intake_sha256":intake_sha256,
          "adapter_version_claim":adapter_version,"previous_entry_sha256":previous}
        if source_artifact_sha256 is not None:
            item[SOURCE_FIELD]=source_artifact_sha256
        item["entry_sha256"]=canonical_digest(item)
        line=(json.dumps(item,sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\n").encode("utf-8")
        if len(raw)+len(line)>MAX_AUDIT_LOG_BYTES: raise ValueError("provider_adapter_audit_log_too_large")
        os.lseek(fd,0,os.SEEK_END); offset=0
        while offset<len(line):
            written=os.write(fd,line[offset:])
            if written<=0: raise OSError("provider_adapter_audit_append_incomplete")
            offset+=written
        os.fsync(fd); os.fsync(parent_fd)
        return item
    finally:
        os.close(fd); os.close(parent_fd)

def verify_provider_adapter_audit_log(path:Path)->dict:
    parent_fd,fd=_open(Path(path),os.O_RDONLY)
    try:
        fcntl.flock(fd,fcntl.LOCK_SH); entries,last=_entries(_read_fd(fd))
    finally:
        os.close(fd); os.close(parent_fd)
    return {"valid_chain":True,"event_count":len(entries),"last_entry_sha256":last if entries else None,
      "tamper_evident_local_chain":True,"administrator_resistant":False,"external_durability_verified":False,
      "audit_retention_gate_satisfied":False,"production_access_granted":False,"deployment_triggered":False}

def snapshot_provider_adapter_audit_log(path:Path)->tuple[bytes,list[dict],str]:
    parent_fd,fd=_open(Path(path),os.O_RDONLY)
    try:
        fcntl.flock(fd,fcntl.LOCK_SH); raw=_read_fd(fd); entries,last=_entries(raw)
        return raw,entries,last
    finally:
        os.close(fd); os.close(parent_fd)

def verify_provider_adapter_audit_log_bytes(raw:bytes)->tuple[list[dict],str]:
    if not isinstance(raw,bytes) or len(raw)>MAX_AUDIT_LOG_BYTES:
        raise ValueError("provider_adapter_audit_log_size_invalid")
    return _entries(raw)
