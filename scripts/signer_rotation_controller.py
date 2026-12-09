#!/usr/bin/env python3
"""Create and consume signed, one-time signer-rotation intents; never deploys."""
from __future__ import annotations
import argparse, base64, fcntl, hashlib, json, os, re, secrets, stat, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable
from jsonschema import Draft202012Validator
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_registry_checkpoint import canonical_digest, read_file, MAX_BYTES, MAX_KEY_BYTES
from services.common.strict_json import decode_unique_json

POLICY_SCHEMA=ROOT/"vision/schemas/signer-rotation-controller-policy-v2.schema.json"
DECISION_SCHEMA=ROOT/"vision/schemas/signer-rotation-controller-decision-v2.schema.json"
MAX_LEDGER=32*1024*1024
SHA256=re.compile(r"^[0-9a-f]{64}$")
REQUIRED_CANDIDATE_GATES={"identity":"aetherstack:gate:identity","tenant_isolation":"aetherstack:gate:isolation",
  "audit_retention":"aetherstack:gate:audit","deployment":"aetherstack:gate:deployment","recovery":"aetherstack:gate:recovery"}
DOMAIN=b"aetherstack-signer-rotation-controller-decision-v1\0"
EVALUATION_DOMAIN=b"aetherstack-signer-rotation-candidate-evaluation-v1\0"
CHECKPOINT_DOMAIN=b"aetherstack-signer-rotation-intent-ledger-checkpoint-v1\0"
CHECKPOINT_SCHEMA=ROOT/"vision/schemas/signer-rotation-intent-ledger-checkpoint-v1.schema.json"

def _schema(path):
    value=decode_unique_json(path.read_text(encoding="utf-8")); Draft202012Validator.check_schema(value); return value
def _time(value):
    result=datetime.fromisoformat(value.replace("Z","+00:00"))
    if result.utcoffset() is None: raise ValueError("controller_timestamp_requires_timezone")
    return result.astimezone(timezone.utc)
def _read_json(path, limit=MAX_BYTES):
    raw=read_file(path,limit); value=decode_unique_json(raw.decode("utf-8"))
    if not isinstance(value,dict): raise ValueError("controller_input_must_be_object")
    return raw,value
def _validate_policy(raw, pin, now):
    if hashlib.sha256(raw).hexdigest()!=pin: raise ValueError("controller_policy_pin_mismatch")
    policy=decode_unique_json(raw.decode("utf-8")); Draft202012Validator(_schema(POLICY_SCHEMA)).validate(policy)
    if _time(policy["issued_at"])>now or _time(policy["expires_at"])<=now: raise ValueError("controller_policy_not_current")
    if _time(policy["expires_at"])<=_time(policy["issued_at"]): raise ValueError("controller_policy_interval_invalid")
    return policy
def _validate_candidate(candidate, evaluator_public_key_path, expected_key_sha256):
    """Require the evaluator's complete evidence summary before issuing an intent.

    This is a structural integrity check, not independent proof of Workbench evidence;
    the signed decision remains an external controller action and never deploys.
    """
    if candidate.get("schema")!="aetherstack.signer-rotation-release-candidate-evaluation/2": raise ValueError("release_candidate_schema_invalid")
    if any(candidate.get(flag) is not False for flag in ("external_release_authorized","deployment_triggered","production_access_granted","production_readiness")): raise ValueError("release_candidate_authorization_flags_invalid")
    for field in ("tenant_namespace","handoff_sha256","handoff_file_sha256","gate_export_sha256"):
        if not isinstance(candidate.get(field),str) or not SHA256.fullmatch(candidate[field]): raise ValueError("release_candidate_provenance_invalid")
    try:
        generated=_time(candidate["generated_at"])
        endpoint=candidate["api_endpoint"]
        origin=candidate["api_origin"]
    except (KeyError,TypeError,ValueError): raise ValueError("release_candidate_provenance_invalid") from None
    if not isinstance(endpoint,str) or not endpoint.startswith("https://") or not isinstance(origin,str) or not origin.startswith("https://"):
        raise ValueError("release_candidate_provenance_invalid")
    summaries=candidate.get("verified_gate_summaries")
    if not isinstance(summaries,list) or len(summaries)!=len(REQUIRED_CANDIDATE_GATES): raise ValueError("release_candidate_gate_summary_incomplete")
    by_id={}
    for item in summaries:
        if not isinstance(item,dict) or item.get("gate_id") not in REQUIRED_CANDIDATE_GATES or item["gate_id"] in by_id: raise ValueError("release_candidate_gate_summary_invalid")
        if item.get("authorization_role")!=REQUIRED_CANDIDATE_GATES[item["gate_id"]] or item.get("status") not in {"satisfied","accepted_exception"}: raise ValueError("release_candidate_gate_summary_invalid")
        if not all(isinstance(item.get(field),str) and item[field].strip() for field in ("actor_sub","review_scope","expires_at")): raise ValueError("release_candidate_gate_summary_invalid")
        try: expires=_time(item["expires_at"])
        except (TypeError,ValueError): raise ValueError("release_candidate_gate_summary_invalid") from None
        if expires<=generated: raise ValueError("release_candidate_gate_summary_invalid")
        if not isinstance(item.get("evidence_sha256"),str) or not SHA256.fullmatch(item["evidence_sha256"]): raise ValueError("release_candidate_gate_summary_invalid")
        by_id[item["gate_id"]]=item
    if set(by_id)!=set(REQUIRED_CANDIDATE_GATES): raise ValueError("release_candidate_gate_summary_incomplete")
    if len({item["review_scope"] for item in by_id.values()})!=1: raise ValueError("release_candidate_gate_scope_mismatch")
    if by_id["deployment"]["evidence_sha256"]!=candidate["handoff_sha256"]: raise ValueError("release_candidate_deployment_digest_mismatch")
    exceptions=candidate.get("accepted_exceptions",[])
    if not isinstance(exceptions,list) or set(exceptions)!={k for k,v in by_id.items() if v["status"]=="accepted_exception"}: raise ValueError("release_candidate_exceptions_invalid")
    signature=candidate.get("evaluation_signature")
    if not isinstance(signature,dict) or signature.get("schema")!="aetherstack.signer-rotation-candidate-evaluation-signature/1": raise ValueError("release_candidate_signature_missing")
    public_raw=read_file(evaluator_public_key_path,MAX_KEY_BYTES)
    if hashlib.sha256(public_raw).hexdigest()!=expected_key_sha256: raise ValueError("candidate_evaluator_public_key_pin_mismatch")
    public=serialization.load_pem_public_key(public_raw)
    if not isinstance(public,Ed25519PublicKey): raise ValueError("candidate_evaluator_requires_ed25519")
    der=public.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id=hashlib.sha256(der).hexdigest()
    if signature.get("algorithm")!="Ed25519" or signature.get("key_id")!=key_id: raise ValueError("candidate_evaluator_key_identity_mismatch")
    unsigned={k:v for k,v in candidate.items() if k!="evaluation_signature"}
    try: public.verify(base64.b64decode(signature["signature_base64"],validate=True),EVALUATION_DOMAIN+canonical_digest(unsigned).encode())
    except (KeyError,InvalidSignature,ValueError): raise ValueError("release_candidate_signature_invalid") from None
    return candidate
def _validate_controller_identity_acceptance(report:dict):
    if (not isinstance(report,dict) or report.get("valid_receipt") is not True
            or report.get("controller_fetch_identity_accepted") is not True
            or report.get("status")!="verified_current" or report.get("authorization_changed") is not False
            or report.get("production_access_granted") is not False):
        raise ValueError("controller_fetch_identity_acceptance_not_current")
    if (report.get("roles")!=["aetherstack:read"] or report.get("max_token_lifetime_seconds")!=300
            or not isinstance(report.get("receipt_sha256"),str) or not SHA256.fullmatch(report["receipt_sha256"])):
        raise ValueError("controller_fetch_identity_acceptance_invalid")
    for field in ("reviewer_id","environment_id","issuer","jwks_url","audience","service_subject",
                  "tenant_namespace","revocation_runbook_version","revocation_runbook_sha256","expires_at"):
        value=report.get(field)
        if not isinstance(value,str) or not value.strip(): raise ValueError("controller_fetch_identity_acceptance_invalid")
    if not SHA256.fullmatch(report["tenant_namespace"]) or not SHA256.fullmatch(report["revocation_runbook_sha256"]):
        raise ValueError("controller_fetch_identity_acceptance_invalid")
    return report

def create_decision(candidate_path:Path,policy_path:Path,policy_sha256:str,controller_id:str,rationale:str,*,evaluator_public_key_path:Path,
                    controller_identity_verifier:Callable[[],dict],live_candidate_verifier:Callable[[dict,dict],None],now=None):
    instant=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    policy_raw,policy=_read_json(policy_path); policy=_validate_policy(policy_raw,policy_sha256,instant)
    candidate_raw,candidate=_read_json(candidate_path)
    _validate_candidate(candidate,evaluator_public_key_path,policy["candidate_evaluator_public_key_sha256"])
    generated=_time(candidate.get("generated_at"))
    if generated>instant or (instant-generated).total_seconds()>policy["max_candidate_age_seconds"]: raise ValueError("release_candidate_stale_or_future")
    identity_acceptance=_validate_controller_identity_acceptance(controller_identity_verifier())
    live_candidate_verifier(candidate,identity_acceptance)
    exceptions=candidate.get("accepted_exceptions",[])
    if not isinstance(exceptions,list) or any(x not in {"identity","tenant_isolation","audit_retention","deployment","recovery"} for x in exceptions): raise ValueError("release_candidate_exceptions_invalid")
    decision="allow" if candidate.get("candidate_decision")=="allow" and not candidate.get("blockers") else "deny"
    if exceptions and (policy["accepted_exception_policy"]!="allow_if_listed" or not set(exceptions)<=set(policy["allowed_exception_gate_ids"])): decision="deny"
    if not controller_id.strip() or not rationale.strip(): raise ValueError("controller_identity_and_rationale_required")
    issued=instant; expires=issued+timedelta(seconds=policy["intent_ttl_seconds"])
    value={"schema":"aetherstack.signer-rotation-controller-decision/2","decision_id":secrets.token_urlsafe(24),
      "controller_id":controller_id,"decision":decision,"issued_at":issued.isoformat().replace("+00:00","Z"),
      "expires_at":expires.isoformat().replace("+00:00","Z"),"intent_id":secrets.token_urlsafe(32),
      "tenant_namespace":candidate.get("tenant_namespace"),"handoff_sha256":candidate.get("handoff_sha256"),
      "candidate_report_sha256":hashlib.sha256(candidate_raw).hexdigest(),"policy_id":policy["policy_id"],
      "policy_version":policy["version"],"policy_sha256":policy_sha256,"accepted_exceptions":exceptions,
      "controller_identity_acceptance_sha256":identity_acceptance["receipt_sha256"],
      "controller_fetch_subject":identity_acceptance["service_subject"],
      "rationale":rationale.strip()}
    value["decision_sha256"]=canonical_digest(value)
    Draft202012Validator(_schema(DECISION_SCHEMA)).validate(value)
    return value
def sign_decision(decision_path:Path,private_key_path:Path):
    _,decision=_read_json(decision_path); Draft202012Validator(_schema(DECISION_SCHEMA)).validate(decision)
    if canonical_digest({k:v for k,v in decision.items() if k!="decision_sha256"})!=decision["decision_sha256"]: raise ValueError("controller_decision_digest_mismatch")
    key=serialization.load_pem_private_key(read_file(private_key_path,MAX_KEY_BYTES),password=None)
    if not isinstance(key,Ed25519PrivateKey): raise ValueError("controller_signing_requires_ed25519")
    pub=key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id=hashlib.sha256(pub).hexdigest(); signature=key.sign(DOMAIN+decision["decision_sha256"].encode())
    return {"schema":"aetherstack.signer-rotation-controller-signature/1","decision_sha256":decision["decision_sha256"],"key_id":key_id,"signature_base64":base64.b64encode(signature).decode()}
def _ledger_entries(fd):
    os.lseek(fd,0,os.SEEK_SET); data=b""
    while True:
        block=os.read(fd,65536)
        if not block: break
        data+=block
        if len(data)>MAX_LEDGER: raise ValueError("intent_ledger_too_large")
    entries=[]; previous="0"*64
    if data and not data.endswith(b"\n"): raise ValueError("intent_ledger_truncated")
    seen=set()
    for line in data.splitlines():
        item=decode_unique_json(line.decode("utf-8"))
        if not isinstance(item,dict) or set(item)!={"sequence","intent_id","decision_sha256","consumed_at","previous_entry_sha256","entry_sha256"}: raise ValueError("intent_ledger_entry_invalid")
        digest=item.pop("entry_sha256",None)
        if (type(item.get("sequence")) is not int or item["sequence"]!=len(entries)+1
                or not isinstance(item.get("intent_id"),str) or not item["intent_id"] or item["intent_id"] in seen
                or not isinstance(item.get("decision_sha256"),str) or not SHA256.fullmatch(item["decision_sha256"])
                or not isinstance(digest,str) or not SHA256.fullmatch(digest)
                or item.get("previous_entry_sha256")!=previous or canonical_digest(item)!=digest): raise ValueError("intent_ledger_chain_invalid")
        _time(item["consumed_at"]); seen.add(item["intent_id"])
        item["entry_sha256"]=digest; entries.append(item); previous=digest
    return entries,previous
def verify_intent_ledger(ledger_path:Path):
    fd=os.open(ledger_path,os.O_RDONLY|getattr(os,"O_NOFOLLOW",0))
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_mode&0o077: raise ValueError("intent_ledger_must_be_private_regular_file")
        fcntl.flock(fd,fcntl.LOCK_SH); entries,last=_ledger_entries(fd)
    finally: os.close(fd)
    return {"valid_ledger":True,"entry_count":len(entries),"last_entry_sha256":last if entries else None,
            "external_release_authorized":False,"deployment_triggered":False,"production_access_granted":False}
def _locked_ledger_snapshot(path:Path):
    fd=os.open(path,os.O_RDONLY|getattr(os,"O_NOFOLLOW",0))
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_mode&0o077: raise ValueError("intent_ledger_must_be_private_regular_file")
        fcntl.flock(fd,fcntl.LOCK_SH); entries,last=_ledger_entries(fd)
        os.lseek(fd,0,os.SEEK_SET); chunks=[]; size=0
        while True:
            block=os.read(fd,65536)
            if not block: break
            size+=len(block)
            if size>MAX_LEDGER: raise ValueError("intent_ledger_too_large")
            chunks.append(block)
        raw=b"".join(chunks)
        return raw,entries,last
    finally: os.close(fd)
def create_ledger_checkpoint(ledger_path:Path,custodian_id:str,private_key_path:Path):
    owner=custodian_id.strip()
    if not owner or len(owner)>200: raise ValueError("ledger_checkpoint_custodian_invalid")
    raw,entries,last=_locked_ledger_snapshot(ledger_path)
    key=serialization.load_pem_private_key(read_file(private_key_path,MAX_KEY_BYTES),password=None)
    if not isinstance(key,Ed25519PrivateKey): raise ValueError("ledger_checkpoint_requires_ed25519_private_key")
    public_der=key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id=hashlib.sha256(public_der).hexdigest()
    value={"schema":"aetherstack.signer-rotation-intent-ledger-checkpoint/1","checkpoint_id":secrets.token_urlsafe(24),
      "custodian_id":owner,"created_at":datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),
      "ledger_sha256":hashlib.sha256(raw).hexdigest(),"entry_count":len(entries),"last_entry_sha256":last if entries else None}
    value["checkpoint_sha256"]=canonical_digest(value)
    signature=key.sign(CHECKPOINT_DOMAIN+value["checkpoint_sha256"].encode())
    value["signature"]={"schema":"aetherstack.signer-rotation-intent-ledger-checkpoint-signature/1","algorithm":"Ed25519",
      "key_id":key_id,"signature_base64":base64.b64encode(signature).decode()}
    Draft202012Validator(_schema(CHECKPOINT_SCHEMA)).validate(value)
    return value
def verify_ledger_checkpoint_bytes(checkpoint_raw:bytes,ledger_path:Path,public_key_path:Path,expected_public_key_sha256:str):
    if not isinstance(checkpoint_raw,bytes) or len(checkpoint_raw)>MAX_BYTES: raise ValueError("ledger_checkpoint_size_invalid")
    checkpoint=decode_unique_json(checkpoint_raw.decode("utf-8"))
    if not isinstance(checkpoint,dict): raise ValueError("ledger_checkpoint_must_be_object")
    Draft202012Validator(_schema(CHECKPOINT_SCHEMA)).validate(checkpoint)
    if canonical_digest({k:v for k,v in checkpoint.items() if k not in {"checkpoint_sha256","signature"}})!=checkpoint["checkpoint_sha256"]: raise ValueError("ledger_checkpoint_digest_mismatch")
    public_raw=read_file(public_key_path,MAX_KEY_BYTES)
    if hashlib.sha256(public_raw).hexdigest()!=expected_public_key_sha256: raise ValueError("ledger_checkpoint_public_key_pin_mismatch")
    public=serialization.load_pem_public_key(public_raw)
    if not isinstance(public,Ed25519PublicKey): raise ValueError("ledger_checkpoint_requires_ed25519_public_key")
    public_der=public.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id=hashlib.sha256(public_der).hexdigest()
    if key_id!=checkpoint["signature"]["key_id"]: raise ValueError("ledger_checkpoint_signer_key_mismatch")
    try: public.verify(base64.b64decode(checkpoint["signature"]["signature_base64"],validate=True),CHECKPOINT_DOMAIN+checkpoint["checkpoint_sha256"].encode())
    except (InvalidSignature,ValueError): raise ValueError("ledger_checkpoint_signature_invalid") from None
    raw,entries,_=_locked_ledger_snapshot(ledger_path)
    lines=raw.splitlines(keepends=True); count=checkpoint["entry_count"]
    if len(entries)<count: raise ValueError("ledger_checkpoint_does_not_match_history")
    prefix=b"".join(lines[:count]); prefix_tail=entries[count-1]["entry_sha256"] if count else None
    if (len(lines)<count or hashlib.sha256(prefix).hexdigest()!=checkpoint["ledger_sha256"]
            or prefix_tail!=checkpoint["last_entry_sha256"]): raise ValueError("ledger_checkpoint_does_not_match_history")
    if _time(checkpoint["created_at"])>datetime.now(timezone.utc): raise ValueError("ledger_checkpoint_timestamp_in_future")
    return {"valid_checkpoint":True,"checkpoint_id":checkpoint["checkpoint_id"],"checkpoint_sha256":checkpoint["checkpoint_sha256"],
      "custodian_id_claim":checkpoint["custodian_id"],"custodian_identity_independently_verified":False,
      "ledger_sha256":checkpoint["ledger_sha256"],"entry_count":checkpoint["entry_count"],
      "current_ledger_entry_count":len(entries),"ledger_has_appends":len(entries)>count,
      "current_ledger_sha256":hashlib.sha256(raw).hexdigest(),"last_entry_sha256":checkpoint["last_entry_sha256"],
      "checkpoint_signer_key_id":key_id,"checkpoint_trust_pin_sha256":expected_public_key_sha256,
      "external_anchor_independently_observed":False,"external_release_authorized":False,"deployment_triggered":False,"production_access_granted":False}
def verify_ledger_checkpoint(checkpoint_path:Path,ledger_path:Path,public_key_path:Path,expected_public_key_sha256:str):
    return verify_ledger_checkpoint_bytes(read_file(checkpoint_path,MAX_BYTES),ledger_path,public_key_path,expected_public_key_sha256)

def verify_candidate_against_live_workbench(candidate:dict,*,handoff_path:Path,api_url:str,tenant_id:str,
                                           bearer_token:str,identity_acceptance:dict):
    """Independently fetch and recompute the tenant candidate at controller time."""
    from scripts.evaluate_signer_rotation_release_candidate import fetch_gate_export, evaluate_candidate
    raw,endpoint,origin=fetch_gate_export(api_url,bearer_token)
    fresh=evaluate_candidate(handoff_path,raw,tenant_id,api_endpoint=endpoint,api_origin=origin)
    observed_identity=fresh.get("controller_fetch_identity")
    expected_identity={"subject":identity_acceptance["service_subject"],
      "tenant_namespace":identity_acceptance["tenant_namespace"],"issuer":identity_acceptance["issuer"],
      "audience":identity_acceptance["audience"],"roles":identity_acceptance["roles"]}
    if not isinstance(observed_identity,dict) or any(observed_identity.get(k)!=v for k,v in expected_identity.items()):
        raise ValueError("controller_fetch_token_identity_does_not_match_acceptance")
    lifetime=observed_identity.get("token_lifetime_seconds")
    if type(lifetime) is not int or not 0<lifetime<=identity_acceptance["max_token_lifetime_seconds"]:
        raise ValueError("controller_fetch_token_lifetime_does_not_match_acceptance")
    observed={k:v for k,v in candidate.items() if k not in {"evaluation_signature","generated_at"}}
    current={k:v for k,v in fresh.items() if k!="generated_at"}
    if observed!=current: raise ValueError("candidate_report_differs_from_live_workbench_state")
    return {"live_gate_export_sha256":hashlib.sha256(raw).hexdigest(),"tenant_namespace":fresh["tenant_namespace"]}

def consume_intent(decision_path:Path,signature_path:Path,public_key_path:Path,expected_public_key_sha256:str,
                   policy_path:Path,policy_sha256:str,candidate_path:Path,ledger_path:Path,*,evaluator_public_key_path:Path,
                   controller_identity_verifier:Callable[[],dict],live_candidate_verifier:Callable[[dict,dict],None],now=None):
    instant=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    _,d=_read_json(decision_path); _,sig=_read_json(signature_path); policy_raw,_=_read_json(policy_path); policy=_validate_policy(policy_raw,policy_sha256,instant)
    candidate_raw,candidate=_read_json(candidate_path)
    Draft202012Validator(_schema(DECISION_SCHEMA)).validate(d)
    if canonical_digest({k:v for k,v in d.items() if k!="decision_sha256"})!=d["decision_sha256"]: raise ValueError("controller_decision_digest_mismatch")
    if sig.get("schema")!="aetherstack.signer-rotation-controller-signature/1" or sig.get("decision_sha256")!=d["decision_sha256"]: raise ValueError("controller_signature_binding_invalid")
    pubraw=read_file(public_key_path,MAX_KEY_BYTES)
    if hashlib.sha256(pubraw).hexdigest()!=expected_public_key_sha256: raise ValueError("controller_public_key_pin_mismatch")
    pub=serialization.load_pem_public_key(pubraw)
    if not isinstance(pub,Ed25519PublicKey): raise ValueError("controller_verification_requires_ed25519")
    der=pub.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    if hashlib.sha256(der).hexdigest()!=sig.get("key_id"): raise ValueError("controller_signature_key_identity_mismatch")
    try: pub.verify(base64.b64decode(sig["signature_base64"],validate=True),DOMAIN+d["decision_sha256"].encode())
    except (InvalidSignature,ValueError): raise ValueError("controller_signature_invalid") from None
    if d["policy_sha256"]!=policy_sha256 or d["policy_id"]!=policy["policy_id"] or d["policy_version"]!=policy["version"]: raise ValueError("decision_policy_binding_mismatch")
    if d["candidate_report_sha256"]!=hashlib.sha256(candidate_raw).hexdigest() or d["tenant_namespace"]!=candidate.get("tenant_namespace") or d["handoff_sha256"]!=candidate.get("handoff_sha256"): raise ValueError("decision_candidate_binding_mismatch")
    _validate_candidate(candidate,evaluator_public_key_path,policy["candidate_evaluator_public_key_sha256"])
    identity_acceptance=_validate_controller_identity_acceptance(controller_identity_verifier())
    if (d["controller_identity_acceptance_sha256"]!=identity_acceptance["receipt_sha256"]
            or d["controller_fetch_subject"]!=identity_acceptance["service_subject"]):
        raise ValueError("controller_identity_acceptance_decision_binding_mismatch")
    live_candidate_verifier(candidate,identity_acceptance)
    if _time(d["issued_at"])>instant or _time(d["expires_at"])<=instant or _time(d["expires_at"])<=_time(d["issued_at"]): raise ValueError("controller_intent_expired_or_invalid")
    if d["decision"]!="allow" or candidate.get("candidate_decision")!="allow" or candidate.get("blockers"): raise ValueError("controller_intent_not_allowable")
    if d["accepted_exceptions"]!=candidate.get("accepted_exceptions",[]) or (d["accepted_exceptions"] and (policy["accepted_exception_policy"]!="allow_if_listed" or not set(d["accepted_exceptions"])<=set(policy["allowed_exception_gate_ids"]))): raise ValueError("controller_exception_policy_violation")
    flags=os.O_RDWR|os.O_CREAT|getattr(os,"O_NOFOLLOW",0)
    fd=os.open(ledger_path,flags,0o600)
    try:
        st=os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_mode&0o077: raise ValueError("intent_ledger_must_be_private_regular_file")
        fcntl.flock(fd,fcntl.LOCK_EX); entries,previous=_ledger_entries(fd)
        if any(e.get("intent_id")==d["intent_id"] for e in entries): raise ValueError("controller_intent_already_consumed")
        item={"sequence":len(entries)+1,"intent_id":d["intent_id"],"decision_sha256":d["decision_sha256"],"consumed_at":instant.isoformat().replace("+00:00","Z"),"previous_entry_sha256":previous}
        item["entry_sha256"]=canonical_digest(item); line=(json.dumps(item,sort_keys=True,separators=(",",":"))+"\n").encode()
        os.lseek(fd,0,os.SEEK_END)
        offset=0
        while offset<len(line): offset+=os.write(fd,line[offset:])
        os.fsync(fd)
    finally: os.close(fd)
    return {"intent_consumed":True,"intent_id":d["intent_id"],"decision_sha256":d["decision_sha256"],"ledger_entry_sha256":item["entry_sha256"],"external_release_authorized":False,"deployment_triggered":False,"production_access_granted":False}

def main():
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest="command",required=True)
    def add_live_identity_args(parser):
        parser.add_argument("--handoff",required=True,type=Path); parser.add_argument("--api-url",required=True)
        parser.add_argument("--tenant-id",required=True); parser.add_argument("--token-env",default="AETHERSTACK_RELEASE_CONTROLLER_BEARER_TOKEN")
        parser.add_argument("--identity-receipt",required=True,type=Path); parser.add_argument("--identity-signature",required=True,type=Path)
        parser.add_argument("--identity-public-key",required=True,type=Path); parser.add_argument("--identity-trust-manifest",required=True,type=Path)
        parser.add_argument("--identity-trust-manifest-sha256",required=True); parser.add_argument("--identity-revocation-runbook",required=True,type=Path)
        parser.add_argument("--identity-revocation-runbook-version",required=True); parser.add_argument("--environment-id",required=True)
        parser.add_argument("--oidc-issuer",required=True); parser.add_argument("--oidc-jwks-url",required=True)
        parser.add_argument("--oidc-audience",required=True); parser.add_argument("--service-subject",required=True)
    c=sub.add_parser("create"); c.add_argument("--candidate",required=True,type=Path); c.add_argument("--policy",required=True,type=Path); c.add_argument("--policy-sha256",required=True); c.add_argument("--evaluator-public-key",required=True,type=Path); add_live_identity_args(c); c.add_argument("--controller-id",required=True); c.add_argument("--rationale",required=True); c.add_argument("--output",required=True,type=Path)
    s=sub.add_parser("sign"); s.add_argument("decision",type=Path); s.add_argument("--private-key",required=True,type=Path); s.add_argument("--output",required=True,type=Path)
    x=sub.add_parser("consume"); x.add_argument("decision",type=Path); x.add_argument("--signature",required=True,type=Path); x.add_argument("--public-key",required=True,type=Path); x.add_argument("--public-key-sha256",required=True); x.add_argument("--policy",required=True,type=Path); x.add_argument("--policy-sha256",required=True); x.add_argument("--candidate",required=True,type=Path); x.add_argument("--evaluator-public-key",required=True,type=Path); add_live_identity_args(x); x.add_argument("--ledger",required=True,type=Path)
    v=sub.add_parser("verify-ledger"); v.add_argument("ledger",type=Path)
    cp=sub.add_parser("checkpoint-ledger"); cp.add_argument("ledger",type=Path); cp.add_argument("--custodian-id",required=True); cp.add_argument("--private-key",required=True,type=Path); cp.add_argument("--output",required=True,type=Path)
    vc=sub.add_parser("verify-checkpoint"); vc.add_argument("checkpoint",type=Path); vc.add_argument("--ledger",required=True,type=Path); vc.add_argument("--public-key",required=True,type=Path); vc.add_argument("--public-key-sha256",required=True)
    a=p.parse_args()
    try:
        if a.command in {"create","consume"}:
            token=os.environ.get(a.token_env,"")
            from scripts.verify_controller_fetch_identity_acceptance import verify as verify_identity_acceptance
            def verify_identity():
                return verify_identity_acceptance(receipt_path=a.identity_receipt,signature_path=a.identity_signature,
                  public_key_path=a.identity_public_key,trust_manifest_path=a.identity_trust_manifest,
                  trust_manifest_sha256=a.identity_trust_manifest_sha256,revocation_runbook_path=a.identity_revocation_runbook,
                  revocation_runbook_version=a.identity_revocation_runbook_version,environment_id=a.environment_id,
                  issuer=a.oidc_issuer,jwks_url=a.oidc_jwks_url,audience=a.oidc_audience,
                  service_subject=a.service_subject,tenant_id=a.tenant_id)
            def verify_live(candidate,identity_acceptance):
                verify_candidate_against_live_workbench(candidate,handoff_path=a.handoff,api_url=a.api_url,
                  tenant_id=a.tenant_id,bearer_token=token,identity_acceptance=identity_acceptance)
        if a.command=="create":
            from scripts.safe_artifact import atomic_create_artifact
            result=create_decision(a.candidate,a.policy,a.policy_sha256,a.controller_id,a.rationale,evaluator_public_key_path=a.evaluator_public_key,controller_identity_verifier=verify_identity,live_candidate_verifier=verify_live); atomic_create_artifact(a.output,(json.dumps(result,sort_keys=True,indent=2)+"\n").encode(),mode=0o600)
        elif a.command=="sign":
            from scripts.safe_artifact import atomic_create_artifact
            result=sign_decision(a.decision,a.private_key); atomic_create_artifact(a.output,(json.dumps(result,sort_keys=True,indent=2)+"\n").encode(),mode=0o600)
        elif a.command=="consume": result=consume_intent(a.decision,a.signature,a.public_key,a.public_key_sha256,a.policy,a.policy_sha256,a.candidate,a.ledger,evaluator_public_key_path=a.evaluator_public_key,controller_identity_verifier=verify_identity,live_candidate_verifier=verify_live)
        elif a.command=="verify-ledger": result=verify_intent_ledger(a.ledger)
        elif a.command=="checkpoint-ledger":
            from scripts.safe_artifact import atomic_create_artifact
            result=create_ledger_checkpoint(a.ledger,a.custodian_id,a.private_key); atomic_create_artifact(a.output,(json.dumps(result,sort_keys=True,indent=2)+"\n").encode(),mode=0o600)
        else: result=verify_ledger_checkpoint(a.checkpoint,a.ledger,a.public_key,a.public_key_sha256)
    except Exception as exc: print(json.dumps({"ok":False,"error":str(exc),"external_release_authorized":False,"deployment_triggered":False},sort_keys=True)); return 2
    print(json.dumps({"ok":True,**result},sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
