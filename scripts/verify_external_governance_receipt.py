#!/usr/bin/env python3
"""Verify signed, pinned external governance receipts and their exact source bindings."""
from __future__ import annotations
import argparse, base64, binascii, hashlib, json
from datetime import datetime, timezone
from pathlib import Path
import sys
from jsonschema import Draft202012Validator
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PublicKey
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_registry_checkpoint import read_file, verify_checkpoint, canonical_digest, MAX_BYTES, MAX_KEY_BYTES, MAX_TRUST_BYTES
from scripts.verify_trial_readiness_export import verify_trust_manifest
from services.common.strict_json import decode_unique_json

MAX_ENCRYPTED_PACKAGE_BYTES=192*1024*1024

SCHEMA_BY_KIND={
    "trust_manifest_pin_approval_receipt":"trust-manifest-pin-approval-receipt-v1.schema.json",
    "decision_review_checkpoint_retention_receipt":"decision-review-checkpoint-retention-receipt-v1.schema.json",
    "operator_key_custody_attestation":"operator-key-custody-attestation-v1.schema.json",
    "operator_key_identity_binding":"operator-key-identity-binding-v1.schema.json",
    "operator_key_revocation_registry":"operator-key-revocation-registry-v1.schema.json",
    "recovery_recipient_restore_drill_receipt":"recovery-recipient-restore-drill-receipt-v1.schema.json",
    "signer_rotation_review_acknowledgement":"signer-rotation-review-acknowledgement-v1.schema.json",
    "provider_audit_operator_review_attestation":"provider-audit-operator-review-attestation-v1.schema.json",
    "lab09_calibration_review_attestation":"lab09-calibration-review-attestation-v1.schema.json",
    "lab09_configuration_proposal_acceptance":"lab09-configuration-proposal-acceptance-v1.schema.json",
    "deployment_identity_configuration_acknowledgement":"deployment-identity-configuration-acknowledgement-v1.schema.json",
    "controller_fetch_identity_acceptance":"controller-fetch-identity-acceptance-v1.schema.json",
}

def parse_time(value:str)->datetime:
    dt=datetime.fromisoformat(value.replace("Z","+00:00"))
    if dt.tzinfo is None or dt.utcoffset() is None: raise ValueError("receipt_timestamp_requires_timezone")
    return dt.astimezone(timezone.utc)

def _verify_signature(receipt:dict,signature_path:Path,public_key_path:Path,kind:str)->tuple[str,Ed25519PublicKey]:
    env=decode_unique_json(read_file(signature_path,MAX_BYTES).decode())
    schema=decode_unique_json((ROOT/"vision/schemas/external-governance-receipt-signature-v1.schema.json").read_text())
    Draft202012Validator(schema).validate(env)
    if env["artifact_kind"]!=kind or env["artifact_sha256"]!=receipt["receipt_sha256"]:
        raise ValueError("receipt_signature_does_not_bind_artifact")
    key=serialization.load_pem_public_key(read_file(public_key_path,MAX_KEY_BYTES))
    if not isinstance(key,Ed25519PublicKey): raise ValueError("governance_receipt_requires_ed25519_public_key")
    der=key.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id=hashlib.sha256(der).hexdigest()
    if env["key_id"]!=key_id: raise ValueError("receipt_signature_key_id_mismatch")
    try:
        sig=base64.b64decode(env["signature_base64"],validate=True)
        message=f"aetherstack-external-governance-receipt-v1\0{kind}\0{receipt['receipt_sha256']}".encode()
        key.verify(sig,message)
    except (binascii.Error,ValueError): raise ValueError("receipt_signature_base64_malformed") from None
    except InvalidSignature: raise ValueError("external_governance_receipt_signature_invalid") from None
    return key_id,key

def verify_receipt(receipt_path:Path,signature_path:Path,public_key_path:Path,trust_manifest_path:Path,trust_manifest_sha256:str,
                   *,manifest_path:Path|None=None,rollover_packet_path:Path|None=None,
                   checkpoint_path:Path|None=None,checkpoint_signature_path:Path|None=None,
                   checkpoint_public_key_path:Path|None=None,registry_path:Path|None=None,
                   checkpoint_trust_manifest_path:Path|None=None,
                   checkpoint_trust_manifest_sha256:str|None=None,
                   subject_public_key_path:Path|None=None,encrypted_package_path:Path|None=None,
                   revocation_registry_receipt_path:Path|None=None,revocation_registry_signature_path:Path|None=None,
                   lifecycle_snapshot_path:Path|None=None,operator_review_packet_path:Path|None=None,
                   operator_review_evidence_root:Path|None=None,lab09_review_packet_path:Path|None=None,
                   lab09_review_estimate_path:Path|None=None,lab09_review_input_path:Path|None=None,
                   lab09_review_source_root:Path|None=None,lab09_acceptance_proposal_path:Path|None=None,
                   lab09_acceptance_estimate_path:Path|None=None,lab09_acceptance_input_path:Path|None=None,
                   lab09_acceptance_source_root:Path|None=None,lab09_acceptance_calibration_receipt_path:Path|None=None,
                   lab09_acceptance_calibration_signature_path:Path|None=None,
                   lab09_acceptance_calibration_public_key_path:Path|None=None,
                   lab09_acceptance_calibration_trust_manifest_path:Path|None=None,
                   lab09_acceptance_calibration_trust_manifest_sha256:str|None=None,
                   lab09_acceptance_calibration_packet_path:Path|None=None,
                   lab09_acceptance_identity_binding_receipt_path:Path|None=None,
                   lab09_acceptance_identity_binding_signature_path:Path|None=None,
                   lab09_acceptance_identity_authority_public_key_path:Path|None=None,
                   lab09_acceptance_identity_trust_manifest_path:Path|None=None,
                   lab09_acceptance_identity_trust_manifest_sha256:str|None=None,
                   lab09_acceptance_revocation_registry_receipt_path:Path|None=None,
                   lab09_acceptance_revocation_registry_signature_path:Path|None=None)->dict:
    if bool(checkpoint_trust_manifest_path)!=bool(checkpoint_trust_manifest_sha256):
        raise ValueError("checkpoint trust manifest and pin must be supplied together")
    receipt=decode_unique_json(read_file(receipt_path,MAX_BYTES).decode())
    if not isinstance(receipt,dict): raise ValueError("receipt_must_be_object")
    kind=receipt.get("schema","").removeprefix("aetherstack.").replace("/1","")
    # Bind schema IDs to the exact trust-manifest artifact kind.
    if receipt.get("schema")=="aetherstack.trust-manifest-pin-approval-receipt/1": kind="trust_manifest_pin_approval_receipt"
    elif receipt.get("schema")=="aetherstack.decision-review-checkpoint-retention-receipt/1": kind="decision_review_checkpoint_retention_receipt"
    elif receipt.get("schema")=="aetherstack.operator-key-custody-attestation/1": kind="operator_key_custody_attestation"
    elif receipt.get("schema")=="aetherstack.operator-key-identity-binding/1": kind="operator_key_identity_binding"
    elif receipt.get("schema")=="aetherstack.operator-key-revocation-registry/1": kind="operator_key_revocation_registry"
    elif receipt.get("schema")=="aetherstack.recovery-recipient-restore-drill-receipt/1": kind="recovery_recipient_restore_drill_receipt"
    elif receipt.get("schema")=="aetherstack.signer-rotation-review-acknowledgement/1": kind="signer_rotation_review_acknowledgement"
    elif receipt.get("schema")=="aetherstack.provider-audit-operator-review-attestation/1": kind="provider_audit_operator_review_attestation"
    elif receipt.get("schema")=="aetherstack.lab09-calibration-review-attestation/1": kind="lab09_calibration_review_attestation"
    elif receipt.get("schema")=="aetherstack.lab09-configuration-proposal-acceptance/1": kind="lab09_configuration_proposal_acceptance"
    elif receipt.get("schema")=="aetherstack.deployment-identity-configuration-acknowledgement/1": kind="deployment_identity_configuration_acknowledgement"
    elif receipt.get("schema")=="aetherstack.controller-fetch-identity-acceptance/1": kind="controller_fetch_identity_acceptance"
    else: raise ValueError("unsupported_external_governance_receipt")
    schema=decode_unique_json((ROOT/"vision/schemas"/SCHEMA_BY_KIND[kind]).read_text())
    Draft202012Validator(schema).validate(receipt)
    if canonical_digest({key:value for key,value in receipt.items() if key!="receipt_sha256"})!=receipt["receipt_sha256"]:
        raise ValueError("receipt_sha256_mismatch")
    key_id,_=_verify_signature(receipt,signature_path,public_key_path,kind)
    trust_bytes=read_file(trust_manifest_path,MAX_TRUST_BYTES)
    trust=verify_trust_manifest(trust_bytes,expected_sha256=trust_manifest_sha256,key_id=key_id,artifact_kind=kind)
    if kind=="deployment_identity_configuration_acknowledgement":
        if receipt["trust_manifest_sha256"]!=trust_manifest_sha256 or receipt["deployment_trust_manifest_sha256"]!=trust_manifest_sha256:
            raise ValueError("deployment_identity_acknowledgement_trust_pin_mismatch")
        if trust["owner"]!=receipt["reviewer_id"]:
            raise ValueError("pinned_signer_owner_does_not_match_platform_identity_reviewer")
        reviewed=parse_time(receipt["reviewed_at"])
        expires=parse_time(receipt["expires_at"])
        instant=datetime.now(timezone.utc)
        if reviewed>instant or expires<=reviewed:
            raise ValueError("deployment_identity_acknowledgement_validity_interval_invalid")
        return {"valid_receipt":True,"receipt_type":kind,"receipt_id":receipt["receipt_id"],
                "receipt_sha256":receipt["receipt_sha256"],"reviewer_id":receipt["reviewer_id"],
                "reviewed_at":receipt["reviewed_at"],"expires_at":receipt["expires_at"],
                "acknowledgement_current":instant<expires,"environment_id":receipt["environment_id"],
                "issuer":receipt["issuer"],"jwks_url":receipt["jwks_url"],"audience":receipt["audience"],
                "deployment_trust_manifest_sha256":receipt["deployment_trust_manifest_sha256"],
                "supersedes_receipt_sha256":receipt["supersedes_receipt_sha256"],
                "trust_manifest_sha256":trust_manifest_sha256,
                "authorization_changed":False,"production_access_granted":False}
    if kind=="controller_fetch_identity_acceptance":
        if receipt["trust_manifest_sha256"]!=trust_manifest_sha256:
            raise ValueError("controller_fetch_identity_acceptance_trust_pin_mismatch")
        if trust["owner"]!=receipt["reviewer_id"]:
            raise ValueError("pinned_signer_owner_does_not_match_controller_identity_reviewer")
        reviewed=parse_time(receipt["reviewed_at"]); expires=parse_time(receipt["expires_at"])
        instant=datetime.now(timezone.utc)
        if reviewed>instant or expires<=reviewed or (expires-reviewed).total_seconds()>90*24*60*60:
            raise ValueError("controller_fetch_identity_acceptance_validity_interval_invalid")
        return {"valid_receipt":True,"receipt_type":kind,"receipt_id":receipt["receipt_id"],
            "receipt_sha256":receipt["receipt_sha256"],"reviewer_id":receipt["reviewer_id"],
            "reviewed_at":receipt["reviewed_at"],"expires_at":receipt["expires_at"],
            "acceptance_current":instant<expires,"environment_id":receipt["environment_id"],
            "issuer":receipt["issuer"],"jwks_url":receipt["jwks_url"],"audience":receipt["audience"],
            "service_subject":receipt["service_subject"],"tenant_namespace":receipt["tenant_namespace"],
            "roles":receipt["roles"],"max_token_lifetime_seconds":receipt["max_token_lifetime_seconds"],
            "revocation_runbook_version":receipt["revocation_runbook_version"],
            "revocation_runbook_sha256":receipt["revocation_runbook_sha256"],
            "trust_manifest_sha256":trust_manifest_sha256,"authorization_changed":False,
            "production_access_granted":False}
    if kind=="signer_rotation_review_acknowledgement":
        if lifecycle_snapshot_path is None: raise ValueError("lifecycle_review_acknowledgement_requires_snapshot")
        if receipt["trust_manifest_sha256"]!=trust_manifest_sha256: raise ValueError("review_acknowledgement_trust_pin_mismatch")
        if trust["owner"]!=receipt["approver_id"]: raise ValueError("pinned_signer_owner_does_not_match_review_approver")
        from scripts.signer_rotation_lifecycle_artifact import verify_snapshot
        snapshot=verify_snapshot(lifecycle_snapshot_path)
        if (snapshot["snapshot_sha256"]!=receipt["snapshot_sha256"]
                or snapshot["previous_snapshot_sha256"]!=receipt["previous_snapshot_sha256"]):
            raise ValueError("review_acknowledgement_does_not_bind_lifecycle_snapshot")
        reviewed=parse_time(receipt["reviewed_at"])
        instant=datetime.now(timezone.utc)
        if reviewed>instant:
            raise ValueError("review_acknowledgement_timestamp_is_in_the_future")
        expires_at=receipt.get("expires_at")
        current=True
        if expires_at is not None:
            expires=parse_time(expires_at)
            if expires<=reviewed or (expires-reviewed).total_seconds()>90*24*60*60:
                raise ValueError("review_acknowledgement_validity_interval_invalid")
            current=instant<expires
        sequence=receipt.get("sequence")
        if sequence is not None and type(sequence) is not int:
            raise ValueError("review_acknowledgement_sequence_invalid")
        decision=receipt.get("decision","accept")
        return {"valid_receipt":True,"receipt_type":"signer_rotation_review_acknowledgement",
                "receipt_id":receipt["receipt_id"],"receipt_sha256":receipt["receipt_sha256"],
                "approver_id":receipt["approver_id"],"disposition":receipt["disposition"],
                "decision":decision,"review_sequence":sequence,
                "supersedes_receipt_sha256":receipt.get("supersedes_receipt_sha256"),
                "expires_at":expires_at,"acknowledgement_current":current,
                "snapshot_sha256":snapshot["snapshot_sha256"],
                "previous_snapshot_sha256":snapshot["previous_snapshot_sha256"],
                "review_acknowledgement_authenticated":True,"policy_activated":False,
                "trust_manifest_sha256":trust_manifest_sha256,"authorization_changed":False,
                "production_access_granted":False}
    if kind=="provider_audit_operator_review_attestation":
        if operator_review_packet_path is None or operator_review_evidence_root is None:
            raise ValueError("provider_audit_review_requires_packet_and_evidence_root")
        if trust["owner"]!=receipt["reviewer_id"]:
            raise ValueError("pinned_signer_owner_does_not_match_review_reviewer")
        packet_raw=read_file(operator_review_packet_path,MAX_BYTES)
        if hashlib.sha256(packet_raw).hexdigest()!=receipt["packet_sha256"]:
            raise ValueError("review_attestation_packet_digest_mismatch")
        from scripts.check_provider_audit_operator_review_packet import check_packet
        preflight=check_packet(packet_raw,operator_review_evidence_root)
        if preflight.get("ready_for_operator_review") is not True:
            raise ValueError("review_attestation_packet_not_ready_for_review")
        packet=decode_unique_json(packet_raw.decode("utf-8"))
        if packet.get("packet_id")!=receipt["packet_id"]:
            raise ValueError("review_attestation_packet_id_mismatch")
        if packet.get("review_assignments",{}).get(receipt["reviewer_role"])!=receipt["reviewer_id"]:
            raise ValueError("review_attestation_reviewer_does_not_match_packet_assignment")
        if receipt["trust_manifest_sha256"]!=trust_manifest_sha256:
            raise ValueError("review_attestation_trust_manifest_pin_mismatch")
        if parse_time(receipt["reviewed_at"])>datetime.now(timezone.utc):
            raise ValueError("review_attestation_timestamp_is_in_the_future")
        return {"valid_receipt":True,"receipt_type":kind,"receipt_id":receipt["receipt_id"],
            "receipt_sha256":receipt["receipt_sha256"],"packet_id":receipt["packet_id"],
            "packet_sha256":receipt["packet_sha256"],"reviewer_role":receipt["reviewer_role"],
            "reviewer_id":receipt["reviewer_id"],"reviewer_signer_key_id":key_id,"disposition":receipt["disposition"],
            "supersedes_receipt_sha256":receipt["supersedes_receipt_sha256"],
            "trust_manifest_sha256":trust_manifest_sha256,"reviewer_identity_authenticated":True,
            "packet_preflight_ready":True,"operator_review_completed":False,
            "authorization_changed":False,"production_access_granted":False}
    if kind=="lab09_calibration_review_attestation":
        if any(x is None for x in (lab09_review_packet_path,lab09_review_estimate_path,lab09_review_input_path,lab09_review_source_root)):
            raise ValueError("lab09_calibration_review_requires_packet_estimate_input_and_source_root")
        if trust["owner"]!=receipt["reviewer_id"]: raise ValueError("pinned_signer_owner_does_not_match_lab09_reviewer")
        if receipt["trust_manifest_sha256"]!=trust_manifest_sha256: raise ValueError("lab09_review_trust_manifest_pin_mismatch")
        packet_raw=read_file(lab09_review_packet_path,MAX_BYTES)
        from scripts.check_lab09_calibration_review_packet import check_packet
        preflight=check_packet(lab09_review_packet_path,lab09_review_estimate_path,lab09_review_input_path,lab09_review_source_root)
        if preflight.get("ready_for_operator_review") is not True: raise ValueError("lab09_review_packet_not_ready")
        packet=decode_unique_json(packet_raw.decode())
        if packet["packet_sha256"]!=receipt["packet_sha256"]: raise ValueError("lab09_review_packet_digest_mismatch")
        if packet["packet_id"]!=receipt["packet_id"] or packet["reviewer_id"]!=receipt["reviewer_id"]:
            raise ValueError("lab09_review_packet_assignment_mismatch")
        if parse_time(receipt["reviewed_at"])>datetime.now(timezone.utc): raise ValueError("lab09_review_timestamp_is_in_the_future")
        return {"valid_receipt":True,"receipt_type":kind,"receipt_id":receipt["receipt_id"],
            "receipt_sha256":receipt["receipt_sha256"],"packet_id":receipt["packet_id"],"packet_sha256":receipt["packet_sha256"],
            "reviewer_id":receipt["reviewer_id"],"reviewer_signer_key_id":key_id,"disposition":receipt["disposition"],
            "supersedes_receipt_sha256":receipt["supersedes_receipt_sha256"],"trust_manifest_sha256":trust_manifest_sha256,
            "reviewer_identity_authenticated":True,"source_pins_rehashed":True,"calibration_estimate_accepted":receipt["disposition"]=="accepted",
            "data_rights_verified":False,"split_custody_verified":False,"held_out_execution_authorized":False,
            "promotion_eligible":False,"authorization_changed":False,"production_access_granted":False}
    if kind=="lab09_configuration_proposal_acceptance":
        required=(lab09_acceptance_proposal_path,lab09_acceptance_estimate_path,lab09_acceptance_input_path,
            lab09_acceptance_source_root,lab09_acceptance_calibration_receipt_path,
            lab09_acceptance_calibration_signature_path,lab09_acceptance_calibration_public_key_path,
            lab09_acceptance_calibration_trust_manifest_path,lab09_acceptance_calibration_trust_manifest_sha256,
            lab09_acceptance_calibration_packet_path,lab09_acceptance_identity_binding_receipt_path,
            lab09_acceptance_identity_binding_signature_path,lab09_acceptance_identity_authority_public_key_path,
            lab09_acceptance_identity_trust_manifest_path,lab09_acceptance_identity_trust_manifest_sha256,
            lab09_acceptance_revocation_registry_receipt_path,lab09_acceptance_revocation_registry_signature_path)
        if any(x is None for x in required): raise ValueError("lab09_proposal_acceptance_requires_proposal_and_calibration_review_chain")
        if trust["owner"]!=receipt["operator_id"]: raise ValueError("pinned_signer_owner_does_not_match_lab09_operator")
        if receipt["trust_manifest_sha256"]!=trust_manifest_sha256: raise ValueError("lab09_proposal_acceptance_trust_pin_mismatch")
        if parse_time(receipt["reviewed_at"])>datetime.now(timezone.utc): raise ValueError("lab09_proposal_acceptance_timestamp_is_in_the_future")
        from scripts.accept_lab09_configuration_proposal import _recompute_proposal
        proposal=_recompute_proposal(lab09_acceptance_proposal_path,lab09_acceptance_estimate_path,
            lab09_acceptance_input_path,lab09_acceptance_source_root,lab09_acceptance_calibration_receipt_path,
            lab09_acceptance_calibration_signature_path,lab09_acceptance_calibration_public_key_path,
            lab09_acceptance_calibration_trust_manifest_path,lab09_acceptance_calibration_trust_manifest_sha256,
            lab09_acceptance_calibration_packet_path)
        if proposal["proposal_id"]!=receipt["proposal_id"] or proposal["proposal_sha256"]!=receipt["proposal_sha256"]:
            raise ValueError("lab09_proposal_acceptance_proposal_binding_mismatch")
        operator_binding=verify_receipt(lab09_acceptance_identity_binding_receipt_path,
            lab09_acceptance_identity_binding_signature_path,lab09_acceptance_identity_authority_public_key_path,
            lab09_acceptance_identity_trust_manifest_path,lab09_acceptance_identity_trust_manifest_sha256,
            subject_public_key_path=public_key_path,
            revocation_registry_receipt_path=lab09_acceptance_revocation_registry_receipt_path,
            revocation_registry_signature_path=lab09_acceptance_revocation_registry_signature_path)
        expected_tenant_namespace=hashlib.sha256(receipt["tenant_id"].encode("utf-8")).hexdigest()
        if (operator_binding.get("receipt_type")!="operator_key_identity_binding"
                or operator_binding.get("subject_id")!=receipt["operator_id"]
                or operator_binding.get("tenant_namespace")!=expected_tenant_namespace
                or operator_binding.get("role")!=receipt["operator_role_claim"]
                or operator_binding.get("key_id")!=key_id):
            raise ValueError("lab09_operator_identity_binding_mismatch")
        return {"valid_receipt":True,"receipt_type":kind,"receipt_id":receipt["receipt_id"],
            "receipt_sha256":receipt["receipt_sha256"],"proposal_id":receipt["proposal_id"],
            "proposal_sha256":receipt["proposal_sha256"],"tenant_id":receipt["tenant_id"],
            "operator_id":receipt["operator_id"],"operator_role_claim":receipt["operator_role_claim"],
            "operator_signer_key_id":key_id,"disposition":receipt["disposition"],
            "supersedes_receipt_sha256":receipt["supersedes_receipt_sha256"],
            "operator_identity_authenticated":True,"operator_role_claim_authenticated":True,
            "operator_role_independently_authenticated":False,"tenant_scope_claim_authenticated":True,
            "tenant_scope_independently_authenticated":False,
            "identity_source_independently_verified":operator_binding["identity_source_independently_verified"],
            "identity_binding_receipt_sha256":operator_binding["receipt_sha256"],
            "proposal_chain_recomputed":True,"proposal_acceptance_recorded":True,
            "proposal_acceptance_accepted":receipt["disposition"]=="accepted",
            "recommendation_activation_eligible":False,"source_rights_verified":False,
            "split_custody_verified":False,"held_out_execution_authorized":False,
            "authorization_changed":False,"production_access_granted":False,
            "trust_manifest_sha256":trust_manifest_sha256}
    if kind=="operator_key_custody_attestation":
        if subject_public_key_path is None: raise ValueError("custody_attestation_requires_subject_public_key")
        if receipt["trust_manifest_sha256"]!=trust_manifest_sha256: raise ValueError("custody_receipt_trust_pin_mismatch")
        if trust["owner"]!=receipt["attestor_id"]: raise ValueError("pinned_signer_owner_does_not_match_key_custody_attestor")
        if receipt["attestor_id"]==receipt["key_owner_id"]: raise ValueError("key_custody_attestor_must_be_independent_of_key_owner")
        key_bytes=read_file(subject_public_key_path,MAX_KEY_BYTES)
        if hashlib.sha256(key_bytes).hexdigest()!=receipt["public_key_sha256"]: raise ValueError("custody_receipt_public_key_bytes_mismatch")
        subject=serialization.load_pem_public_key(key_bytes)
        if isinstance(subject,Ed25519PublicKey): algorithm="Ed25519"
        elif isinstance(subject,X25519PublicKey): algorithm="X25519"
        else: raise ValueError("custody_attestation_key_algorithm_unsupported")
        subject_der=subject.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
        subject_id=hashlib.sha256(subject_der).hexdigest()
        if algorithm!=receipt["key_algorithm"] or subject_id!=receipt["key_id"]: raise ValueError("custody_receipt_key_identity_mismatch")
        attested=parse_time(receipt["attested_at"]); valid_until=parse_time(receipt["valid_until"])
        if attested>datetime.now(timezone.utc): raise ValueError("custody_attestation_timestamp_is_in_the_future")
        if valid_until<=attested: raise ValueError("custody_attestation_validity_interval_invalid")
        if datetime.now(timezone.utc)>=valid_until: raise ValueError("custody_attestation_expired")
        return {"valid_receipt":True,"receipt_type":"operator_key_custody_attestation","receipt_id":receipt["receipt_id"],"receipt_sha256":receipt["receipt_sha256"],
                "attestor_id":receipt["attestor_id"],"attestor_role_claim":receipt["attestor_role"],"key_owner_id":receipt["key_owner_id"],
                "key_id":subject_id,"key_algorithm":algorithm,"public_key_sha256":receipt["public_key_sha256"],"signer_key_id":key_id,
                "provenance_method_claim":receipt["provenance_method"],"custody_scope":receipt["custody_scope"],"valid_until":receipt["valid_until"],
                "custody_claim_authenticated":True,"physical_custody_independently_observed":False,
                "trust_manifest_sha256":trust_manifest_sha256,"authorization_changed":False,"production_access_granted":False}
    if kind=="operator_key_identity_binding":
        if subject_public_key_path is None: raise ValueError("identity_binding_requires_subject_public_key")
        if receipt["trust_manifest_sha256"]!=trust_manifest_sha256: raise ValueError("identity_binding_trust_pin_mismatch")
        if trust["owner"]!=receipt["identity_authority_id"]: raise ValueError("pinned_signer_owner_does_not_match_identity_authority")
        key_bytes=read_file(subject_public_key_path,MAX_KEY_BYTES)
        if hashlib.sha256(key_bytes).hexdigest()!=receipt["public_key_sha256"]: raise ValueError("identity_binding_public_key_bytes_mismatch")
        subject=serialization.load_pem_public_key(key_bytes)
        if isinstance(subject,Ed25519PublicKey): algorithm="Ed25519"
        elif isinstance(subject,X25519PublicKey): algorithm="X25519"
        else: raise ValueError("identity_binding_key_algorithm_unsupported")
        subject_der=subject.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
        key_id_observed=hashlib.sha256(subject_der).hexdigest()
        if algorithm!=receipt["key_algorithm"] or key_id_observed!=receipt["key_id"]:
            raise ValueError("identity_binding_key_identity_mismatch")
        issued=parse_time(receipt["issued_at"]); valid_until=parse_time(receipt["valid_until"])
        revocation_checked=parse_time(receipt["revocation_checked_at"]); instant=datetime.now(timezone.utc)
        if issued>instant or revocation_checked>instant: raise ValueError("identity_binding_timestamp_is_in_the_future")
        if valid_until<=issued or (valid_until-issued).total_seconds()>90*24*60*60:
            raise ValueError("identity_binding_validity_interval_invalid")
        if valid_until<=instant: raise ValueError("identity_binding_expired")
        if (instant-revocation_checked).total_seconds()>24*60*60:
            raise ValueError("identity_binding_revocation_check_stale")
        if revocation_registry_receipt_path is None or revocation_registry_signature_path is None:
            raise ValueError("identity_binding_requires_signed_revocation_registry")
        registry=verify_receipt(revocation_registry_receipt_path,revocation_registry_signature_path,
            public_key_path,trust_manifest_path,trust_manifest_sha256)
        if registry.get("receipt_type")!="operator_key_revocation_registry":
            raise ValueError("identity_binding_requires_signed_revocation_registry")
        if (registry["receipt_sha256"]!=receipt["revocation_registry_sha256"]
                or registry["identity_authority_id"]!=receipt["identity_authority_id"]
                or registry["identity_source_issuer"]!=receipt["identity_source_issuer"]
                or registry["identity_source_audience"]!=receipt["identity_source_audience"]
                or registry["identity_source_policy_sha256"]!=receipt["identity_source_policy_sha256"]):
            raise ValueError("identity_binding_revocation_registry_reference_mismatch")
        entry=next((item for item in registry["entries"] if item["subject_id"]==receipt["subject_id"]
            and item["tenant_namespace"]==receipt["tenant_namespace"] and item["role"]==receipt["role"]
            and item["key_id"]==key_id_observed),None)
        if entry is None: raise ValueError("identity_binding_missing_from_revocation_registry")
        if entry["status"]!="active": raise ValueError("identity_binding_revoked")
        return {"valid_receipt":True,"receipt_type":kind,"receipt_id":receipt["receipt_id"],
                "receipt_sha256":receipt["receipt_sha256"],"identity_authority_id":receipt["identity_authority_id"],
                "identity_source_issuer":receipt["identity_source_issuer"],"identity_source_audience":receipt["identity_source_audience"],
                "identity_source_policy_sha256":receipt["identity_source_policy_sha256"],"subject_id":receipt["subject_id"],
                "tenant_namespace":receipt["tenant_namespace"],"role":receipt["role"],"key_id":key_id_observed,
                "key_algorithm":algorithm,"public_key_sha256":receipt["public_key_sha256"],
                "revocation_registry_sha256":receipt["revocation_registry_sha256"],"revocation_registry_sequence":registry["registry_sequence"],
                "revocation_registry_valid_until":registry["valid_until"],"revocation_checked_at":receipt["revocation_checked_at"],
                "revocation_status_claim":receipt["revocation_status"],"valid_until":receipt["valid_until"],
                "identity_binding_claim_authenticated":True,"revocation_entry_verified":True,"revocation_registry_fresh_signed_claim":True,
                "identity_source_independently_verified":False,"revocation_registry_current_head_independently_verified":False,
                "trust_manifest_sha256":trust_manifest_sha256,
                "authorization_changed":False,"production_access_granted":False}
    if kind=="operator_key_revocation_registry":
        if receipt["trust_manifest_sha256"]!=trust_manifest_sha256: raise ValueError("revocation_registry_trust_pin_mismatch")
        if trust["owner"]!=receipt["identity_authority_id"]: raise ValueError("pinned_signer_owner_does_not_match_identity_authority")
        generated=parse_time(receipt["generated_at"]); valid_until=parse_time(receipt["valid_until"]); instant=datetime.now(timezone.utc)
        if generated>instant: raise ValueError("revocation_registry_timestamp_is_in_the_future")
        if valid_until<=instant or valid_until<=generated or (valid_until-generated).total_seconds()>24*60*60:
            raise ValueError("revocation_registry_snapshot_expired_or_interval_invalid")
        keys=[(entry["subject_id"],entry["tenant_namespace"],entry["role"],entry["key_id"]) for entry in receipt["entries"]]
        if len(keys)!=len(set(keys)): raise ValueError("revocation_registry_duplicate_binding")
        return {"valid_receipt":True,"receipt_type":kind,"receipt_id":receipt["receipt_id"],
            "receipt_sha256":receipt["receipt_sha256"],"identity_authority_id":receipt["identity_authority_id"],
            "identity_source_issuer":receipt["identity_source_issuer"],"identity_source_audience":receipt["identity_source_audience"],
            "identity_source_policy_sha256":receipt["identity_source_policy_sha256"],"registry_sequence":receipt["registry_sequence"],
            "previous_registry_sha256":receipt["previous_registry_sha256"],"generated_at":receipt["generated_at"],
            "valid_until":receipt["valid_until"],"entries":receipt["entries"],"signer_key_id":key_id,
            "snapshot_signature_authenticated":True,"snapshot_fresh":True,"latest_head_independently_verified":False,
            "trust_manifest_sha256":trust_manifest_sha256,"authorization_changed":False,"production_access_granted":False}
    if kind=="recovery_recipient_restore_drill_receipt":
        if encrypted_package_path is None: raise ValueError("restore_drill_receipt_requires_encrypted_package")
        if receipt["trust_manifest_sha256"]!=trust_manifest_sha256: raise ValueError("restore_drill_trust_pin_mismatch")
        if trust["owner"]!=receipt["custodian_id"]: raise ValueError("pinned_signer_owner_does_not_match_recovery_custodian")
        if key_id==receipt["recipient_key_id"]: raise ValueError("restore_drill_signer_must_be_distinct_from_recovery_recipient")
        package_bytes=read_file(encrypted_package_path,MAX_ENCRYPTED_PACKAGE_BYTES)
        if hashlib.sha256(package_bytes).hexdigest()!=receipt["package_sha256"]: raise ValueError("restore_drill_package_digest_mismatch")
        envelope=decode_unique_json(package_bytes.decode("utf-8"))
        if (envelope.get("schema")!="aetherstack.decision-review-recovery-encrypted-package/1"
                or envelope.get("algorithm")!="X25519-HKDF-SHA256+A256GCM"):
            raise ValueError("restore_drill_encrypted_package_invalid")
        recipient_ids=[entry.get("key_id") for entry in envelope.get("recipients",[]) if isinstance(entry,dict)]
        if (not recipient_ids or len(set(recipient_ids))!=len(recipient_ids)
                or any(not isinstance(value,str) or len(value)!=64 or any(c not in "0123456789abcdef" for c in value) for value in recipient_ids)):
            raise ValueError("restore_drill_encrypted_package_recipients_invalid")
        if receipt["recipient_key_id"] not in recipient_ids: raise ValueError("restore_drill_recipient_not_in_encrypted_package")
        performed=parse_time(receipt["performed_at"])
        if performed>datetime.now(timezone.utc): raise ValueError("restore_drill_timestamp_is_in_the_future")
        return {"valid_receipt":True,"receipt_type":"recovery_recipient_restore_drill","receipt_id":receipt["receipt_id"],"receipt_sha256":receipt["receipt_sha256"],
                "custodian_id":receipt["custodian_id"],"custodian_role_claim":receipt["custodian_role"],"package_sha256":receipt["package_sha256"],
                "recipient_key_id":receipt["recipient_key_id"],"checkpoint_sha256":receipt["checkpoint_sha256"],"registry_sha256":receipt["registry_sha256"],
                "restore_drill_claim_authenticated":True,"restore_operation_independently_observed":False,
                "trust_manifest_sha256":trust_manifest_sha256,"authorization_changed":False,"production_access_granted":False}
    if kind=="trust_manifest_pin_approval_receipt":
        if manifest_path is None or rollover_packet_path is None: raise ValueError("pin_approval_requires_manifest_and_rollover_packet")
        manifest_bytes=read_file(manifest_path,MAX_TRUST_BYTES)
        rollover=decode_unique_json(read_file(rollover_packet_path,MAX_BYTES).decode())
        rollover_schema=decode_unique_json((ROOT/"vision/schemas/trust-manifest-rollover-packet-v1.schema.json").read_text())
        Draft202012Validator(rollover_schema).validate(rollover)
        if canonical_digest({key:value for key,value in rollover.items() if key!="rollover_packet_sha256"})!=rollover["rollover_packet_sha256"]:
            raise ValueError("rollover_packet_sha256_mismatch")
        if (hashlib.sha256(manifest_bytes).hexdigest()!=receipt["manifest_sha256"]
                or hashlib.sha256(manifest_bytes).hexdigest()!=rollover["proposed"]["sha256"]
                or receipt["manifest_id"]!=rollover["proposed"]["manifest_id"]
                or receipt["rollover_packet_sha256"]!=rollover["rollover_packet_sha256"]
                or receipt["previous_manifest_sha256"]!=rollover["current"]["sha256"]):
            raise ValueError("pin_approval_receipt_does_not_bind_rollover_candidate")
        current_bytes=read_file(trust_manifest_path,MAX_TRUST_BYTES)
        if hashlib.sha256(current_bytes).hexdigest()!=receipt["previous_manifest_sha256"]:
            raise ValueError("current_trust_manifest_does_not_match_approved_predecessor")
        manifest=decode_unique_json(manifest_bytes.decode())
        if manifest.get("manifest_id")!=receipt["manifest_id"]: raise ValueError("approved_manifest_id_mismatch")
        if trust["owner"]!=receipt["approver_id"]: raise ValueError("pinned_signer_owner_does_not_match_approver_id")
        if parse_time(receipt["approved_at"])>datetime.now(timezone.utc):
            raise ValueError("pin_approval_timestamp_is_in_the_future")
        return {"valid_receipt":True,"receipt_type":"trust_manifest_pin_approval","receipt_id":receipt["receipt_id"],"receipt_sha256":receipt["receipt_sha256"],
                "manifest_id":receipt["manifest_id"],"manifest_sha256":receipt["manifest_sha256"],
                "rollover_packet_sha256":receipt["rollover_packet_sha256"],
                "approver_id":receipt["approver_id"],"pin_approval_authenticated":True,
                "manifest_activated":False,"trust_manifest_sha256":trust_manifest_sha256,
                "authorization_changed":False,"data_rights_verified":False,
                "held_out_execution_authorized":False,"production_access_granted":False}

    required=(checkpoint_path,checkpoint_signature_path,checkpoint_public_key_path,registry_path)
    if any(item is None for item in required): raise ValueError("retention_receipt_requires_checkpoint_and_registry")
    cp_trust_path=checkpoint_trust_manifest_path or trust_manifest_path
    cp_trust_pin=checkpoint_trust_manifest_sha256 or trust_manifest_sha256
    cp_result=verify_checkpoint(checkpoint_path,checkpoint_signature_path,checkpoint_public_key_path,registry_path,
                                cp_trust_path,cp_trust_pin)
    cp=decode_unique_json(read_file(checkpoint_path,MAX_BYTES).decode())
    cp_sig=read_file(checkpoint_signature_path,MAX_BYTES)
    if (receipt["checkpoint_sha256"]!=cp["checkpoint_sha256"]
            or receipt["checkpoint_signature_sha256"]!=hashlib.sha256(cp_sig).hexdigest()
            or receipt["registry_sha256"]!=cp["registry_sha256"]
            or receipt["entry_count"]!=cp["entry_count"]):
        raise ValueError("retention_receipt_does_not_bind_checkpoint")
    if receipt["custodian_id"]==cp["checkpoint_owner_id"] or key_id==cp_result["checkpoint_signer_key_id"]:
        raise ValueError("retention_custodian_must_be_distinct_from_checkpoint_owner")
    if trust["owner"]!=receipt["custodian_id"]: raise ValueError("pinned_signer_owner_does_not_match_retention_custodian")
    if parse_time(receipt["recorded_at"])>datetime.now(timezone.utc):
        raise ValueError("retention_record_timestamp_is_in_the_future")
    retention_until=parse_time(receipt["retention_until"])
    if retention_until<=parse_time(receipt["recorded_at"]): raise ValueError("retention_until_must_follow_recorded_at")
    return {"valid_receipt":True,"receipt_type":"checkpoint_retention","receipt_id":receipt["receipt_id"],"receipt_sha256":receipt["receipt_sha256"],
            "checkpoint_sha256":cp["checkpoint_sha256"],"registry_sha256":cp["registry_sha256"],
            "entry_count":cp["entry_count"],"custodian_id":receipt["custodian_id"],
            "retention_reference":receipt["retention_reference"],
            "retention_until":receipt["retention_until"],"retention_window_current":datetime.now(timezone.utc)<retention_until,
            "retention_claim_authenticated":True,"external_storage_independently_observed":False,
            "trust_manifest_sha256":trust_manifest_sha256,"authorization_changed":False,"data_rights_verified":False,
            "held_out_execution_authorized":False,"production_access_granted":False}

def main()->int:
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("receipt",type=Path); p.add_argument("--signature",required=True,type=Path); p.add_argument("--public-key",required=True,type=Path)
    p.add_argument("--trust-manifest",required=True,type=Path); p.add_argument("--trust-manifest-sha256",required=True)
    p.add_argument("--manifest",type=Path); p.add_argument("--rollover-packet",type=Path)
    p.add_argument("--checkpoint",type=Path); p.add_argument("--checkpoint-signature",type=Path); p.add_argument("--checkpoint-public-key",type=Path); p.add_argument("--registry",type=Path)
    p.add_argument("--checkpoint-trust-manifest",type=Path); p.add_argument("--checkpoint-trust-manifest-sha256")
    p.add_argument("--subject-public-key",type=Path); p.add_argument("--encrypted-package",type=Path)
    p.add_argument("--revocation-registry-receipt",type=Path); p.add_argument("--revocation-registry-signature",type=Path)
    p.add_argument("--lifecycle-snapshot",type=Path)
    p.add_argument("--operator-review-packet",type=Path); p.add_argument("--operator-review-evidence-root",type=Path)
    a=p.parse_args()
    try: report=verify_receipt(a.receipt,a.signature,a.public_key,a.trust_manifest,a.trust_manifest_sha256,
        manifest_path=a.manifest,rollover_packet_path=a.rollover_packet,checkpoint_path=a.checkpoint,
        checkpoint_signature_path=a.checkpoint_signature,checkpoint_public_key_path=a.checkpoint_public_key,
        registry_path=a.registry,checkpoint_trust_manifest_path=a.checkpoint_trust_manifest,
        checkpoint_trust_manifest_sha256=a.checkpoint_trust_manifest_sha256,
        subject_public_key_path=a.subject_public_key,encrypted_package_path=a.encrypted_package,
        revocation_registry_receipt_path=a.revocation_registry_receipt,revocation_registry_signature_path=a.revocation_registry_signature,
        lifecycle_snapshot_path=a.lifecycle_snapshot,operator_review_packet_path=a.operator_review_packet,
        operator_review_evidence_root=a.operator_review_evidence_root)
    except Exception as exc: print(json.dumps({"valid_receipt":False,"error":str(exc)},sort_keys=True)); return 2
    print(json.dumps(report,sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
