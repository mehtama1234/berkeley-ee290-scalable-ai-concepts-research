#!/usr/bin/env python3
"""Restore a registry from a retained snapshot, signed checkpoint, and retention receipt."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_registry_checkpoint import load_checkpoint, read_file, verify_checkpoint, MAX_BYTES
from scripts.decision_review_approval_registry import validate_registry
from scripts.verify_external_governance_receipt import verify_receipt
from scripts.safe_artifact import atomic_create_artifact

def restore_registry(snapshot_path:Path,checkpoint_path:Path,output_path:Path,*,checkpoint_signature_path:Path,
                     checkpoint_public_key_path:Path,checkpoint_trust_manifest_path:Path,
                     checkpoint_trust_manifest_sha256:str,retention_receipt_path:Path,
                     retention_signature_path:Path,custodian_public_key_path:Path,
                     custodian_trust_manifest_path:Path,custodian_trust_manifest_sha256:str)->dict:
    snapshot=read_file(snapshot_path,MAX_BYTES); snapshot_sha=hashlib.sha256(snapshot).hexdigest()
    entries=validate_registry(snapshot); checkpoint=load_checkpoint(checkpoint_path)
    if snapshot_sha!=checkpoint["registry_sha256"] or len(entries)!=checkpoint["entry_count"]:
        raise ValueError("external_snapshot_does_not_exactly_match_checkpoint")
    verify_checkpoint(checkpoint_path,checkpoint_signature_path,checkpoint_public_key_path,snapshot_path,
                      checkpoint_trust_manifest_path,checkpoint_trust_manifest_sha256)
    retention=verify_receipt(
        retention_receipt_path,retention_signature_path,custodian_public_key_path,
        custodian_trust_manifest_path,custodian_trust_manifest_sha256,
        checkpoint_path=checkpoint_path,checkpoint_signature_path=checkpoint_signature_path,
        checkpoint_public_key_path=checkpoint_public_key_path,registry_path=snapshot_path,
        checkpoint_trust_manifest_path=checkpoint_trust_manifest_path,
        checkpoint_trust_manifest_sha256=checkpoint_trust_manifest_sha256,
    )
    if retention.get("receipt_type")!="checkpoint_retention" or retention.get("retention_claim_authenticated") is not True:
        raise ValueError("externally_signed_retention_receipt_required")
    if hashlib.sha256(read_file(snapshot_path,MAX_BYTES)).hexdigest()!=snapshot_sha:
        raise ValueError("external_snapshot_changed_during_restore")
    atomic_create_artifact(output_path,snapshot,mode=0o600)
    return {"restored":True,"registry_sha256":snapshot_sha,"entry_count":len(entries),
            "checkpoint_sha256":checkpoint["checkpoint_sha256"],"retention_receipt_sha256":retention["receipt_sha256"],
            "restored_from_external_snapshot":True,"authorization_changed":False}

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("snapshot",type=Path); p.add_argument("checkpoint",type=Path); p.add_argument("output",type=Path)
    p.add_argument("--checkpoint-signature",required=True,type=Path); p.add_argument("--checkpoint-public-key",required=True,type=Path)
    p.add_argument("--checkpoint-trust-manifest",required=True,type=Path); p.add_argument("--checkpoint-trust-manifest-sha256",required=True)
    p.add_argument("--retention-receipt",required=True,type=Path); p.add_argument("--retention-signature",required=True,type=Path)
    p.add_argument("--custodian-public-key",required=True,type=Path); p.add_argument("--custodian-trust-manifest",required=True,type=Path)
    p.add_argument("--custodian-trust-manifest-sha256",required=True); a=p.parse_args()
    try:
        report=restore_registry(a.snapshot,a.checkpoint,a.output,checkpoint_signature_path=a.checkpoint_signature,
            checkpoint_public_key_path=a.checkpoint_public_key,checkpoint_trust_manifest_path=a.checkpoint_trust_manifest,
            checkpoint_trust_manifest_sha256=a.checkpoint_trust_manifest_sha256,retention_receipt_path=a.retention_receipt,
            retention_signature_path=a.retention_signature,custodian_public_key_path=a.custodian_public_key,
            custodian_trust_manifest_path=a.custodian_trust_manifest,custodian_trust_manifest_sha256=a.custodian_trust_manifest_sha256)
    except Exception as exc: print(json.dumps({"restored":False,"error":str(exc)},sort_keys=True)); return 2
    print(json.dumps(report,sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
