#!/usr/bin/env python3
"""Verify and append authenticated external governance receipts."""
from __future__ import annotations
import argparse, fcntl, json, os, stat
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.verify_external_governance_receipt import verify_receipt
from scripts.decision_review_approval_registry import validate_registry, canonical_digest, MAX_REGISTRY_BYTES

def append_governance_receipt(path:Path,verified:dict)->dict:
    supported={"trust_manifest_pin_approval","checkpoint_retention","operator_key_custody_attestation","operator_key_identity_binding","operator_key_revocation_registry","recovery_recipient_restore_drill","signer_rotation_review_acknowledgement","provider_audit_operator_review_attestation","lab09_calibration_review_attestation","lab09_configuration_proposal_acceptance"}
    if verified.get("valid_receipt") is not True or verified.get("receipt_type") not in supported:
        raise ValueError("only authenticated governance receipts may be indexed")
    if verified.get("authorization_changed") is not False:
        raise ValueError("receipt index cannot carry authorization state")
    fd=os.open(path,os.O_RDWR|os.O_APPEND|os.O_CREAT|os.O_NOFOLLOW,0o600)
    try:
        fcntl.flock(fd,fcntl.LOCK_EX); info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode): raise ValueError("governance_index_must_be_regular_file")
        if stat.S_IMODE(info.st_mode)&0o077: raise ValueError("governance_index_permissions_must_be_private")
        os.lseek(fd,0,os.SEEK_SET); chunks=[]; total=0
        while True:
            part=os.read(fd,min(65536,MAX_REGISTRY_BYTES+1-total))
            if not part: break
            chunks.append(part); total+=len(part)
            if total>MAX_REGISTRY_BYTES: raise ValueError("governance_index_too_large")
        records=validate_registry(b"".join(chunks))
        if any(record.get("receipt_sha256")==verified["receipt_sha256"] for record in records):
            raise ValueError("governance_receipt_already_indexed")
        if (verified["receipt_type"]=="provider_audit_operator_review_attestation"
                and any(record.get("receipt_type")==verified["receipt_type"] and record.get("receipt_id")==verified["receipt_id"] for record in records)):
            raise ValueError("governance_receipt_id_already_indexed")
        if verified["receipt_type"]=="trust_manifest_pin_approval":
            event="trust_manifest_pin_approval_imported"
            subject={"manifest_id":verified["manifest_id"],"manifest_sha256":verified["manifest_sha256"],
                     "approver_id":verified["approver_id"],"rollover_packet_sha256":verified["rollover_packet_sha256"]}
        elif verified["receipt_type"]=="checkpoint_retention":
            event="checkpoint_retention_receipt_imported"
            subject={"checkpoint_sha256":verified["checkpoint_sha256"],"registry_sha256":verified["registry_sha256"],
                     "entry_count":verified["entry_count"],"custodian_id":verified["custodian_id"],
                     "retention_until":verified["retention_until"],"retention_reference":verified["retention_reference"]}
        elif verified["receipt_type"]=="operator_key_custody_attestation":
            event="operator_key_custody_attestation_imported"
            subject={"key_id":verified["key_id"],"key_algorithm":verified["key_algorithm"],
                     "key_owner_id":verified["key_owner_id"],"attestor_id":verified["attestor_id"],
                     "valid_until":verified["valid_until"],"physical_custody_independently_observed":False}
        elif verified["receipt_type"]=="operator_key_identity_binding":
            event="operator_key_identity_binding_imported"
            subject={"key_id":verified["key_id"],"key_algorithm":verified["key_algorithm"],
                     "subject_id":verified["subject_id"],"tenant_namespace":verified["tenant_namespace"],
                     "role":verified["role"],"valid_until":verified["valid_until"],
                     "identity_source_independently_verified":False}
        elif verified["receipt_type"]=="operator_key_revocation_registry":
            event="operator_key_revocation_registry_imported"
            subject={"registry_sequence":verified["registry_sequence"],"generated_at":verified["generated_at"],
                     "valid_until":verified["valid_until"],"entry_count":len(verified["entries"]),
                     "latest_head_independently_verified":False}
        elif verified["receipt_type"]=="recovery_recipient_restore_drill":
            event="recovery_recipient_restore_drill_receipt_imported"
            subject={"package_sha256":verified["package_sha256"],"recipient_key_id":verified["recipient_key_id"],
                     "checkpoint_sha256":verified["checkpoint_sha256"],"registry_sha256":verified["registry_sha256"],
                     "custodian_id":verified["custodian_id"],"restore_operation_independently_observed":False}
        elif verified["receipt_type"]=="signer_rotation_review_acknowledgement":
            event="signer_rotation_review_acknowledgement_imported"
            acknowledgement_records=[record for record in records if record.get("event")==event
                                     and record.get("receipt_type")==verified["receipt_type"]]
            review_sequence=verified.get("review_sequence")
            supersedes=verified.get("supersedes_receipt_sha256")
            if review_sequence is None and any(record.get("subject",{}).get("review_sequence") is not None
                                               for record in acknowledgement_records):
                raise ValueError("legacy_review_acknowledgement_cannot_follow_sequenced_head")
            if review_sequence is not None:
                previous_receipt=acknowledgement_records[-1]["receipt_sha256"] if acknowledgement_records else None
                if review_sequence!=len(acknowledgement_records)+1 or supersedes!=previous_receipt:
                    raise ValueError("review_acknowledgement_must_supersede_current_indexed_head")
                if any(record.get("subject",{}).get("supersedes_receipt_sha256")==supersedes
                       for record in acknowledgement_records) and supersedes is not None:
                    raise ValueError("review_acknowledgement_predecessor_already_superseded")
            subject={"snapshot_sha256":verified["snapshot_sha256"],"previous_snapshot_sha256":verified["previous_snapshot_sha256"],
                     "approver_id":verified["approver_id"],"disposition":verified["disposition"],
                     "decision":verified.get("decision","accept"),"review_sequence":review_sequence,
                     "supersedes_receipt_sha256":supersedes,"expires_at":verified.get("expires_at"),
                     "acknowledgement_current":verified.get("acknowledgement_current",True),
                     "policy_activated":False}
        elif verified["receipt_type"]=="lab09_calibration_review_attestation":
            prior_sha=verified["supersedes_receipt_sha256"]
            review_records=[record for record in records if record.get("event")=="lab09_calibration_review_attestation_imported"]
            if prior_sha is not None:
                prior=next((record for record in review_records if record.get("receipt_sha256")==prior_sha),None)
                if prior is None: raise ValueError("lab09_review_supersession_target_not_in_append_log")
                old=prior.get("subject",{})
                if old.get("packet_id")!=verified["packet_id"] or old.get("reviewer_id")!=verified["reviewer_id"]:
                    raise ValueError("lab09_review_supersession_target_identity_mismatch")
                if any(item.get("subject",{}).get("supersedes_receipt_sha256")==prior_sha for item in review_records):
                    raise ValueError("lab09_review_receipt_already_superseded")
            elif any(item.get("subject",{}).get("packet_id")==verified["packet_id"]
                     and item.get("subject",{}).get("reviewer_id")==verified["reviewer_id"]
                     and not any(child.get("subject",{}).get("supersedes_receipt_sha256")==item.get("receipt_sha256") for child in review_records)
                     for item in review_records):
                raise ValueError("lab09_review_current_receipt_requires_supersession")
            event="lab09_calibration_review_attestation_imported"
            subject={"packet_id":verified["packet_id"],"packet_sha256":verified["packet_sha256"],
                "reviewer_id":verified["reviewer_id"],"reviewer_signer_key_id":verified["reviewer_signer_key_id"],
                "disposition":verified["disposition"],"calibration_estimate_accepted":verified["calibration_estimate_accepted"],
                "reviewer_identity_authenticated":True,"supersedes_receipt_sha256":prior_sha,
                "promotion_eligible":False}
        elif verified["receipt_type"]=="lab09_configuration_proposal_acceptance":
            prior_sha=verified["supersedes_receipt_sha256"]
            records_for_proposal=[record for record in records if record.get("event")=="lab09_configuration_proposal_acceptance_imported"]
            if prior_sha is not None:
                prior=next((record for record in records_for_proposal if record.get("receipt_sha256")==prior_sha),None)
                if prior is None: raise ValueError("proposal_acceptance_supersession_target_not_in_append_log")
                old=prior.get("subject",{})
                if (old.get("proposal_id")!=verified["proposal_id"] or old.get("proposal_sha256")!=verified["proposal_sha256"]
                        or old.get("tenant_id")!=verified["tenant_id"] or old.get("operator_id")!=verified["operator_id"]):
                    raise ValueError("proposal_acceptance_supersession_target_identity_mismatch")
                if any(item.get("subject",{}).get("supersedes_receipt_sha256")==prior_sha for item in records_for_proposal):
                    raise ValueError("proposal_acceptance_receipt_already_superseded")
            elif any(item.get("subject",{}).get("proposal_sha256")==verified["proposal_sha256"]
                     and item.get("subject",{}).get("tenant_id")==verified["tenant_id"]
                     and item.get("subject",{}).get("operator_id")==verified["operator_id"]
                     and not any(child.get("subject",{}).get("supersedes_receipt_sha256")==item.get("receipt_sha256") for child in records_for_proposal)
                     for item in records_for_proposal):
                raise ValueError("proposal_acceptance_current_receipt_requires_supersession")
            event="lab09_configuration_proposal_acceptance_imported"
            subject={"proposal_id":verified["proposal_id"],"proposal_sha256":verified["proposal_sha256"],
                "tenant_id":verified["tenant_id"],"operator_id":verified["operator_id"],
                "operator_role_claim":verified["operator_role_claim"],"operator_signer_key_id":verified["operator_signer_key_id"],
                "disposition":verified["disposition"],"operator_identity_authenticated":True,
                "operator_role_independently_authenticated":False,"tenant_scope_claim_authenticated":True,
                "tenant_scope_independently_authenticated":False,
                "identity_binding_receipt_sha256":verified["identity_binding_receipt_sha256"],
                "identity_source_independently_verified":verified["identity_source_independently_verified"],
                "proposal_acceptance_accepted":verified["proposal_acceptance_accepted"],
                "supersedes_receipt_sha256":prior_sha,
                "recommendation_activation_eligible":False}
        else:
            prior_sha=verified["supersedes_receipt_sha256"]
            prior=None
            review_records=[record for record in records if record.get("event")=="provider_audit_operator_review_attestation_imported"]
            if prior_sha is not None:
                prior=next((record for record in review_records if record.get("receipt_sha256")==prior_sha),None)
                if prior is None: raise ValueError("review_supersession_target_not_in_append_log")
                old=prior.get("subject",{})
                if (old.get("packet_id")!=verified["packet_id"] or old.get("packet_sha256")!=verified["packet_sha256"]
                        or old.get("reviewer_role")!=verified["reviewer_role"] or old.get("reviewer_id")!=verified["reviewer_id"]):
                    raise ValueError("review_supersession_target_identity_mismatch")
                if any(item.get("subject",{}).get("supersedes_receipt_sha256")==prior_sha for item in review_records):
                    raise ValueError("review_receipt_already_superseded")
            else:
                current=[item for item in review_records if item.get("subject",{}).get("packet_id")==verified["packet_id"]
                         and item.get("subject",{}).get("reviewer_role")==verified["reviewer_role"]
                         and not any(child.get("subject",{}).get("supersedes_receipt_sha256")==item.get("receipt_sha256") for child in review_records)]
                if current: raise ValueError("review_role_has_current_receipt_requires_supersession")
            event="provider_audit_operator_review_attestation_imported"
            subject={"packet_id":verified["packet_id"],"packet_sha256":verified["packet_sha256"],
                     "reviewer_role":verified["reviewer_role"],"reviewer_id":verified["reviewer_id"],
                     "reviewer_signer_key_id":verified["reviewer_signer_key_id"],
                     "disposition":verified["disposition"],"reviewer_identity_authenticated":True,
                     "supersedes_receipt_sha256":prior_sha}
        unsigned={"sequence":len(records)+1,"event":event,"receipt_type":verified["receipt_type"],
                  "receipt_id":verified["receipt_id"],"receipt_sha256":verified["receipt_sha256"],
                  "subject":subject,"trust_manifest_sha256":verified["trust_manifest_sha256"],
                  "previous_entry_sha256":records[-1]["entry_sha256"] if records else None,
                  "authorization_changed":False,"data_rights_verified":False,
                  "held_out_execution_authorized":False,"production_access_granted":False}
        record={**unsigned,"entry_sha256":canonical_digest(unsigned)}
        encoded=(json.dumps(record,sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\n").encode()
        if total+len(encoded)>MAX_REGISTRY_BYTES: raise ValueError("governance_index_capacity_exceeded")
        view=memoryview(encoded)
        while view: view=view[os.write(fd,view):]
        os.fsync(fd); return record
    finally:
        fcntl.flock(fd,fcntl.LOCK_UN); os.close(fd)

def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("receipt",type=Path); p.add_argument("index",type=Path)
    p.add_argument("--signature",required=True,type=Path); p.add_argument("--public-key",required=True,type=Path)
    p.add_argument("--trust-manifest",required=True,type=Path); p.add_argument("--trust-manifest-sha256",required=True)
    p.add_argument("--manifest",type=Path); p.add_argument("--rollover-packet",type=Path)
    p.add_argument("--checkpoint",type=Path); p.add_argument("--checkpoint-signature",type=Path); p.add_argument("--checkpoint-public-key",type=Path); p.add_argument("--registry",type=Path)
    p.add_argument("--checkpoint-trust-manifest",type=Path); p.add_argument("--checkpoint-trust-manifest-sha256")
    p.add_argument("--subject-public-key",type=Path); p.add_argument("--encrypted-package",type=Path)
    p.add_argument("--lifecycle-snapshot",type=Path)
    p.add_argument("--operator-review-packet",type=Path); p.add_argument("--operator-review-evidence-root",type=Path)
    p.add_argument("--lab09-review-packet",type=Path); p.add_argument("--lab09-review-estimate",type=Path)
    p.add_argument("--lab09-review-input",type=Path); p.add_argument("--lab09-review-source-root",type=Path)
    p.add_argument("--lab09-acceptance-proposal",type=Path); p.add_argument("--lab09-acceptance-estimate",type=Path)
    p.add_argument("--lab09-acceptance-input",type=Path); p.add_argument("--lab09-acceptance-source-root",type=Path)
    p.add_argument("--lab09-acceptance-calibration-receipt",type=Path)
    p.add_argument("--lab09-acceptance-calibration-signature",type=Path)
    p.add_argument("--lab09-acceptance-calibration-public-key",type=Path)
    p.add_argument("--lab09-acceptance-calibration-trust-manifest",type=Path)
    p.add_argument("--lab09-acceptance-calibration-trust-manifest-sha256")
    p.add_argument("--lab09-acceptance-calibration-packet",type=Path)
    p.add_argument("--lab09-acceptance-identity-binding",type=Path)
    p.add_argument("--lab09-acceptance-identity-binding-signature",type=Path)
    p.add_argument("--lab09-acceptance-identity-authority-public-key",type=Path)
    p.add_argument("--lab09-acceptance-identity-trust-manifest",type=Path)
    p.add_argument("--lab09-acceptance-identity-trust-manifest-sha256")
    p.add_argument("--lab09-acceptance-revocation-registry",type=Path)
    p.add_argument("--lab09-acceptance-revocation-registry-signature",type=Path)
    a=p.parse_args()
    try:
        verified=verify_receipt(a.receipt,a.signature,a.public_key,a.trust_manifest,a.trust_manifest_sha256,
                                manifest_path=a.manifest,rollover_packet_path=a.rollover_packet,
                                checkpoint_path=a.checkpoint,checkpoint_signature_path=a.checkpoint_signature,
                                checkpoint_public_key_path=a.checkpoint_public_key,registry_path=a.registry,
                                checkpoint_trust_manifest_path=a.checkpoint_trust_manifest,
                                checkpoint_trust_manifest_sha256=a.checkpoint_trust_manifest_sha256,
                                subject_public_key_path=a.subject_public_key,encrypted_package_path=a.encrypted_package,
        lifecycle_snapshot_path=a.lifecycle_snapshot,operator_review_packet_path=a.operator_review_packet,
        operator_review_evidence_root=a.operator_review_evidence_root,lab09_review_packet_path=a.lab09_review_packet,
        lab09_review_estimate_path=a.lab09_review_estimate,lab09_review_input_path=a.lab09_review_input,
        lab09_review_source_root=a.lab09_review_source_root,lab09_acceptance_proposal_path=a.lab09_acceptance_proposal,
        lab09_acceptance_estimate_path=a.lab09_acceptance_estimate,lab09_acceptance_input_path=a.lab09_acceptance_input,
        lab09_acceptance_source_root=a.lab09_acceptance_source_root,
        lab09_acceptance_calibration_receipt_path=a.lab09_acceptance_calibration_receipt,
        lab09_acceptance_calibration_signature_path=a.lab09_acceptance_calibration_signature,
        lab09_acceptance_calibration_public_key_path=a.lab09_acceptance_calibration_public_key,
        lab09_acceptance_calibration_trust_manifest_path=a.lab09_acceptance_calibration_trust_manifest,
        lab09_acceptance_calibration_trust_manifest_sha256=a.lab09_acceptance_calibration_trust_manifest_sha256,
        lab09_acceptance_calibration_packet_path=a.lab09_acceptance_calibration_packet,
        lab09_acceptance_identity_binding_receipt_path=a.lab09_acceptance_identity_binding,
        lab09_acceptance_identity_binding_signature_path=a.lab09_acceptance_identity_binding_signature,
        lab09_acceptance_identity_authority_public_key_path=a.lab09_acceptance_identity_authority_public_key,
        lab09_acceptance_identity_trust_manifest_path=a.lab09_acceptance_identity_trust_manifest,
        lab09_acceptance_identity_trust_manifest_sha256=a.lab09_acceptance_identity_trust_manifest_sha256,
        lab09_acceptance_revocation_registry_receipt_path=a.lab09_acceptance_revocation_registry,
        lab09_acceptance_revocation_registry_signature_path=a.lab09_acceptance_revocation_registry_signature)
        record=append_governance_receipt(a.index,verified)
    except Exception as exc: print(json.dumps({"indexed":False,"error":str(exc)},sort_keys=True)); return 2
    print(json.dumps({"indexed":True,"sequence":record["sequence"],"entry_sha256":record["entry_sha256"],"authorization_changed":False},sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
