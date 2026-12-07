#!/usr/bin/env python3
"""Create a digest checkpoint tied to the exact signer trust-manifest bytes."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_registry_checkpoint import create_checkpoint
from scripts.safe_artifact import atomic_create_artifact

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("registry",type=Path)
    p.add_argument("--checkpoint-owner-id",required=True)
    p.add_argument("--trust-manifest",required=True,type=Path)
    p.add_argument("--trust-manifest-sha256",required=True)
    p.add_argument("--output",required=True,type=Path)
    p.add_argument("--previous-checkpoint",type=Path)
    p.add_argument("--previous-signature",type=Path)
    p.add_argument("--previous-public-key",type=Path)
    p.add_argument("--previous-trust-manifest",type=Path)
    p.add_argument("--previous-trust-manifest-sha256")
    a=p.parse_args()
    prev=(a.previous_checkpoint,a.previous_signature,a.previous_public_key,a.previous_trust_manifest,a.previous_trust_manifest_sha256)
    try:
        if any(item is not None for item in prev) and any(item is None for item in prev):
            raise ValueError("prior checkpoint continuation requires all prior signature and trust inputs")
        previous=prev if prev[0] is not None else None
        value=create_checkpoint(a.registry,a.checkpoint_owner_id,trust_manifest_path=a.trust_manifest,
                                trust_manifest_sha256=a.trust_manifest_sha256,previous=previous)
        content=(json.dumps(value,sort_keys=True,indent=2)+"\n").encode()
        atomic_create_artifact(a.output,content,mode=0o600)
    except Exception as exc:
        print(json.dumps({"created":False,"error":str(exc)},sort_keys=True)); return 2
    print(json.dumps({"created":True,"checkpoint_sha256":value["checkpoint_sha256"],
                      "sequence":value["sequence"],"entry_count":value["entry_count"],
                      "signer_trust_manifest_sha256":value["signer_trust_manifest_sha256"],
                      "authorization_changed":False},sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
