"""Create, compare, and verify digest-pinned lifecycle review snapshots."""
from __future__ import annotations
import hashlib, json
from datetime import datetime, timezone
from pathlib import Path
from jsonschema import Draft202012Validator
from scripts.decision_review_registry_checkpoint import read_file, MAX_BYTES
from services.common.strict_json import decode_unique_json
from services.common.private_files import hash_file_no_follow

ROOT=Path(__file__).resolve().parents[1]
SNAPSHOT_SCHEMA=ROOT/"vision/schemas/signer-rotation-lifecycle-snapshot-v1.schema.json"
LIFECYCLE_SCHEMA=ROOT/"vision/schemas/signer-rotation-lifecycle-review-v1.schema.json"
MAX_SNAPSHOT_BYTES=32*1024*1024

def canonical_digest(value)->str:
    return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()

def _load_json_schema(path:Path)->dict:
    schema=decode_unique_json(path.read_text(encoding="utf-8")); Draft202012Validator.check_schema(schema); return schema

def verify_snapshot(path:Path)->dict:
    raw=read_file(path,MAX_SNAPSHOT_BYTES); value=decode_unique_json(raw.decode("utf-8"))
    Draft202012Validator(_load_json_schema(SNAPSHOT_SCHEMA)).validate(value)
    Draft202012Validator(_load_json_schema(LIFECYCLE_SCHEMA)).validate(value["lifecycle_review"])
    observed=canonical_digest({key:item for key,item in value.items() if key!="snapshot_sha256"})
    if observed!=value["snapshot_sha256"]: raise ValueError("lifecycle_snapshot_digest_mismatch")
    return value

def compare_snapshots(previous:dict,current:dict)->dict:
    before=previous["lifecycle_review"]; after=current["lifecycle_review"]
    old_gen=[item["sha256"] for item in before["generations"]]; new_gen=[item["sha256"] for item in after["generations"]]
    old_keys={item["key_id"]:item for item in before["keys"]}; new_keys={item["key_id"]:item for item in after["keys"]}
    changed=[]
    fields=("owner","algorithm","generation_states","generation_rotation_states","rotation_state",
            "custody_attestation_authenticated","custody_receipt_ids","recovery_covered","restore_drill_receipt_ids")
    for key_id in sorted(old_keys.keys()&new_keys.keys()):
        changed_fields=[name for name in fields if old_keys[key_id].get(name)!=new_keys[key_id].get(name)]
        if changed_fields: changed.append({"key_id":key_id,"changed_fields":changed_fields})
    old_rotations=before.get("executor_key_rotation_approvals",[])
    new_rotations=after.get("executor_key_rotation_approvals",[])
    old_rotation_ids=[item["rotation_id"] for item in old_rotations]
    new_rotation_ids=[item["rotation_id"] for item in new_rotations]
    if not set(old_rotation_ids).issubset(new_rotation_ids):
        raise ValueError("executor_rotation_lifecycle_cannot_remove_prior_approvals")
    old_by_id={item["rotation_id"]:item for item in old_rotations}
    new_by_id={item["rotation_id"]:item for item in new_rotations}
    if any(old_by_id[key]!=new_by_id[key] for key in old_by_id):
        raise ValueError("executor_rotation_lifecycle_cannot_rewrite_prior_approvals")
    return {"previous_snapshot_sha256":previous["snapshot_sha256"],
            "added_generations":sorted(set(new_gen)-set(old_gen)),
            "removed_generations":sorted(set(old_gen)-set(new_gen)),
            "generation_order_changed":old_gen!=new_gen and set(old_gen)==set(new_gen),
            "added_keys":sorted(new_keys.keys()-old_keys.keys()),"removed_keys":sorted(old_keys.keys()-new_keys.keys()),
            "changed_keys":changed,
            "added_executor_rotation_approvals":sorted(set(new_rotation_ids)-set(old_rotation_ids)),
            "removed_executor_rotation_approvals":sorted(set(old_rotation_ids)-set(new_rotation_ids)),
            "executor_rotation_order_changed":old_rotation_ids!=new_rotation_ids and set(old_rotation_ids)==set(new_rotation_ids),
            "lineage_findings_changed":before["lineage_findings"]!=after["lineage_findings"],
            "human_review_required":True,"policy_activation_changed":False}

def create_snapshot(lifecycle_report:dict,previous_path:Path|None=None,*,captured_at:str|None=None)->dict:
    Draft202012Validator(_load_json_schema(LIFECYCLE_SCHEMA)).validate(lifecycle_report)
    previous=verify_snapshot(previous_path) if previous_path is not None else None
    result={"schema":"aetherstack.signer-rotation-lifecycle-snapshot/1",
            "captured_at":captured_at or datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),
            "lifecycle_review":lifecycle_report,
            "previous_snapshot_sha256":previous["snapshot_sha256"] if previous else None,
            "comparison":None}
    if previous is not None: result["comparison"]=compare_snapshots(previous,result)
    result["snapshot_sha256"]=canonical_digest(result)
    Draft202012Validator(_load_json_schema(SNAPSHOT_SCHEMA)).validate(result)
    return result
