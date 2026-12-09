#!/usr/bin/env python3
"""Recompute a Lab 09 estimate before exposing it for accountable review."""
from __future__ import annotations
import hashlib, json
from pathlib import Path
from jsonschema import Draft202012Validator
from scripts.decision_review_registry_checkpoint import read_file, MAX_BYTES, canonical_digest
from scripts.verify_lab09_calibration_estimate import verify_artifact
from services.common.strict_json import decode_unique_json

def create_packet(estimate_path: Path, input_path: Path, source_root: Path, *, reviewer_id: str, packet_id: str) -> dict:
    estimate_raw=read_file(estimate_path,MAX_BYTES); input_raw=read_file(input_path,MAX_BYTES)
    estimate=decode_unique_json(estimate_raw.decode()); bundle=decode_unique_json(input_raw.decode())
    verify_artifact(estimate,bundle,source_root)
    packet={"schema":"aetherstack.lab09-calibration-review-packet/1","packet_id":packet_id,
      "estimate_sha256":hashlib.sha256(estimate_raw).hexdigest(),"estimate_artifact_sha256":estimate["artifact_sha256"],
      "calibration_input_sha256":hashlib.sha256(input_raw).hexdigest(),
      "preregistration_sha256":bundle["preregistration_sha256"],
      "calibration_cohort_id":bundle["calibration_cohort_id"],"confirmatory_cohort_id":bundle["confirmatory_cohort_id"],
      "source_pins":estimate["source_pins"],"reviewer_id":reviewer_id,
      "review_scope":["estimate integrity","source pin consistency","calibration/confirmatory split declaration","rubric and cost attribution declarations"],
      "limitations":{"data_rights_verified":False,"reviewer_identity_authenticated":False,"split_custody_verified":False,
        "held_out_execution_authorized":False,"promotion_eligible":False,"production_access_granted":False}}
    packet["packet_sha256"]=canonical_digest(packet)
    return packet

def check_packet(packet_path:Path,estimate_path:Path,input_path:Path,source_root:Path)->dict:
    packet_raw=read_file(packet_path,MAX_BYTES); packet=decode_unique_json(packet_raw.decode())
    if not isinstance(packet,dict) or packet.get("schema")!="aetherstack.lab09-calibration-review-packet/1": raise ValueError("calibration_review_packet_schema_invalid")
    schema=decode_unique_json((Path(__file__).resolve().parents[1]/"vision/schemas/lab09-calibration-review-packet-v1.schema.json").read_text())
    Draft202012Validator.check_schema(schema); Draft202012Validator(schema).validate(packet)
    if canonical_digest({k:v for k,v in packet.items() if k!="packet_sha256"})!=packet.get("packet_sha256"): raise ValueError("calibration_review_packet_digest_mismatch")
    expected=create_packet(estimate_path,input_path,source_root,reviewer_id=packet["reviewer_id"],packet_id=packet["packet_id"])
    if expected!=packet: raise ValueError("calibration_review_packet_does_not_match_recomputed_sources")
    return {"ready_for_operator_review":True,"packet_id":packet["packet_id"],"packet_sha256":packet["packet_sha256"],
      "estimate_artifact_sha256":packet["estimate_artifact_sha256"],"calibration_input_sha256":packet["calibration_input_sha256"],
      "source_pins_rehashed":True,"production_access_granted":False,"promotion_eligible":False}
