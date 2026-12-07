#!/usr/bin/env python3
"""Create an immutable, non-operative Lab 09 configuration proposal."""
from __future__ import annotations
import argparse, hashlib, json, sys
from pathlib import Path
from jsonschema import Draft202012Validator
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from app.backend.lab09_baseline import canonical_lab09_scenario_configuration
from scripts.decision_review_registry_checkpoint import read_file, canonical_digest, MAX_BYTES
from scripts.calibrate_lab09_scenario import _read_pinned
from scripts.lab09_calibration_review import verify_attestation
from scripts.verify_lab09_calibration_estimate import verify_artifact
from services.common.strict_json import decode_unique_json

SCHEMA=ROOT/"vision/schemas/lab09-calibration-configuration-proposal-v1.schema.json"

def create_proposal(estimate_path:Path,input_path:Path,source_root:Path,receipt_path:Path,signature_path:Path,
    reviewer_public_key_path:Path,trust_manifest_path:Path,trust_manifest_sha256:str,packet_path:Path,*,proposal_id:str)->dict:
    estimate_raw=read_file(estimate_path,MAX_BYTES); input_raw=read_file(input_path,MAX_BYTES)
    bundle=decode_unique_json(input_raw.decode()); estimate=decode_unique_json(estimate_raw.decode())
    verify_artifact(estimate,bundle,source_root)
    review=verify_attestation(receipt_path,signature_path,reviewer_public_key_path,trust_manifest_path,trust_manifest_sha256,
        packet_path,estimate_path,input_path,source_root)
    if review.get("calibration_estimate_accepted") is not True or review.get("disposition")!="accepted":
        raise ValueError("calibration_estimate_requires_verified_accepted_review")
    prereg_raw = _read_pinned(source_root.resolve(),bundle["preregistration"]["source_reference"],bundle["preregistration"]["source_sha256"])
    prereg=decode_unique_json(prereg_raw.decode())
    if hashlib.sha256(prereg_raw).hexdigest()!=bundle["preregistration_sha256"]:
        raise ValueError("proposal_preregistration_pin_mismatch")
    base=prereg.get("lab09_scenario_configuration")
    candidate=dict(base) if isinstance(base,dict) else {}
    mapping={"large_model_single_sample_success_pct":"large_model_single_sample_success_pct",
      "compact_model_single_sample_success_pct":"compact_model_single_sample_success_pct",
      "compact_attempt_cost_ratio":"compact_attempt_cost_ratio"}
    uncertainty={}
    for output_field,estimate_field in mapping.items():
        row=estimate["estimates"][estimate_field]
        candidate[output_field]=row["estimate"]
        uncertainty[output_field]={"estimate":row["estimate"],"unit":row["unit"],"block_bootstrap_95":row["block_bootstrap_95"]}
    normalized=decode_unique_json(canonical_lab09_scenario_configuration(candidate))
    config_sha=hashlib.sha256(canonical_lab09_scenario_configuration(normalized).encode()).hexdigest()
    proposal={"schema":"aetherstack.lab09-calibration-configuration-proposal/1","proposal_id":proposal_id,
      "base_preregistration_sha256":bundle["preregistration_sha256"],
      "base_configuration":base,"base_configuration_sha256":hashlib.sha256(canonical_lab09_scenario_configuration(base).encode()).hexdigest(),
      "proposed_configuration":normalized,"proposed_configuration_sha256":config_sha,
      "calibration_estimate_sha256":hashlib.sha256(estimate_raw).hexdigest(),"calibration_estimate_artifact_sha256":estimate["artifact_sha256"],
      "calibration_input_sha256":hashlib.sha256(input_raw).hexdigest(),"accepted_review_receipt_sha256":review["receipt_sha256"],
      "review_packet_sha256":review["packet_sha256"],"calibration_cohort_id":estimate["calibration_cohort_id"],
      "confirmatory_cohort_id":estimate["confirmatory_cohort_id"],"uncertainty":uncertainty,
      "source_pins":estimate["source_pins"],"independent_block_count":estimate["independent_block_count"],
      "task_count":estimate["task_count"],"cost_evidence_classes":estimate["cost_evidence_classes"],
      "operator_status":"pending_explicit_operator_acceptance",
      "limitations":{"source_rights_verified":False,"operator_identity_verified":False,"split_custody_verified":False,
        "held_out_execution_authorized":False,"may_affect_recommendation":False,"production_access_granted":False}}
    proposal["proposal_sha256"]=canonical_digest(proposal)
    schema=decode_unique_json(SCHEMA.read_text()); Draft202012Validator.check_schema(schema); Draft202012Validator(schema).validate(proposal)
    return proposal

def verify_proposal(proposal:object)->dict:
    schema=decode_unique_json(SCHEMA.read_text()); Draft202012Validator(schema).validate(proposal)
    if canonical_digest({k:v for k,v in proposal.items() if k!="proposal_sha256"})!=proposal["proposal_sha256"]:
        raise ValueError("configuration_proposal_digest_mismatch")
    if hashlib.sha256(canonical_lab09_scenario_configuration(proposal["proposed_configuration"]).encode()).hexdigest()!=proposal["proposed_configuration_sha256"]:
        raise ValueError("configuration_proposal_value_digest_mismatch")
    if hashlib.sha256(canonical_lab09_scenario_configuration(proposal["base_configuration"]).encode()).hexdigest()!=proposal["base_configuration_sha256"]:
        raise ValueError("configuration_proposal_base_digest_mismatch")
    return {"valid":True,"proposal_sha256":proposal["proposal_sha256"],"may_affect_recommendation":False,
      "operator_status":proposal["operator_status"],"production_access_granted":False}

def main()->int:
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest="command",required=True)
    c=sub.add_parser("create")
    for name in ("estimate","input","receipt","signature","reviewer-public-key","trust-manifest","packet"):
        c.add_argument("--"+name,required=True,type=Path)
    c.add_argument("--source-root",required=True,type=Path); c.add_argument("--trust-manifest-sha256",required=True); c.add_argument("--proposal-id",required=True); c.add_argument("--output",required=True,type=Path)
    v=sub.add_parser("verify"); v.add_argument("proposal",type=Path)
    a=p.parse_args()
    try:
      if a.command=="create":
        value=create_proposal(a.estimate,a.input,a.source_root,a.receipt,a.signature,a.reviewer_public_key,a.trust_manifest,a.trust_manifest_sha256,a.packet,proposal_id=a.proposal_id)
        from scripts.safe_artifact import atomic_create_artifact
        atomic_create_artifact(a.output,(json.dumps(value,sort_keys=True,indent=2)+"\n").encode(),mode=0o600)
        result={"created":True,"proposal_sha256":value["proposal_sha256"],"operator_status":value["operator_status"],"may_affect_recommendation":False}
      else:
        raw=read_file(a.proposal,MAX_BYTES); result=verify_proposal(decode_unique_json(raw.decode()))
      print(json.dumps(result,sort_keys=True)); return 0
    except Exception as exc:
      print(json.dumps({"valid":False,"error":str(exc),"may_affect_recommendation":False,"production_access_granted":False},sort_keys=True)); return 2
if __name__=="__main__": raise SystemExit(main())
