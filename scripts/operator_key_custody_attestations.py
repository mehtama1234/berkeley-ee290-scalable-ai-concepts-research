"""Verify signed key-custody and recovery restore claims against handoff controls."""
from __future__ import annotations
from pathlib import Path, PurePosixPath
from scripts.operator_key_custody_handoff import verify_handoff, _safe_ref, MAX_EVIDENCE_BYTES
from scripts.decision_review_registry_checkpoint import read_file, MAX_BYTES
from scripts.verify_external_governance_receipt import verify_receipt
from services.common.strict_json import decode_unique_json
from services.common.private_files import hash_file_no_follow

EXECUTOR_CUSTODY_SCOPE = "AetherStack matched-trial execution-observation signing"


def _artifact(root:Path,ref:str,limit:int=MAX_BYTES)->Path:
    ref=_safe_ref(ref); path=root.joinpath(*PurePosixPath(ref).parts)
    try: path.resolve(strict=True).relative_to(root)
    except (OSError,ValueError): raise ValueError("attestation_artifact_outside_evidence_root_or_missing") from None
    hash_file_no_follow(path,max_bytes=limit,collect_bytes=False)
    return path

def _control(handoff:dict,control_id:str)->dict:
    return next(item for item in handoff["controls"] if item["control_id"]==control_id)

def verify_handoff_attestations(handoff_path:Path,evidence_root:Path,*,custody_receipt_ref:str,
        custody_signature_ref:str,custody_signer_public_key_ref:str,custody_trust_manifest_ref:str,
        custody_trust_manifest_sha256:str,custody_subject_public_key_ref:str,
        custody_control_id:str,restore_receipt_ref:str,restore_signature_ref:str,
        restore_signer_public_key_ref:str,restore_trust_manifest_ref:str,
        restore_trust_manifest_sha256:str,encrypted_package_ref:str)->dict:
    base=verify_handoff(handoff_path,evidence_root); root=evidence_root.resolve(strict=True)
    handoff=decode_unique_json(read_file(handoff_path,MAX_BYTES).decode("utf-8"))
    custody_control=_control(handoff,custody_control_id)
    if custody_control_id not in {"current_signer_provenance","successor_signer_provenance"}:
        raise ValueError("custody_attestation_must_bind_current_or_successor_signer_control")
    if custody_control["evidence_status"]!="provided" or custody_control["evidence_reference"]!=_safe_ref(custody_subject_public_key_ref):
        raise ValueError("handoff_custody_control_does_not_reference_attested_public_key")
    recovery_control=_control(handoff,"recovery_recipient_coverage")
    if recovery_control["evidence_status"]!="provided" or recovery_control["evidence_reference"]!=_safe_ref(encrypted_package_ref):
        raise ValueError("handoff_recovery_control_does_not_reference_encrypted_package")
    custody=verify_receipt(_artifact(root,custody_receipt_ref),_artifact(root,custody_signature_ref),
        _artifact(root,custody_signer_public_key_ref),_artifact(root,custody_trust_manifest_ref),
        custody_trust_manifest_sha256,subject_public_key_path=_artifact(root,custody_subject_public_key_ref))
    recovery=verify_receipt(_artifact(root,restore_receipt_ref),_artifact(root,restore_signature_ref),
        _artifact(root,restore_signer_public_key_ref),_artifact(root,restore_trust_manifest_ref),
        restore_trust_manifest_sha256,encrypted_package_path=_artifact(root,encrypted_package_ref,MAX_EVIDENCE_BYTES))
    if custody.get("receipt_type")!="operator_key_custody_attestation": raise ValueError("custody_control_requires_key_custody_attestation")
    if recovery.get("receipt_type")!="recovery_recipient_restore_drill": raise ValueError("recovery_control_requires_restore_drill_receipt")
    if recovery_control["evidence_sha256"]!=recovery["package_sha256"]: raise ValueError("handoff_recovery_package_digest_mismatch")
    return {**base,"authenticated_control_statements":{
        custody_control_id:{"receipt_id":custody["receipt_id"],"key_id":custody["key_id"],"key_algorithm":custody["key_algorithm"],
                            "attestor_id":custody["attestor_id"],"claim_authenticated":True,
                            "physical_custody_independently_observed":False},
        "recovery_recipient_coverage":{"receipt_id":recovery["receipt_id"],"recipient_key_id":recovery["recipient_key_id"],
                                        "package_sha256":recovery["package_sha256"],"custodian_id":recovery["custodian_id"],
                                        "claim_authenticated":True,"restore_operation_independently_observed":False}},
        "production_key_custody_ready":False,"production_access_granted":False,"authorization_changed":False}


def verify_executor_key_custody(proof, evidence_root:Path, *,
        expected_executor_public_key_sha256:str,
        expected_trust_manifest_sha256:str)->dict:
    """Authenticate an independent custody statement for the pinned runner key."""
    root=evidence_root.resolve(strict=True)
    refs=(
        (proof.custody_receipt_reference,proof.custody_receipt_sha256),
        (proof.custody_signature_reference,proof.custody_signature_sha256),
        (proof.custody_signer_public_key_reference,proof.custody_signer_public_key_sha256),
        (proof.executor_public_key_reference,proof.executor_public_key_sha256),
        (proof.trust_manifest_reference,proof.trust_manifest_sha256),
    )
    artifacts={}
    for reference,expected in refs:
        path=_artifact(root,reference)
        observed,_,_=hash_file_no_follow(path,max_bytes=MAX_EVIDENCE_BYTES,collect_bytes=False)
        if observed!=expected:
            raise ValueError("executor_custody_proof_digest_mismatch")
        artifacts[reference]=path
    if proof.executor_public_key_sha256!=expected_executor_public_key_sha256:
        raise ValueError("executor_key_differs_from_preregistered_toolchain_pin")
    if proof.trust_manifest_sha256!=expected_trust_manifest_sha256:
        raise ValueError("executor_custody_trust_policy_differs_from_preregistered_pin")
    custody=verify_receipt(
        artifacts[proof.custody_receipt_reference],
        artifacts[proof.custody_signature_reference],
        artifacts[proof.custody_signer_public_key_reference],
        artifacts[proof.trust_manifest_reference],
        expected_trust_manifest_sha256,
        subject_public_key_path=artifacts[proof.executor_public_key_reference],
    )
    for reference,expected in refs:
        observed,_,_=hash_file_no_follow(artifacts[reference],max_bytes=MAX_EVIDENCE_BYTES,collect_bytes=False)
        if observed!=expected:
            raise ValueError("executor_custody_artifact_changed_during_verification")
    if custody.get("receipt_type")!="operator_key_custody_attestation":
        raise ValueError("executor_custody_proof_requires_key_custody_attestation")
    if custody.get("key_algorithm")!="Ed25519":
        raise ValueError("executor_signing_key_custody_requires_Ed25519")
    if custody.get("custody_scope")!=EXECUTOR_CUSTODY_SCOPE:
        raise ValueError("custody_attestation_scope_does_not_cover_trial_execution_signing")
    if custody.get("public_key_sha256")!=expected_executor_public_key_sha256:
        raise ValueError("custody_attestation_key_differs_from_preregistered_executor_key")
    return {
        "custody_authenticated":True,
        "receipt_id":custody["receipt_id"],
        "attestor_id":custody["attestor_id"],
        "key_owner_id":custody["key_owner_id"],
        "executor_key_id":custody["key_id"],
        "executor_public_key_sha256":custody["public_key_sha256"],
        "trust_manifest_sha256":expected_trust_manifest_sha256,
        "physical_custody_independently_observed":False,
        "production_key_custody_ready":False,
        "production_access_granted":False,
        "authorization_changed":False,
    }
