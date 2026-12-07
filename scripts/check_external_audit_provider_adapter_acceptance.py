#!/usr/bin/env python3
"""Check provider-adapter review evidence shape without authorizing provider use."""
from __future__ import annotations
import argparse, hashlib, json, re, sys
from pathlib import Path
from urllib.parse import urlsplit
from jsonschema import Draft202012Validator, FormatChecker
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_registry_checkpoint import read_file, MAX_BYTES
from services.common.strict_json import decode_unique_json

SCHEMA_PATH=ROOT/"vision/schemas/external-audit-provider-adapter-acceptance-v1.schema.json"
TEMPLATE_PATH=ROOT/"vision/templates/external-audit-provider-adapter-acceptance-v1.json"
UNSET={"", "UNSET", "UNSELECTED", "TBD"}
SHA256=re.compile(r"^[0-9a-f]{64}$")

def _unset(value,path=""):
    found=[]
    if isinstance(value,dict):
        for key,item in value.items(): found.extend(_unset(item,path+"/"+key))
    elif isinstance(value,list):
        for index,item in enumerate(value): found.extend(_unset(item,path+"/"+str(index)))
    elif isinstance(value,str) and (value in UNSET or (path.endswith("documentation_sha256") and value=="0"*64)):
        found.append(path+":unset")
    return found

def evaluate_acceptance(raw:bytes,intake_raw:bytes|None=None)->dict:
    blockers=[]
    try: value=decode_unique_json(raw.decode("utf-8"))
    except Exception: return _report(["checklist:strict_json_invalid"])
    if not isinstance(value,dict): return _report(["checklist:root_must_be_object"])
    schema=decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8")); Draft202012Validator.check_schema(schema)
    for error in Draft202012Validator(schema,format_checker=FormatChecker()).iter_errors(value):
        pointer="/"+"/".join(str(part) for part in error.absolute_path)
        blockers.append("schema:"+(pointer or "/")+":"+error.validator)
    blockers.extend(_unset(value))
    if intake_raw is None:
        blockers.append("intake:reviewed_provider_intake_file_required")
    else:
        from scripts.check_external_audit_provider_intake import evaluate_intake
        intake_report=evaluate_intake(intake_raw)
        if not intake_report["intake_complete"]: blockers.append("intake:provider_intake_preflight_incomplete")
        if isinstance(value.get("intake_sha256"),str) and hashlib.sha256(intake_raw).hexdigest()!=value["intake_sha256"]:
            blockers.append("intake:provider_intake_digest_mismatch")
        try: intake_value=decode_unique_json(intake_raw.decode("utf-8"))
        except Exception: intake_value={}
        if isinstance(intake_value,dict) and value.get("provider_id")!=intake_value.get("provider",{}).get("provider_id"):
            blockers.append("intake:provider_id_mismatch")
        if isinstance(intake_value,dict):
            checklist_owners=value.get("owners",{}) if isinstance(value.get("owners"),dict) else {}
            intake_owners=intake_value.get("owners",{}) if isinstance(intake_value.get("owners"),dict) else {}
            owner_map={"service_owner":"service_owner","security_reviewer":"security_reviewer",
              "identity_reviewer":"identity_owner","audit_custodian":"audit_custodian"}
            if any(checklist_owners.get(k)!=intake_owners.get(v) for k,v in owner_map.items()):
                blockers.append("intake:review_owner_mapping_mismatch")
    if value.get("status")!="operator_reviewed": blockers.append("review:operator_review_required")
    api=value.get("api_contract",{}) if isinstance(value.get("api_contract"),dict) else {}
    documentation=api.get("documentation_url")
    if isinstance(documentation,str) and documentation not in UNSET:
        try:
            parsed=urlsplit(documentation)
            if parsed.scheme!="https" or not parsed.hostname or parsed.username is not None or parsed.password is not None or parsed.query or parsed.fragment:
                blockers.append("api_contract:documentation_url_must_be_https_without_credentials_query_or_fragment")
            elif parsed.hostname.endswith(".example"):
                blockers.append("api_contract:placeholder_documentation_url")
            _=parsed.port
        except ValueError: blockers.append("api_contract:documentation_url_invalid")
    if isinstance(api.get("documentation_sha256"),str) and not SHA256.fullmatch(api["documentation_sha256"]):
        blockers.append("api_contract:documentation_digest_invalid")
    transport=value.get("transport",{}) if isinstance(value.get("transport"),dict) else {}
    if transport.get("certificate_validation") is not True: blockers.append("transport:certificate_validation_required")
    receipt=value.get("receipt_validation",{}) if isinstance(value.get("receipt_validation"),dict) else {}
    if receipt.get("native_signature_verified") is not True: blockers.append("receipt_validation:native_signature_verification_required")
    owners=value.get("owners",{}) if isinstance(value.get("owners"),dict) else {}
    present=[owners.get(k) for k in ("service_owner","security_reviewer","identity_reviewer","audit_custodian")]
    known=[x for x in present if x not in UNSET]
    if len(known)!=len(set(known)): blockers.append("owners:service_security_identity_and_audit_roles_must_be_distinct")
    return _report(sorted(set(blockers)),value)

def _report(blockers,value=None):
    return {"schema":"aetherstack.external-audit-provider-adapter-acceptance-preflight/1",
      "provider_id_claim":value.get("provider_id") if isinstance(value,dict) else None,
      "acceptance_checklist_complete":not blockers,"blockers":blockers,
      "operator_review_claimed":isinstance(value,dict) and value.get("status")=="operator_reviewed",
      "provider_adapter_implemented":False,"provider_native_identity_verified":False,
      "external_retention_verified":False,"audit_retention_gate_satisfied":False,
      "production_access_granted":False,"deployment_triggered":False}

def main():
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument("checklist",type=Path); parser.add_argument("--intake",required=True,type=Path); args=parser.parse_args()
    try: report=evaluate_acceptance(read_file(args.checklist,MAX_BYTES),read_file(args.intake,MAX_BYTES))
    except Exception as exc:
        print(json.dumps({"acceptance_checklist_complete":False,"error":str(exc),"production_access_granted":False},sort_keys=True)); return 2
    print(json.dumps(report,sort_keys=True)); return 0 if report["acceptance_checklist_complete"] else 3
if __name__=="__main__": raise SystemExit(main())
