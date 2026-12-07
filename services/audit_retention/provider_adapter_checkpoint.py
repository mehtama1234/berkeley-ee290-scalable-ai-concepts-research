"""Signed checkpoint and bounded export bundle for the provider adapter audit chain."""
from __future__ import annotations
import base64, hashlib, io, json, secrets, zipfile
from datetime import datetime, timezone
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from services.common.strict_json import decode_unique_json
from services.audit_retention.provider_adapter_audit_log import (MAX_AUDIT_LOG_BYTES,
    snapshot_provider_adapter_audit_log, verify_provider_adapter_audit_log_bytes)
from scripts.decision_review_registry_checkpoint import canonical_digest, read_file, MAX_KEY_BYTES

ROOT=Path(__file__).resolve().parents[2]
CHECKPOINT_SCHEMA_PATH=ROOT/"vision/schemas/provider-adapter-audit-checkpoint-v1.schema.json"
CHECKPOINT_SCHEMA_ID="aetherstack.provider-adapter-audit-checkpoint/1"
CHECKPOINT_DOMAIN=b"aetherstack-provider-adapter-audit-checkpoint-v1\0"
MAX_EXPORT_BYTES=MAX_AUDIT_LOG_BYTES+(1024*1024)
MAX_CHECKPOINT_BYTES=1024*1024
EXPORT_SCHEMA="aetherstack.provider-adapter-audit-export/1"
EXPORT_FILES={"manifest.json","checkpoint.json","provider-adapter-audit.jsonl"}

def _schema():
    schema=decode_unique_json(CHECKPOINT_SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return schema

def create_provider_adapter_audit_checkpoint(audit_log_path:Path,custodian_id:str,private_key_path:Path,*,now=None)->tuple[dict,bytes]:
    owner=custodian_id.strip()
    if not owner or len(owner)>200: raise ValueError("provider_audit_checkpoint_custodian_invalid")
    log_raw,entries,last=snapshot_provider_adapter_audit_log(audit_log_path)
    key=serialization.load_pem_private_key(read_file(private_key_path,MAX_KEY_BYTES),password=None)
    if not isinstance(key,Ed25519PrivateKey): raise ValueError("provider_audit_checkpoint_requires_ed25519_private_key")
    public_der=key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    value={"schema":CHECKPOINT_SCHEMA_ID,"checkpoint_id":secrets.token_urlsafe(24),"custodian_id":owner,
      "created_at":(now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat().replace("+00:00","Z"),
      "event_log_sha256":hashlib.sha256(log_raw).hexdigest(),"event_log_size_bytes":len(log_raw),
      "event_count":len(entries),"last_event_sha256":last if entries else None}
    value["checkpoint_sha256"]=canonical_digest(value)
    value["signature"]={"schema":"aetherstack.provider-adapter-audit-checkpoint-signature/1","algorithm":"Ed25519",
      "key_id":hashlib.sha256(public_der).hexdigest(),
      "signature_base64":base64.b64encode(key.sign(CHECKPOINT_DOMAIN+value["checkpoint_sha256"].encode())).decode()}
    Draft202012Validator(_schema(),format_checker=FormatChecker()).validate(value)
    return value,log_raw

def verify_provider_adapter_audit_checkpoint_signature(checkpoint_raw:bytes,public_key_path:Path,
        expected_public_key_sha256:str)->tuple[dict,str]:
    if not isinstance(checkpoint_raw,bytes) or len(checkpoint_raw)>MAX_CHECKPOINT_BYTES: raise ValueError("provider_audit_checkpoint_size_invalid")
    try: checkpoint=decode_unique_json(checkpoint_raw.decode("utf-8"))
    except Exception: raise ValueError("provider_audit_checkpoint_invalid") from None
    Draft202012Validator(_schema(),format_checker=FormatChecker()).validate(checkpoint)
    if canonical_digest({k:v for k,v in checkpoint.items() if k not in {"checkpoint_sha256","signature"}})!=checkpoint["checkpoint_sha256"]:
        raise ValueError("provider_audit_checkpoint_digest_mismatch")
    public_raw=read_file(public_key_path,MAX_KEY_BYTES)
    if hashlib.sha256(public_raw).hexdigest()!=expected_public_key_sha256: raise ValueError("provider_audit_checkpoint_public_key_pin_mismatch")
    public=serialization.load_pem_public_key(public_raw)
    if not isinstance(public,Ed25519PublicKey): raise ValueError("provider_audit_checkpoint_requires_ed25519_public_key")
    public_der=public.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id=hashlib.sha256(public_der).hexdigest()
    if key_id!=checkpoint["signature"]["key_id"]: raise ValueError("provider_audit_checkpoint_signer_key_mismatch")
    try: public.verify(base64.b64decode(checkpoint["signature"]["signature_base64"],validate=True),
      CHECKPOINT_DOMAIN+checkpoint["checkpoint_sha256"].encode())
    except (InvalidSignature,ValueError): raise ValueError("provider_audit_checkpoint_signature_invalid") from None
    return checkpoint,key_id

def verify_provider_adapter_audit_checkpoint_bytes(checkpoint_raw:bytes,log_raw:bytes,public_key_path:Path,
        expected_public_key_sha256:str)->dict:
    checkpoint,key_id=verify_provider_adapter_audit_checkpoint_signature(checkpoint_raw,public_key_path,expected_public_key_sha256)
    entries,_=verify_provider_adapter_audit_log_bytes(log_raw)
    count=checkpoint["event_count"]
    if count>len(entries): raise ValueError("provider_audit_checkpoint_history_truncated")
    lines=log_raw.splitlines(keepends=True)
    prefix=b"".join(lines[:count])
    prefix_last=entries[count-1]["entry_sha256"] if count else None
    if (len(prefix)!=checkpoint["event_log_size_bytes"]
            or hashlib.sha256(prefix).hexdigest()!=checkpoint["event_log_sha256"]
            or prefix_last!=checkpoint["last_event_sha256"]):
        raise ValueError("provider_audit_checkpoint_history_prefix_mismatch")
    return {"valid_checkpoint":True,"checkpoint":checkpoint,"checkpoint_sha256":checkpoint["checkpoint_sha256"],
      "checkpoint_artifact_sha256":hashlib.sha256(checkpoint_raw).hexdigest(),"event_log_prefix":prefix,
      "event_log_sha256":checkpoint["event_log_sha256"],"event_count":count,
      "current_event_count":len(entries),"ledger_has_appends":len(entries)>count,
      "checkpoint_signer_key_id":key_id,"provider_identity_independently_verified":False,
      "external_durability_verified":False,"audit_retention_gate_satisfied":False,
      "production_access_granted":False,"deployment_triggered":False}

def build_provider_adapter_audit_export(checkpoint:dict,log_raw:bytes)->bytes:
    checkpoint_raw=(json.dumps(checkpoint,sort_keys=True,indent=2)+"\n").encode()
    manifest={"schema":EXPORT_SCHEMA,"checkpoint_sha256":checkpoint["checkpoint_sha256"],
      "checkpoint_artifact_sha256":hashlib.sha256(checkpoint_raw).hexdigest(),
      "event_log_sha256":hashlib.sha256(log_raw).hexdigest(),"event_log_size_bytes":len(log_raw),
      "event_count":checkpoint["event_count"]}
    payloads={"manifest.json":(json.dumps(manifest,sort_keys=True,indent=2)+"\n").encode(),
      "checkpoint.json":checkpoint_raw,"provider-adapter-audit.jsonl":log_raw}
    buffer=io.BytesIO()
    with zipfile.ZipFile(buffer,"w",compression=zipfile.ZIP_STORED) as archive:
        for name,payload in payloads.items():
            info=zipfile.ZipInfo(name,date_time=(1980,1,1,0,0,0)); info.compress_type=zipfile.ZIP_STORED
            info.external_attr=(0o100600<<16)
            archive.writestr(info,payload)
    result=buffer.getvalue()
    if len(result)>MAX_EXPORT_BYTES: raise ValueError("provider_audit_export_too_large")
    return result

def verify_provider_adapter_audit_export_bytes(export_raw:bytes,public_key_path:Path,expected_public_key_sha256:str)->dict:
    if not isinstance(export_raw,bytes) or len(export_raw)>MAX_EXPORT_BYTES: raise ValueError("provider_audit_export_size_invalid")
    try:
        with zipfile.ZipFile(io.BytesIO(export_raw),"r") as archive:
            infos=archive.infolist()
            if len(infos)!=len(EXPORT_FILES) or {i.filename for i in infos}!=EXPORT_FILES or any(i.compress_type!=zipfile.ZIP_STORED for i in infos):
                raise ValueError("provider_audit_export_members_invalid")
            if any(i.file_size>MAX_AUDIT_LOG_BYTES for i in infos): raise ValueError("provider_audit_export_member_too_large")
            payloads={name:archive.read(name) for name in EXPORT_FILES}
    except (zipfile.BadZipFile,KeyError,OSError): raise ValueError("provider_audit_export_invalid") from None
    manifest=decode_unique_json(payloads["manifest.json"].decode("utf-8"))
    checkpoint_raw=payloads["checkpoint.json"]; log_raw=payloads["provider-adapter-audit.jsonl"]
    if (not isinstance(manifest,dict) or set(manifest)!={"schema","checkpoint_sha256","checkpoint_artifact_sha256","event_log_sha256","event_log_size_bytes","event_count"}
            or manifest.get("schema")!=EXPORT_SCHEMA or hashlib.sha256(checkpoint_raw).hexdigest()!=manifest.get("checkpoint_artifact_sha256")
            or hashlib.sha256(log_raw).hexdigest()!=manifest.get("event_log_sha256") or len(log_raw)!=manifest.get("event_log_size_bytes")):
        raise ValueError("provider_audit_export_manifest_mismatch")
    report=verify_provider_adapter_audit_checkpoint_bytes(checkpoint_raw,log_raw,public_key_path,expected_public_key_sha256)
    if manifest.get("checkpoint_sha256")!=report["checkpoint_sha256"] or manifest.get("event_count")!=report["event_count"]:
        raise ValueError("provider_audit_export_checkpoint_binding_mismatch")
    if report["event_log_prefix"]!=log_raw:
        raise ValueError("provider_audit_export_contains_uncheckpointed_events")
    if export_raw!=build_provider_adapter_audit_export(report["checkpoint"],log_raw):
        raise ValueError("provider_audit_export_encoding_not_canonical")
    return {**report,"export_sha256":hashlib.sha256(export_raw).hexdigest(),
      "export_artifact_bytes":export_raw,"checkpoint_artifact_bytes":checkpoint_raw,"event_log_prefix":log_raw,
      "external_durability_verified":False,"audit_retention_gate_satisfied":False,
      "production_access_granted":False,"deployment_triggered":False}

def restore_provider_adapter_audit_log_bytes(export_raw:bytes,public_key_path:Path,
        expected_public_key_sha256:str)->tuple[bytes,dict]:
    """Recover only the exact signed checkpoint prefix; callers must create a new file."""
    verified=verify_provider_adapter_audit_export_bytes(export_raw,public_key_path,expected_public_key_sha256)
    restored=verified["event_log_prefix"]
    return restored,{"recovery_source_checkpoint_sha256":verified["checkpoint_sha256"],
      "recovery_source_checkpoint_artifact_sha256":verified["checkpoint_artifact_sha256"],
      "recovery_source_export_sha256":verified["export_sha256"],
      "restored_event_count":verified["event_count"],
      "restored_event_log_sha256":hashlib.sha256(restored).hexdigest(),
      "recovery_restores_checkpointed_prefix_only":True,
      "later_uncheckpointed_events_recovered":False,
      "external_durability_verified":False,"audit_retention_gate_satisfied":False,
      "production_access_granted":False,"deployment_triggered":False}
