#!/usr/bin/env python3
"""Review signer and policy continuity across multiple exact trust-manifest generations."""
from __future__ import annotations
import argparse, hashlib, json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.review_trial_readiness_trust_transition import review_transition, _load
from scripts.publish_trial_readiness_trust_manifest import _timestamp

def digest(value): return hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
def review_lineage(generations:list[tuple[Path,str]])->dict:
    if len(generations)<2: raise ValueError("at_least_two_manifest_generations_required")
    loaded=[]; seen_ids={}; supplied=[]
    for path,pin in generations:
        manifest,raw_digest=_load(path)
        if raw_digest!=pin: raise ValueError("manifest_pin_mismatch")
        if manifest["manifest_id"] in seen_ids and seen_ids[manifest["manifest_id"]]!=raw_digest:
            raise ValueError("manifest_id_reused_with_different_bytes_in_lineage")
        seen_ids[manifest["manifest_id"]]=raw_digest
        loaded.append(manifest); supplied.append({"manifest_id":manifest["manifest_id"],"sha256":raw_digest})
    findings=[]
    key_status={}
    last_issue=None
    for i,manifest in enumerate(loaded):
        issue=_timestamp(manifest["issued_at"],f"generation_{i}_issued_at")
        if last_issue is not None and issue<=last_issue:
            findings.append({"code":"lineage_issue_time_not_advanced","generation":i})
        last_issue=issue
        active={item["key_id"] for item in manifest["keys"] if not item["revoked"]}
        current={item["key_id"]:item for item in manifest["keys"]}
        for key_id,status in key_status.items():
            if status=="revoked" and key_id in active:
                findings.append({"code":"revoked_key_reintroduced_later","generation":i,"key_id":key_id})
            elif status=="removed" and key_id in active:
                findings.append({"code":"removed_key_reintroduced_later","generation":i,"key_id":key_id})
        for key_id in set(key_status)|set(current):
            if key_id not in current: key_status[key_id]="removed"
            elif current[key_id]["revoked"]: key_status[key_id]="revoked"
            else: key_status[key_id]="active"
    transitions=[]
    for (left_path,_),(right_path,_) in zip(generations,generations[1:]):
        transitions.append(review_transition(left_path,right_path))
    for index, transition in enumerate(transitions):
        if (transition["current"]["sha256"] != supplied[index]["sha256"]
                or transition["proposed"]["sha256"] != supplied[index + 1]["sha256"]):
            raise ValueError("manifest_changed_during_lineage_review")
    findings.sort(key=lambda item:(item.get("generation",-1),item["code"],item.get("key_id","")))
    report={
        "schema":"aetherstack.trust-manifest-lineage-review/1",
        "generations":supplied,
        "transitions":transitions,
        "lineage_findings":findings,
        "supplied_pins_match_exact_bytes":True,
        "pin_provenance_authenticated":False,
        "all_generation_pins_independently_approved":False,
        "proposed_manifest_approved":False,
        "proposed_manifest_active":False,
        "authorization_changed":False,
    }
    report["lineage_review_sha256"]=digest(report)
    return report

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--generation",action="append",nargs=2,metavar=("MANIFEST","SHA256"),required=True); a=p.parse_args()
    try:
        report=review_lineage([(Path(path),pin) for path,pin in a.generation])
    except Exception as exc: print(json.dumps({"valid":False,"error":str(exc)},sort_keys=True)); return 2
    print(json.dumps(report,sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
