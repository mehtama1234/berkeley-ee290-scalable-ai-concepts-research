"""Authenticate a trust-policy rollover receipt referenced by a key-custody handoff."""
from __future__ import annotations
from pathlib import Path, PurePosixPath
from scripts.operator_key_custody_handoff import verify_handoff, _safe_ref
from scripts.decision_review_registry_checkpoint import read_file, MAX_BYTES
from scripts.verify_external_governance_receipt import verify_receipt
from services.common.strict_json import decode_unique_json
from services.common.private_files import hash_file_no_follow


def _bound_artifact(root:Path, relative:str, control:dict, label:str)->Path:
    ref=_safe_ref(relative)
    if control["evidence_status"]!="provided" or control["evidence_reference"]!=ref:
        raise ValueError("handoff_control_does_not_reference_"+label)
    path=root.joinpath(*PurePosixPath(ref).parts)
    try: path.resolve(strict=True).relative_to(root)
    except (OSError,ValueError): raise ValueError("governance_artifact_outside_evidence_root_or_missing:"+label) from None
    digest,_,_=hash_file_no_follow(path,max_bytes=MAX_BYTES,collect_bytes=False)
    if digest!=control["evidence_sha256"]: raise ValueError("handoff_artifact_digest_mismatch:"+label)
    return path


def verify_rotation_pin_approval(handoff_path:Path,evidence_root:Path,receipt_ref:str,signature_ref:str,
                                 approver_public_key_ref:str,current_policy_ref:str,current_policy_pin:str,
                                 proposed_policy_ref:str,rollover_packet_ref:str)->dict:
    report=verify_handoff(handoff_path,evidence_root)
    root=evidence_root.resolve(strict=True)
    handoff=decode_unique_json(read_file(handoff_path,MAX_BYTES).decode("utf-8"))
    controls={item["control_id"]:item for item in handoff["controls"]}
    current=_bound_artifact(root,current_policy_ref,controls["current_policy_pin_provenance"],"current_policy")
    proposed=_bound_artifact(root,proposed_policy_ref,controls["successor_signer_provenance"],"proposed_policy")
    receipt=_bound_artifact(root,receipt_ref,controls["rotation_approval_and_pin"],"approval_receipt")
    # Supporting signature, approver key, and rollover packet must also remain inside the evidence root.
    signature=_safe_ref(signature_ref); public_key=_safe_ref(approver_public_key_ref); rollover=_safe_ref(rollover_packet_ref)
    support={}
    for name,relative in (("signature",signature),("approver_public_key",public_key),("rollover_packet",rollover)):
        path=root.joinpath(*PurePosixPath(relative).parts)
        try: path.resolve(strict=True).relative_to(root)
        except (OSError,ValueError): raise ValueError("governance_artifact_outside_evidence_root_or_missing:"+name) from None
        hash_file_no_follow(path,max_bytes=MAX_BYTES,collect_bytes=False); support[name]=path
    verified=verify_receipt(receipt,support["signature"],support["approver_public_key"],current,current_policy_pin,
                            manifest_path=proposed,rollover_packet_path=support["rollover_packet"])
    return {**report,"pin_approval_authenticated":verified["pin_approval_authenticated"],
            "receipt_id":verified["receipt_id"],"receipt_sha256":verified["receipt_sha256"],
            "approver_id":verified["approver_id"],"current_policy_sha256":current_policy_pin,
            "proposed_manifest_id":verified["manifest_id"],"proposed_manifest_sha256":verified["manifest_sha256"],
            "rollover_packet_sha256":verified["rollover_packet_sha256"],
            "authenticated_statements":["current policy pin approval binds the exact rollover packet and proposed policy"],
            "proposed_manifest_activated":False,"production_key_custody_ready":False,
            "production_access_granted":False,"authorization_changed":False}
