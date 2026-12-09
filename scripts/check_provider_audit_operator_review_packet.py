#!/usr/bin/env python3
"""Verify digest-bound provider audit evidence before human review."""
from __future__ import annotations
import argparse, hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from jsonschema import Draft202012Validator, FormatChecker
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from services.common.strict_json import decode_unique_json
from services.common.private_files import hash_file_no_follow
from scripts.decision_review_registry_checkpoint import read_file, MAX_BYTES, MAX_KEY_BYTES, MAX_TRUST_BYTES
from scripts.check_external_audit_provider_intake import evaluate_intake
from scripts.check_external_audit_provider_adapter_acceptance import evaluate_acceptance
from services.audit_retention.provider_adapter import verify_provider_retention_receipt, MAX_OBSERVATION_AGE_SECONDS
from services.audit_retention.provider_adapter_checkpoint import MAX_EXPORT_BYTES, verify_provider_adapter_audit_export_bytes
from scripts.external_audit_retention import verify_retention_attestation

SCHEMA_PATH=ROOT/"vision/schemas/provider-audit-operator-review-packet-v1.schema.json"
UNSET={"", "UNSET", "UNSELECTED", "TBD"}

class _Blocker(Exception):
    pass

def _safe_reference(value:str)->str:
    path=PurePosixPath(value)
    if not value or not path.parts or path.is_absolute() or ".." in path.parts or "." in path.parts or "\\" in value:
        raise _Blocker("artifact_reference_unsafe")
    return value

def _read_artifact(root:Path,artifact:dict,name:str,limit:int)->tuple[Path,bytes,str]:
    try:
        relative=_safe_reference(artifact["reference"]); path=root.joinpath(*PurePosixPath(relative).parts)
        path.resolve(strict=True).relative_to(root)
        digest,_,raw=hash_file_no_follow(path,max_bytes=limit,collect_bytes=True)
        if digest!=artifact["sha256"]: raise _Blocker("artifact_digest_mismatch:"+name)
        if raw is None: raise _Blocker("artifact_missing_or_unreadable:"+name)
        return path,raw,digest
    except _Blocker: raise
    except Exception: raise _Blocker("artifact_missing_or_unreadable:"+name) from None

def _report(blockers:list[str],packet:dict|None=None,checks:dict|None=None)->dict:
    ready=not blockers
    return {"schema":"aetherstack.provider-audit-operator-review-preflight/1",
      "packet_id_claim":packet.get("packet_id") if isinstance(packet,dict) else None,
      "ready_for_operator_review":ready,"operator_review_completed":False,
      "review_status":"pending_operator_review","blockers":sorted(set(blockers)),
      "verified_checks":checks or {},"provider_receipt_signature_verified":bool((checks or {}).get("provider_receipt_signature_verified")),
      "custodian_attestation_valid":bool((checks or {}).get("custodian_attestation_valid")),
      "custodian_key_owner_independently_pinned":bool((checks or {}).get("custodian_key_owner_independently_pinned")),
      "provider_native_receipt_semantics_verified":False,"provider_transport_identity_verified":False,
      "provider_identity_independently_verified":False,"external_retention_independently_verified":False,
      "data_rights_verified":False,"audit_retention_gate_satisfied":False,
      "production_access_granted":False,"deployment_triggered":False}

def check_packet(packet_raw:bytes,evidence_root:Path,*,now:datetime|None=None)->dict:
    try: packet=decode_unique_json(packet_raw.decode("utf-8"))
    except Exception: return _report(["packet:strict_json_invalid"])
    if not isinstance(packet,dict): return _report(["packet:root_must_be_object"])
    schema=decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8")); Draft202012Validator.check_schema(schema)
    errors=list(Draft202012Validator(schema,format_checker=FormatChecker()).iter_errors(packet))
    if errors:
        blockers=[]
        for error in errors:
            pointer="/"+"/".join(str(part) for part in error.absolute_path)
            blockers.append("packet_schema:"+(pointer or "/")+":"+error.validator)
        return _report(blockers,packet)
    def walk(value,path=""):
        if isinstance(value,dict):
            for key,item in value.items(): walk(item,path+"/"+key)
        elif isinstance(value,str) and (value in UNSET or value=="0"*64): raise _Blocker("packet_contains_unset_fields")
    try:
        walk(packet)
        root=evidence_root.resolve(strict=True)
        if not root.is_dir(): raise _Blocker("evidence_root_not_directory")
        sizes={"audit_export":MAX_EXPORT_BYTES,"provider_receipt_evidence":MAX_BYTES,"provider_observation":MAX_BYTES,
          "provider_intake":MAX_BYTES,"adapter_acceptance":MAX_BYTES,"checkpoint":MAX_BYTES,"retention_attestation":MAX_BYTES,
          "checkpoint_public_key":MAX_KEY_BYTES,"provider_public_key":MAX_KEY_BYTES,"custodian_public_key":MAX_KEY_BYTES}
        for name in ("receipt","signature","signer_public_key","trust_manifest"):
            if name in packet["custodian_key_custody"]:
                sizes["custodian_key_custody."+name]=MAX_TRUST_BYTES if name=="trust_manifest" else MAX_KEY_BYTES if name=="signer_public_key" else MAX_BYTES
        artifacts={}
        for name,limit in sizes.items():
            if "." in name:
                parent,child=name.split(".",1); item=packet[parent][child]
            else: item=packet[name]
            artifacts[name]=_read_artifact(root,item,name,limit)

        intake_raw=artifacts["provider_intake"][1]
        acceptance_raw=artifacts["adapter_acceptance"][1]
        intake_report=evaluate_intake(intake_raw)
        if intake_report.get("intake_complete") is not True: raise _Blocker("provider_intake_incomplete")
        acceptance_report=evaluate_acceptance(acceptance_raw,intake_raw)
        if acceptance_report.get("acceptance_checklist_complete") is not True: raise _Blocker("adapter_acceptance_incomplete_or_unbound")
        intake=decode_unique_json(intake_raw.decode("utf-8")); acceptance=decode_unique_json(acceptance_raw.decode("utf-8"))
        if acceptance.get("provider_id")!=intake.get("provider",{}).get("provider_id"): raise _Blocker("provider_id_mismatch")
        roles=packet["review_assignments"]; owners=intake.get("owners",{})
        role_map={"decision_owner":"service_owner","security_reviewer":"security_reviewer",
          "identity_reviewer":"identity_owner","audit_custodian":"audit_custodian"}
        if any(roles.get(role)!=owners.get(owner) for role,owner in role_map.items()): raise _Blocker("review_assignment_does_not_match_intake")
        if len(set(roles.values()))!=len(roles): raise _Blocker("review_roles_must_be_distinct")

        checkpoint_key_path=artifacts["checkpoint_public_key"][0]
        checkpoint_pin=artifacts["checkpoint_public_key"][2]
        export_raw=artifacts["audit_export"][1]
        exported=verify_provider_adapter_audit_export_bytes(export_raw,checkpoint_key_path,checkpoint_pin)
        checkpoint_raw=artifacts["checkpoint"][1]
        if checkpoint_raw!=exported["checkpoint_artifact_bytes"]: raise _Blocker("checkpoint_does_not_match_signed_export")

        provider_key_path=artifacts["provider_public_key"][0]
        provider_pin=artifacts["provider_public_key"][2]
        if provider_pin!=intake.get("receipt_contract",{}).get("signer_key_sha256"):
            raise _Blocker("provider_key_bytes_do_not_match_reviewed_intake_pin")
        observation_raw=artifacts["provider_observation"][1]
        observation,provider_key_id=verify_provider_retention_receipt(observation_raw,provider_key_path,provider_pin)
        receipt_evidence_raw=artifacts["provider_receipt_evidence"][1]
        expected={"provider_id":intake["provider"]["provider_id"],
          "external_receipt_id":intake["retention"]["external_receipt_id"],
          "object_identity":intake["retrieval"]["object_identity_reference"],
          "checkpoint_sha256":exported["checkpoint_sha256"],
          "stored_artifact_sha256":hashlib.sha256(export_raw).hexdigest()}
        if any(observation.get(field)!=value for field,value in expected.items()): raise _Blocker("provider_observation_source_binding_mismatch")
        current=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
        observed=datetime.fromisoformat(observation["observed_at"].replace("Z","+00:00"))
        until=datetime.fromisoformat(observation["retention_until"].replace("Z","+00:00"))
        if observed.utcoffset() is None or until.utcoffset() is None or observed>current or (current-observed).total_seconds()>MAX_OBSERVATION_AGE_SECONDS:
            raise _Blocker("provider_observation_stale_or_future")
        minimum=intake["retention"]["minimum_days"]
        if (until<=current or (until-current).total_seconds()<minimum*86400): raise _Blocker("provider_observation_retention_window_insufficient")

        custody=packet["custodian_key_custody"]
        manifest_pin=artifacts["custodian_key_custody.trust_manifest"][2]
        if custody["trust_manifest_sha256"]!=manifest_pin: raise _Blocker("custody_manifest_pin_mismatch")
        attestor_path=artifacts["custodian_public_key"][0]; attestor_pin=artifacts["custodian_public_key"][2]
        retention_path=artifacts["retention_attestation"][0]
        retention=decode_unique_json(artifacts["retention_attestation"][1].decode("utf-8"))
        if retention.get("custodian_id")!=roles["audit_custodian"]: raise _Blocker("attestation_custodian_does_not_match_review_assignment")
        custody_report=verify_retention_attestation(retention_path,artifacts["checkpoint"][0],artifacts["audit_export"][0],
          artifacts["provider_receipt_evidence"][0],artifacts["provider_observation"][0],checkpoint_key_path,checkpoint_pin,
          provider_key_path,provider_pin,attestor_path,attestor_pin,
          custody_receipt_path=artifacts["custodian_key_custody.receipt"][0],
          custody_signature_path=artifacts["custodian_key_custody.signature"][0],
          custody_signer_public_key_path=artifacts["custodian_key_custody.signer_public_key"][0],
          custody_trust_manifest_path=artifacts["custodian_key_custody.trust_manifest"][0],
          custody_trust_manifest_sha256=manifest_pin,now=current)
        if custody_report.get("valid_retention_attestation") is not True: raise _Blocker("custodian_retention_attestation_invalid")
        if custody_report.get("custodian_key_owner_independently_pinned") is not True: raise _Blocker("custodian_key_owner_not_independently_pinned")
        if custody_report.get("retention_window_current") is not True: raise _Blocker("provider_retention_claim_expired")
        checks={"intake_complete":True,"adapter_acceptance_bound":True,"checkpoint_signature_and_prefix_valid":True,
          "provider_receipt_signature_verified":True,"custodian_attestation_valid":True,
          "custodian_key_owner_independently_pinned":True,"retention_window_current":True,
          "artifact_digests_matched":True,"review_roles_mapped":True}
        return _report([],packet,checks)
    except _Blocker as exc:
        return _report([str(exc)],packet)
    except Exception:
        return _report(["evidence_cryptographic_or_schema_verification_failed"],packet)

def main()->int:
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument("packet",type=Path); parser.add_argument("--evidence-root",required=True,type=Path); args=parser.parse_args()
    try: report=check_packet(read_file(args.packet,MAX_BYTES),args.evidence_root)
    except Exception: report=_report(["packet_or_evidence_root_unreadable"])
    print(json.dumps(report,sort_keys=True)); return 0 if report["ready_for_operator_review"] else 3
if __name__=="__main__": raise SystemExit(main())
