#!/usr/bin/env python3
"""Reconcile indexed signed lifecycle acknowledgements against the latest snapshot."""
from __future__ import annotations
import argparse, hashlib, json, sys
from pathlib import Path
from jsonschema import Draft202012Validator
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_approval_registry import validate_registry, MAX_REGISTRY_BYTES
from scripts.decision_review_registry_checkpoint import read_file
from scripts.signer_rotation_lifecycle_artifact import verify_snapshot
from scripts.verify_external_governance_receipt import verify_receipt
from services.common.strict_json import decode_unique_json

SCHEMA=ROOT/"vision/schemas/signer-rotation-acknowledgement-reconciliation-v1.schema.json"
EVENT="signer_rotation_review_acknowledgement_imported"

def reconcile(latest_snapshot:Path,index_path:Path,acknowledgements=())->dict:
    snapshot=verify_snapshot(latest_snapshot)
    index_raw=read_file(index_path,MAX_REGISTRY_BYTES)
    records=validate_registry(index_raw)
    indexed=[record for record in records if record.get("event")==EVENT and record.get("receipt_type")=="signer_rotation_review_acknowledgement"]
    by_receipt={}
    prior_receipt=None
    for expected_sequence,record in enumerate(indexed,1):
        receipt_hash=record.get("receipt_sha256")
        if not isinstance(receipt_hash,str) or receipt_hash in by_receipt:
            raise ValueError("indexed_acknowledgement_digest_missing_or_duplicate")
        subject=record.get("subject",{})
        review_sequence=subject.get("review_sequence")
        if review_sequence is None and expected_sequence>1 and any(
                prior_record.get("subject",{}).get("review_sequence") is not None for prior_record in indexed[:expected_sequence-1]):
            raise ValueError("indexed_legacy_acknowledgement_after_sequenced_head")
        if review_sequence is not None:
            if review_sequence!=expected_sequence or subject.get("supersedes_receipt_sha256")!=prior_receipt:
                raise ValueError("indexed_acknowledgement_supersession_chain_invalid")
        prior_receipt=receipt_hash
        by_receipt[receipt_hash]=record
    verified={}
    for args in acknowledgements:
        receipt_path,signature_path,public_key_path,trust_path,pin,source_snapshot=args
        report=verify_receipt(receipt_path,signature_path,public_key_path,trust_path,pin,lifecycle_snapshot_path=source_snapshot)
        if report.get("receipt_type")!="signer_rotation_review_acknowledgement" or report.get("review_acknowledgement_authenticated") is not True:
            raise ValueError("ack_input_is_not_an_authenticated_lifecycle_review_acknowledgement")
        receipt_hash=report["receipt_sha256"]
        record=by_receipt.get(receipt_hash)
        if record is None: raise ValueError("verified_acknowledgement_not_present_in_governance_index")
        subject=record.get("subject",{})
        if (record.get("receipt_id")!=report["receipt_id"] or record.get("trust_manifest_sha256")!=report["trust_manifest_sha256"]
                or subject.get("snapshot_sha256")!=report["snapshot_sha256"]
                or subject.get("previous_snapshot_sha256")!=report["previous_snapshot_sha256"]
                or subject.get("approver_id")!=report["approver_id"] or subject.get("disposition")!=report["disposition"]
                or subject.get("decision", "accept")!=report.get("decision", "accept")
                or subject.get("review_sequence")!=report.get("review_sequence")
                or subject.get("supersedes_receipt_sha256")!=report.get("supersedes_receipt_sha256")
                or subject.get("expires_at")!=report.get("expires_at")
                or subject.get("acknowledgement_current", True)!=report.get("acknowledgement_current", True)
                or subject.get("policy_activated") is not False):
            raise ValueError("indexed_acknowledgement_does_not_match_verified_receipt")
        if receipt_hash in verified: raise ValueError("duplicate_acknowledgement_proof_supplied")
        verified[receipt_hash]={"sequence":record["sequence"],"receipt_id":report["receipt_id"],"receipt_sha256":receipt_hash,
            "snapshot_sha256":report["snapshot_sha256"],"approver_id":report["approver_id"],
            "disposition":report["disposition"],"decision":report.get("decision","accept"),
            "expires_at":report.get("expires_at"),"acknowledgement_current":report.get("acknowledgement_current",True),
            "review_sequence":report.get("review_sequence"),
            "trust_manifest_sha256":report["trust_manifest_sha256"]}
    stale=[]; unverified=[]
    for record in indexed:
        receipt_hash=record["receipt_sha256"]; item=verified.get(receipt_hash)
        if item is None:
            subject=record.get("subject",{})
            snapshot_sha=subject.get("snapshot_sha256")
            if not isinstance(snapshot_sha,str) or len(snapshot_sha)!=64: raise ValueError("indexed_acknowledgement_snapshot_digest_invalid")
            unverified.append({"sequence":record["sequence"],"receipt_sha256":receipt_hash,"snapshot_sha256":snapshot_sha})
        elif item["snapshot_sha256"]!=snapshot["snapshot_sha256"]: stale.append(item)
    latest_record=indexed[-1] if indexed else None
    latest=verified.get(latest_record.get("receipt_sha256")) if latest_record else None
    if latest is None: review_status="latest_proof_unavailable" if latest_record else "not_reviewed"
    elif latest["snapshot_sha256"]!=snapshot["snapshot_sha256"]: review_status="stale_snapshot"
    elif latest["decision"]=="revoke": review_status="revoked"
    elif not latest["acknowledgement_current"]: review_status="expired"
    else: review_status="accepted_current"
    report={"schema":"aetherstack.signer-rotation-acknowledgement-reconciliation/1",
        "latest_snapshot_sha256":snapshot["snapshot_sha256"],"governance_index_sha256":hashlib.sha256(index_raw).hexdigest(),
        "indexed_acknowledgement_count":len(indexed),"current_snapshot_acknowledged":review_status=="accepted_current",
        "current_acknowledgement_status":review_status,
        "current_acknowledgement":latest,"stale_acknowledgements":stale,
        "unverified_indexed_acknowledgements":unverified,"all_indexed_acknowledgements_verified":not unverified,
        "policy_activation_observed":False,"production_access_granted":False,"authorization_changed":False}
    schema=decode_unique_json(SCHEMA.read_text(encoding="utf-8")); Draft202012Validator.check_schema(schema); Draft202012Validator(schema).validate(report)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("latest_snapshot",type=Path); p.add_argument("governance_index",type=Path)
    p.add_argument("--acknowledgement",action="append",nargs=6,default=[],metavar=("RECEIPT","SIGNATURE","PUBLIC_KEY","TRUST_MANIFEST","TRUST_PIN","BOUND_SNAPSHOT"))
    a=p.parse_args()
    try:
        proofs=[(Path(receipt),Path(signature),Path(public),Path(trust),pin,Path(snapshot)) for receipt,signature,public,trust,pin,snapshot in a.acknowledgement]
        report=reconcile(a.latest_snapshot,a.governance_index,proofs)
    except Exception as exc: print(json.dumps({"valid_report":False,"error":str(exc),"production_access_granted":False},sort_keys=True)); return 2
    print(json.dumps(report,sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
