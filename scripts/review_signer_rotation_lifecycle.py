#!/usr/bin/env python3
"""Review signer lifecycle across pinned manifests and authenticated key claims."""
from __future__ import annotations
import argparse, hashlib, json, sys
from datetime import datetime, timezone
from pathlib import Path
from jsonschema import Draft202012Validator
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.review_trust_manifest_lineage import review_lineage
from scripts.review_trial_readiness_trust_transition import _load
from scripts.publish_trial_readiness_trust_manifest import _timestamp
from scripts.verify_external_governance_receipt import verify_receipt
from scripts.signer_rotation_lifecycle_artifact import create_snapshot
from scripts.safe_artifact import atomic_create_artifact
from scripts.preflight_trial_inputs import verify_trial_input_manifest
from scripts.decision_review_registry_checkpoint import read_file, MAX_BYTES
from services.common.strict_json import decode_unique_json
from services.common.private_files import hash_file_no_follow


def _verify_executor_rotation_trial(manifest_path, source_root, generations):
    preflight = verify_trial_input_manifest(manifest_path=Path(manifest_path), source_root=Path(source_root))
    if preflight.get("executor_key_rotation_status") != "verified":
        raise ValueError("executor_rotation_trial_approval_not_verified")
    manifest_raw = hash_file_no_follow(Path(manifest_path), max_bytes=MAX_BYTES, collect_bytes=True)[2]
    manifest = decode_unique_json(manifest_raw.decode("utf-8"))
    artifacts = {item["role"]: item for item in manifest["artifacts"]}
    approval_item = artifacts.get("executor_key_rotation_approval")
    if approval_item is None:
        raise ValueError("executor_rotation_approval_missing_from_trial_manifest")
    source_root = Path(source_root).resolve(strict=True)
    approval_path = source_root.joinpath(*Path(approval_item["reference"]).parts)
    approval_raw = hash_file_no_follow(approval_path, max_bytes=MAX_BYTES, collect_bytes=True)[2]
    if approval_raw is None:
        raise ValueError("executor_rotation_approval_unreadable")
    if hashlib.sha256(approval_raw).hexdigest() != approval_item["sha256"]:
        raise ValueError("executor_rotation_approval_source_pin_mismatch")
    approval = decode_unique_json(approval_raw.decode("utf-8"))
    trust_digest = approval["trust_manifest_sha256"]
    matching = [index for index, (_, pin) in enumerate(generations) if pin == trust_digest]
    if len(matching) != 1:
        raise ValueError("executor_rotation_trust_policy_not_in_reviewed_generations")
    policy_path = Path(generations[matching[0]][0])
    policy, observed_policy_digest = _load(policy_path)
    if observed_policy_digest != trust_digest:
        raise ValueError("executor_rotation_reviewed_policy_changed")
    old_id = approval["previous_key"]["key_id"]
    successor_id = approval["successor_key"]["key_id"]
    policy_keys = {item["key_id"]: item for item in policy["keys"]}
    old_entry = policy_keys.get(old_id)
    if old_entry is None:
        raise ValueError("executor_rotation_previous_key_missing_from_reviewed_policy")
    if approval["old_key_disposition"] == "revoked" and old_entry.get("revoked") is not True:
        raise ValueError("executor_rotation_previous_key_not_revoked_in_reviewed_policy")
    if approval["old_key_disposition"] == "overlap_approved" and old_entry.get("revoked") is True:
        raise ValueError("executor_rotation_overlap_conflicts_with_revoked_policy_key")
    return {
        "rotation_id": approval["rotation_id"],
        "trial_input_manifest_sha256": hashlib.sha256(manifest_raw).hexdigest(),
        "approval_sha256": hashlib.sha256(approval_raw).hexdigest(),
        "trust_manifest_sha256": trust_digest,
        "trust_generation_index": matching[0],
        "previous_key_id": old_id,
        "previous_key_pem_sha256": approval["previous_key"]["public_key_pem_sha256"],
        "successor_key_id": successor_id,
        "successor_key_pem_sha256": approval["successor_key"]["public_key_pem_sha256"],
        "effective_at": approval["effective_at"],
        "old_key_disposition": approval["old_key_disposition"],
        "approval_signature_verified": True,
        "old_key_policy_state_verified": True,
        "production_access_granted": False,
        "authorization_changed": False,
    }


def _validate_executor_rotation_chain(reports):
    ordered = sorted(reports, key=lambda item: _timestamp(item["effective_at"], "executor_rotation_effective_at"))
    seen_ids = set()
    seen_successors = set()
    for index, item in enumerate(ordered):
        if item["rotation_id"] in seen_ids or item["successor_key_id"] in seen_successors:
            raise ValueError("executor_rotation_chain_duplicate_or_fork")
        seen_ids.add(item["rotation_id"])
        seen_successors.add(item["successor_key_id"])
        if index and ordered[index - 1]["successor_key_id"] != item["previous_key_id"]:
            raise ValueError("executor_rotation_chain_predecessor_mismatch")
    if len({item["previous_key_id"] for item in ordered}) != len(ordered):
        raise ValueError("executor_rotation_chain_fork")
    return ordered


def lifecycle_report(generations, custody_reports=(), drill_reports=(), *, executor_rotation_reports=(), now=None):
    if len(generations)<2: raise ValueError("at_least_two_manifest_generations_required")
    now=now or datetime.now(timezone.utc)
    lineage=review_lineage(generations)
    manifests=[]
    for path,pin in generations:
        manifest,digest=_load(path)
        if digest!=pin: raise ValueError("manifest_changed_during_lifecycle_review")
        manifests.append(manifest)
    custody_by_key={}; drills_by_key={}
    for receipt in custody_reports:
        if receipt.get("valid_receipt") is not True or receipt.get("receipt_type")!="operator_key_custody_attestation":
            raise ValueError("lifecycle_custody_input_must_be_verified_receipt")
        custody_by_key.setdefault(receipt["key_id"],[]).append(receipt)
    for receipt in drill_reports:
        if receipt.get("valid_receipt") is not True or receipt.get("receipt_type")!="recovery_recipient_restore_drill":
            raise ValueError("lifecycle_restore_input_must_be_verified_receipt")
        drills_by_key.setdefault(receipt["recipient_key_id"],[]).append(receipt)
    rotations = _validate_executor_rotation_chain(executor_rotation_reports)
    all_ids=set(custody_by_key)|set(drills_by_key)
    for manifest in manifests:
        all_ids.update(item["key_id"] for item in manifest["keys"])
    rows=[]
    for key_id in sorted(all_ids):
        history=[]; rotation_history=[]; owner="unknown"; algorithm="unknown"; latest_item=None
        for index,manifest in enumerate(manifests):
            entries={item["key_id"]:item for item in manifest["keys"]}; item=entries.get(key_id)
            if item is None:
                history.append("removed"); rotation_history.append("removed"); continue
            latest_item=item
            owner=item["owner"]
            issued=_timestamp(item["valid_from"],"lifecycle_key_valid_from")
            expires=_timestamp(item["valid_until"],"lifecycle_key_valid_until")
            policy_expires=_timestamp(manifest["expires_at"],"lifecycle_manifest_expires_at")
            if item["revoked"]: status="revoked"
            elif now<issued: status="not_yet_valid"
            elif now>=expires: status="expired"
            elif now>=policy_expires: status="policy_expired"
            else: status="active"
            history.append(status)
            if status=="active":
                rotation_history.append("current" if index==0 or history[-2]=="active" else "successor")
            else:
                rotation_history.append(status)
        custodies=custody_by_key.get(key_id,[]); drills=drills_by_key.get(key_id,[])
        if custodies: algorithm=custodies[-1]["key_algorithm"]; owner=custodies[-1]["key_owner_id"]
        elif latest_item is not None: algorithm="Ed25519"
        if latest_item is None:
            state="external_recovery_recipient" if drills else "removed"
        else:
            state=rotation_history[-1]
        rows.append({"key_id":key_id,"owner":owner,"algorithm":algorithm,"generation_states":history,
                     "generation_rotation_states":rotation_history,
                     "rotation_state":state,"custody_attestation_authenticated":bool(custodies),
                     "custody_receipt_ids":[item["receipt_id"] for item in custodies],
                     "recovery_covered":bool(drills),"restore_drill_receipt_ids":[item["receipt_id"] for item in drills]})
    report={"schema":"aetherstack.signer-rotation-lifecycle-review/1",
            "generations":[{"manifest_id":item["manifest_id"],"sha256":pin,"expires_at":item["expires_at"]}
                           for item,(_,pin) in zip(manifests,generations)],
            "keys":rows,"lineage_findings":lineage["lineage_findings"],
            "executor_key_rotation_approvals":rotations,
            "all_generation_pin_provenance_authenticated":False,"rotation_approval_authenticated":False,
            "policy_activation_observed":False,"production_key_custody_ready":False,
            "production_access_granted":False,"authorization_changed":False}
    schema=decode_unique_json((ROOT/"vision/schemas/signer-rotation-lifecycle-review-v1.schema.json").read_text())
    Draft202012Validator(schema).validate(report)
    return report


def _groups(values, expected):
    if any(len(group)!=expected for group in values): raise ValueError("lifecycle_receipt_group_has_wrong_argument_count")
    return values

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--generation",action="append",nargs=2,metavar=("MANIFEST","SHA256"),required=True)
    p.add_argument("--custody-attestation",action="append",nargs=6,metavar=("RECEIPT","SIGNATURE","SIGNER_PUB","POLICY","POLICY_SHA256","SUBJECT_PUB"),default=[])
    p.add_argument("--restore-drill",action="append",nargs=6,metavar=("RECEIPT","SIGNATURE","SIGNER_PUB","POLICY","POLICY_SHA256","ENCRYPTED_PACKAGE"),default=[])
    p.add_argument("--executor-rotation-trial",action="append",nargs=2,metavar=("TRIAL_INPUT_MANIFEST","SOURCE_ROOT"),default=[],
                   help="verify and link a dual-control executor-key rotation to this lifecycle review")
    p.add_argument("--output",type=Path,help="publish a new immutable mode-0600 lifecycle snapshot")
    p.add_argument("--previous-review",type=Path,help="compare with a prior verified lifecycle snapshot")
    a=p.parse_args()
    try:
        if a.previous_review is not None and a.output is None:
            raise ValueError("previous_review_requires_output_snapshot")
        custody=[]; drills=[]
        for receipt,sig,pub,policy,pin,subject in _groups(a.custody_attestation,6):
            custody.append(verify_receipt(Path(receipt),Path(sig),Path(pub),Path(policy),pin,subject_public_key_path=Path(subject)))
        for receipt,sig,pub,policy,pin,package in _groups(a.restore_drill,6):
            drills.append(verify_receipt(Path(receipt),Path(sig),Path(pub),Path(policy),pin,encrypted_package_path=Path(package)))
        generations=[(Path(path),pin) for path,pin in a.generation]
        executor_rotations=[_verify_executor_rotation_trial(manifest,root,generations)
                            for manifest,root in a.executor_rotation_trial]
        report=lifecycle_report(generations,custody,drills,executor_rotation_reports=executor_rotations)
        if a.output is not None:
            snapshot=create_snapshot(report,a.previous_review)
            atomic_create_artifact(a.output,(json.dumps(snapshot,sort_keys=True,indent=2,ensure_ascii=False)+"\n").encode(),mode=0o600)
            print(json.dumps({"created":True,"snapshot_sha256":snapshot["snapshot_sha256"],
                              "previous_snapshot_sha256":snapshot["previous_snapshot_sha256"],
                              "comparison":snapshot["comparison"],"production_key_custody_ready":False,
                              "production_access_granted":False,"authorization_changed":False},sort_keys=True)); return 0
    except Exception as exc: print(json.dumps({"valid":False,"error":str(exc),"production_access_granted":False},sort_keys=True)); return 2
    print(json.dumps(report,sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
