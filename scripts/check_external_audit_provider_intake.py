#!/usr/bin/env python3
"""Preflight a secret-free provider intake contract without enabling production access."""
from __future__ import annotations
import argparse, json, re, sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from jsonschema import Draft202012Validator
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_registry_checkpoint import read_file, MAX_BYTES
from services.common.strict_json import decode_unique_json

SCHEMA_PATH=ROOT/"vision/schemas/external-audit-provider-intake-v1.schema.json"
TEMPLATE_PATH=ROOT/"vision/templates/external-audit-provider-intake-v1.json"
UNSET={"", "UNSET", "UNSELECTED", "TBD"}
SHA256=re.compile(r"^[0-9a-f]{64}$")

def _time(value,path,blockers):
    try: result=datetime.fromisoformat(value.replace("Z","+00:00"))
    except (AttributeError,ValueError): blockers.append(path+":invalid_timestamp"); return None
    if result.utcoffset() is None: blockers.append(path+":timezone_required"); return None
    result=result.astimezone(timezone.utc)
    if result>datetime.now(timezone.utc): blockers.append(path+":future_timestamp")
    return result
def _walk_unset(value,path=""):
    found=[]
    if isinstance(value,dict):
        for key,item in value.items(): found.extend(_walk_unset(item,path+"/"+key))
    elif isinstance(value,list):
        for index,item in enumerate(value): found.extend(_walk_unset(item,path+"/"+str(index)))
    elif isinstance(value,str) and value in UNSET: found.append(path+":unset")
    return found
def evaluate_intake(raw:bytes)->dict:
    blockers=[]
    try: value=decode_unique_json(raw.decode("utf-8"))
    except Exception: return _report(["intake:strict_json_invalid"])
    if not isinstance(value,dict): return _report(["intake:root_must_be_object"])
    schema=decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8")); Draft202012Validator.check_schema(schema)
    errors=list(Draft202012Validator(schema).iter_errors(value))
    if errors:
        for error in errors:
            pointer="/"+"/".join(str(part) for part in error.absolute_path)
            blockers.append("schema:"+(pointer or "/")+":"+error.validator)
    blockers.extend(_walk_unset(value))
    if value.get("status")!="operator_reviewed": blockers.append("review:operator_review_required")
    provider=value.get("provider",{}) if isinstance(value.get("provider"),dict) else {}
    endpoint=provider.get("service_endpoint")
    if isinstance(endpoint,str) and endpoint not in UNSET:
        try:
            parsed=urlsplit(endpoint)
            if parsed.scheme.lower()!="https" or not parsed.hostname or parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
                blockers.append("provider:service_endpoint_must_be_https_without_credentials_query_or_fragment")
            elif parsed.hostname.endswith(".example"): blockers.append("provider:placeholder_endpoint")
            _=parsed.port
        except ValueError: blockers.append("provider:service_endpoint_invalid")
    auth=value.get("authentication",{}) if isinstance(value.get("authentication"),dict) else {}
    credential=auth.get("credential_reference")
    if isinstance(credential,str) and credential not in UNSET and not credential.startswith(("secret://","workload-identity://","kms://","cert://")):
        blockers.append("authentication:credential_must_be_secret_manager_or_identity_reference")
    receipt=value.get("receipt_contract",{}) if isinstance(value.get("receipt_contract"),dict) else {}
    if isinstance(receipt.get("signer_key_sha256"),str) and receipt["signer_key_sha256"] not in UNSET and not SHA256.fullmatch(receipt["signer_key_sha256"]):
        blockers.append("receipt_contract:signer_key_digest_invalid")
    retention=value.get("retention",{}) if isinstance(value.get("retention"),dict) else {}
    if isinstance(retention.get("minimum_days"),int) and retention["minimum_days"]<=0: blockers.append("retention:minimum_days_must_be_positive")
    recovery=value.get("recovery",{}) if isinstance(value.get("recovery"),dict) else {}
    for field in ("rpo_seconds","rto_seconds"):
        if isinstance(recovery.get(field),int) and recovery[field]<=0: blockers.append("recovery:"+field+"_must_be_positive")
    owners=value.get("owners",{}) if isinstance(value.get("owners"),dict) else {}
    if owners.get("audit_custodian") not in UNSET and owners.get("audit_custodian")==owners.get("service_owner"):
        blockers.append("owners:audit_custodian_must_be_distinct_from_service_owner")
    if owners.get("security_reviewer") not in UNSET and owners.get("security_reviewer")==owners.get("service_owner"):
        blockers.append("owners:security_reviewer_must_be_distinct_from_service_owner")
    review=value.get("review",{}) if isinstance(value.get("review"),dict) else {}
    if isinstance(review.get("selected_at"),str) and review["selected_at"] not in UNSET: _time(review["selected_at"],"review:selected_at",blockers)
    if isinstance(recovery.get("last_drill_at"),str) and recovery["last_drill_at"] not in UNSET: _time(recovery["last_drill_at"],"recovery:last_drill_at",blockers)
    return _report(sorted(set(blockers)),value)
def _report(blockers,value=None):
    status=value.get("status") if isinstance(value,dict) else None
    return {"schema":"aetherstack.external-audit-provider-intake-preflight/1",
      "intake_id":value.get("intake_id") if isinstance(value,dict) else None,
      "intake_complete":not blockers,"blockers":blockers,
      "operator_review_claimed":status=="operator_reviewed",
      "provider_adapter_implemented":False,"provider_identity_independently_verified":False,
      "external_retention_verified":False,"audit_retention_gate_satisfied":False,
      "production_access_granted":False,"deployment_triggered":False}
def main():
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument("intake",type=Path); args=parser.parse_args()
    try: report=evaluate_intake(read_file(args.intake,MAX_BYTES))
    except Exception as exc: print(json.dumps({"intake_complete":False,"error":str(exc),"external_retention_verified":False,"production_access_granted":False},sort_keys=True)); return 2
    print(json.dumps(report,sort_keys=True)); return 0 if report["intake_complete"] else 3
if __name__=="__main__": raise SystemExit(main())
