#!/usr/bin/env python3
"""Reconcile distinct authenticated reviewer attestations for one provider-audit packet."""
from __future__ import annotations
import argparse, hashlib, json, sys
from pathlib import Path
from jsonschema import Draft202012Validator
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.provider_audit_operator_review import ROLES, verify_attestation
from scripts.decision_review_approval_registry import validate_registry, MAX_REGISTRY_BYTES
from scripts.decision_review_registry_checkpoint import read_file
from services.common.strict_json import decode_unique_json

def reconcile(packet_path:Path,evidence_root:Path,index_path:Path,proofs,identity_bindings_path:Path|None=None,expected_roster_sha256:str|None=None,roster_chain_path:Path|None=None,roster_path:Path|None=None,roster_custody_public_key_path:Path|None=None,roster_custody_key_sha256:str|None=None,roster_custody_package_path:Path|None=None,roster_custody_package_sha256:str|None=None,recovery_drill_record_path:Path|None=None,recovery_primary_signature_path:Path|None=None,recovery_primary_public_key_path:Path|None=None,recovery_primary_key_sha256:str|None=None,recovery_witness_signature_path:Path|None=None,recovery_witness_public_key_path:Path|None=None,recovery_witness_key_sha256:str|None=None)->dict:
    packet_raw=read_file(packet_path,16*1024*1024); packet=decode_unique_json(packet_raw.decode("utf-8"))
    packet_sha=hashlib.sha256(packet_raw).hexdigest()
    index_raw=read_file(index_path,MAX_REGISTRY_BYTES)
    records=validate_registry(index_raw)
    indexed={}
    for record in records:
        if record.get("event")=="provider_audit_operator_review_attestation_imported":
            if record.get("receipt_sha256") in indexed: raise ValueError("duplicate_review_attestation_in_index")
            indexed[record["receipt_sha256"]]=record
    seen_roles=set(); seen_reviewers=set(); seen_keys=set(); seen_receipts=set(); verified=[]
    for receipt,signature,public,trust,pin in proofs:
        report=verify_attestation(receipt,signature,public,trust,pin,packet_path,evidence_root)
        if report["packet_sha256"]!=packet_sha: raise ValueError("review_attestation_packet_digest_mismatch")
        role=report["reviewer_role"]; reviewer=report["reviewer_id"]; digest=report["receipt_sha256"]
        signer_key=report["reviewer_signer_key_id"]
        if role in seen_roles: raise ValueError("duplicate_operator_review_role")
        if reviewer in seen_reviewers: raise ValueError("operator_reviewers_must_be_distinct")
        if signer_key in seen_keys: raise ValueError("operator_review_signing_keys_must_be_distinct")
        if digest in seen_receipts: raise ValueError("duplicate_operator_review_receipt")
        record=indexed.get(digest)
        subject=record.get("subject",{}) if record else {}
        if record is None or record.get("receipt_id")!=report["receipt_id"] or record.get("trust_manifest_sha256")!=report["trust_manifest_sha256"] or any(subject.get(k)!=report[k] for k in ("packet_id","packet_sha256","reviewer_role","reviewer_id","reviewer_signer_key_id","disposition","supersedes_receipt_sha256")):
            raise ValueError("verified_operator_review_attestation_missing_or_mismatched_in_append_log")
        seen_roles.add(role); seen_reviewers.add(reviewer); seen_keys.add(signer_key); seen_receipts.add(digest)
        verified.append({"reviewer_role":role,"reviewer_id":reviewer,"receipt_id":report["receipt_id"],
          "reviewer_signer_key_id":signer_key,"receipt_sha256":digest,"supersedes_receipt_sha256":report["supersedes_receipt_sha256"],"disposition":report["disposition"],"index_sequence":record["sequence"]})
    packet_records=[record for record in indexed.values() if record.get("subject",{}).get("packet_id")==packet["packet_id"]
                    and record.get("subject",{}).get("packet_sha256")==packet_sha]
    linked=set()
    by_hash={record["receipt_sha256"]:record for record in packet_records}
    for record in packet_records:
        subject=record.get("subject",{}); parent_sha=subject.get("supersedes_receipt_sha256")
        if parent_sha is None: continue
        parent=by_hash.get(parent_sha)
        if parent is None: raise ValueError("review_supersession_predecessor_missing_from_index")
        if parent_sha in linked: raise ValueError("review_supersession_history_has_fork")
        if parent["sequence"]>=record["sequence"]: raise ValueError("review_supersession_history_order_invalid")
        old=parent.get("subject",{})
        if any(old.get(key)!=subject.get(key) for key in ("packet_id","packet_sha256","reviewer_role","reviewer_id")):
            raise ValueError("review_supersession_history_identity_mismatch")
        linked.add(parent_sha)
    superseded={record.get("subject",{}).get("supersedes_receipt_sha256") for record in packet_records
                if record.get("subject",{}).get("supersedes_receipt_sha256") is not None}
    heads={}
    for record in packet_records:
        if record["receipt_sha256"] not in superseded:
            role=record.get("subject",{}).get("reviewer_role")
            heads.setdefault(role,[]).append(record)
    if any(len(items)!=1 for items in heads.values()): raise ValueError("review_supersession_history_has_multiple_current_heads")
    for role,items in heads.items():
        current=items[0]
        supplied=next((item for item in verified if item["reviewer_role"]==role),None)
        if supplied is not None and supplied["receipt_sha256"]!=current["receipt_sha256"]:
            raise ValueError("current_operator_review_attestation_stale")
    expected=set(ROLES)
    missing=sorted(expected-seen_roles)
    completed=not missing and len(seen_roles)==len(expected) and all(item["disposition"]=="reviewed" for item in verified)
    identity_rows=[]; identity_reconciled=False; roster_sha=None
    roster_provenance_verified=False; roster_provenance_sha256=None; roster_custody_chain_length=0; roster_latest_custody_key_id=None; verified_custody_package_sha256=None
    recovery_drill_signature_claims_verified=False; recovery_drill_reconciled=False; recovery_drill_passed=False
    recovery_drill_sha256=None; recovery_drill_custodian_signatures=[]
    if identity_bindings_path is not None:
        if not expected_roster_sha256 or len(expected_roster_sha256)!=64 or any(c not in "0123456789abcdef" for c in expected_roster_sha256):
            raise ValueError("expected_roster_sha256_required")
        bindings=decode_unique_json(read_file(identity_bindings_path,4*1024*1024).decode("utf-8"))
        if (bindings.get("schema")!="aetherstack.provider-audit-review-identity-bindings/1"
            or bindings.get("packet_sha256")!=packet_sha
            or bindings.get("current_roster_sha256")!=expected_roster_sha256
            or bindings.get("roster_digest_pin_matched") is not True
            or bindings.get("roster_independently_controlled") is not False
            or not isinstance(bindings.get("tenant_id"),str) or not bindings["tenant_id"]
            or not isinstance(bindings.get("current_roster_issuer"),str) or not bindings["current_roster_issuer"]
            or not isinstance(bindings.get("identity_bindings"),list)):
            raise ValueError("oidc_identity_binding_report_mismatch")
        roster_sha=expected_roster_sha256
        current_by_digest={item["receipt_sha256"]:item for item in verified}
        seen_binding_digests=set()
        for row in bindings["identity_bindings"]:
            digest=row.get("receipt_sha256")
            # Old/superseded identity records are kept as history, but must still refer
            # to a receipt in this packet's append-only log.
            if digest not in by_hash: raise ValueError("oidc_identity_binding_receipt_not_in_packet_history")
            if digest not in current_by_digest: continue
            item=current_by_digest[digest]
            if digest in seen_binding_digests: raise ValueError("duplicate_oidc_identity_binding_for_receipt")
            if (row.get("packet_id")!=packet["packet_id"] or row.get("packet_sha256")!=packet_sha
                or row.get("receipt_id")!=item["receipt_id"] or row.get("reviewer_role")!=item["reviewer_role"]
                or row.get("reviewer_id")!=item["reviewer_id"] or row.get("tenant_id")!=bindings["tenant_id"]
                or row.get("oidc_issuer")!=bindings["current_roster_issuer"]
                or row.get("oidc_subject")!=row.get("actor_sub")
                or row.get("identity_authenticated") is not True or row.get("current_roster_binding") is not True
                or row.get("review_roster_sha256")!=expected_roster_sha256
                or row.get("offline_receipt_bytes_verified") is not False
                or row.get("authorization_changed") is not False or row.get("production_access_granted") is not False
                or not isinstance(row.get("role_claim"),str) or not row["role_claim"]):
                raise ValueError("oidc_identity_binding_does_not_match_current_attestation")
            seen_binding_digests.add(digest)
            identity_rows.append({"reviewer_role":item["reviewer_role"],"reviewer_id":item["reviewer_id"],
                "receipt_sha256":digest,"tenant_id":row["tenant_id"],"oidc_issuer":row["oidc_issuer"],
                "oidc_subject":row["oidc_subject"],"role_claim":row["role_claim"],
                "review_roster_sha256":row["review_roster_sha256"],"audit_id":row.get("audit_id")})
        identity_reconciled=(len(current_by_digest)==len(verified)==5 and seen_binding_digests==set(current_by_digest))
    if roster_custody_package_path is not None or roster_custody_package_sha256 is not None:
        if (not roster_custody_package_path or not roster_custody_package_sha256 or not roster_path
            or any(value is not None for value in (roster_chain_path,roster_custody_public_key_path,roster_custody_key_sha256))):
            raise ValueError("roster_custody_package_requires_only_package_pin_and_current_roster")
        from scripts.provider_audit_roster_provenance import verify_custody_package
        proof=verify_custody_package(roster_custody_package_path,roster_custody_package_sha256,roster_path)
        if expected_roster_sha256 and proof["current_roster_sha256"]!=expected_roster_sha256:
            raise ValueError("roster_custody_package_roster_digest_mismatch")
        verified_custody_package_sha256=proof["package_sha256"]
        roster_provenance_verified=True; roster_provenance_sha256=proof["latest_provenance_sha256"]
        roster_custody_chain_length=proof["provenance_count"]; roster_latest_custody_key_id=proof["latest_custody_key_id"]
    recovery_args=(recovery_drill_record_path,recovery_primary_signature_path,recovery_primary_public_key_path,
        recovery_primary_key_sha256,recovery_witness_signature_path,recovery_witness_public_key_path,recovery_witness_key_sha256)
    if any(value is not None for value in recovery_args):
        if not all(value is not None for value in recovery_args):
            raise ValueError("complete_two_custodian_recovery_drill_evidence_required")
        if not verified_custody_package_sha256 or not expected_roster_sha256:
            raise ValueError("recovery_drill_requires_verified_custody_package_and_roster")
        from scripts.provider_audit_roster_recovery_drill import verify_drill
        drill=verify_drill(recovery_drill_record_path,[
            (recovery_primary_signature_path,recovery_primary_public_key_path,recovery_primary_key_sha256),
            (recovery_witness_signature_path,recovery_witness_public_key_path,recovery_witness_key_sha256)],
            expected_roles=("primary_custodian","witness_custodian"))
        if (drill["custody_package_sha256"]!=verified_custody_package_sha256
            or drill["expected_roster_sha256"]!=expected_roster_sha256
            or drill["restored_package_sha256"]!=verified_custody_package_sha256
            or drill["restored_roster_sha256"]!=expected_roster_sha256):
            raise ValueError("recovery_drill_does_not_match_reconciled_custody_artifacts")
        recovery_drill_signature_claims_verified=True; recovery_drill_reconciled=True
        recovery_drill_passed=drill["result"]=="passed"; recovery_drill_sha256=drill["drill_sha256"]
        recovery_drill_custodian_signatures=drill["custodian_signatures"]
    if any(value is not None for value in (roster_chain_path,roster_custody_public_key_path,roster_custody_key_sha256)):
        if not all(value is not None for value in custody_args) or not expected_roster_sha256:
            raise ValueError("complete_roster_provenance_chain_and_trust_pin_required")
        from scripts.provider_audit_roster_provenance import verify_chain
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        chain=decode_unique_json(read_file(roster_chain_path,2*1024*1024).decode("utf-8"))
        public=serialization.load_pem_public_key(read_file(roster_custody_public_key_path,64*1024))
        if not isinstance(public,Ed25519PublicKey): raise ValueError("roster_provenance_requires_ed25519_public_key")
        proof=verify_chain(chain,public,roster_custody_key_sha256,roster_path=roster_path,
            expected_roster_sha256=expected_roster_sha256)
        roster_provenance_verified=True; roster_provenance_sha256=proof["latest_provenance_sha256"]
        roster_custody_chain_length=proof["provenance_count"]
        roster_latest_custody_key_id=proof["latest_custody_key_id"]
    output={"schema":"aetherstack.provider-audit-operator-review-reconciliation/1",
      "packet_id":packet["packet_id"],"packet_sha256":packet_sha,
      "governance_index_sha256":hashlib.sha256(index_raw).hexdigest(),
      "required_reviewer_roles":sorted(expected),"verified_reviewer_count":len(verified),
      "missing_reviewer_roles":missing,"reviewer_attestations":sorted(verified,key=lambda item:item["reviewer_role"]),
      "operator_review_completed":completed,"changes_requested":any(item["disposition"]=="changes_requested" for item in verified),
      "oidc_identity_reconciled":identity_reconciled,"oidc_roster_sha256":roster_sha,
      "roster_pin_origin_independently_verified":False,"oidc_identity_bindings":sorted(identity_rows,key=lambda item:item["reviewer_role"]),
      "roster_provenance_verified":roster_provenance_verified,"roster_provenance_sha256":roster_provenance_sha256,
      "roster_custody_chain_length":roster_custody_chain_length,
      "roster_custody_key_pin_origin_independently_verified":False,
      "roster_latest_custody_key_id":roster_latest_custody_key_id,
      "roster_custody_package_sha256":verified_custody_package_sha256,
      "recovery_drill_signature_claims_verified":recovery_drill_signature_claims_verified,
      "recovery_drill_reconciled":recovery_drill_reconciled,"recovery_drill_passed":recovery_drill_passed,
      "recovery_drill_sha256":recovery_drill_sha256,
      "recovery_drill_custodian_signatures":recovery_drill_custodian_signatures,
      "recovery_drill_operator_observation_independently_verified":False,
      "authorization_changed":False,"data_rights_verified":False,"audit_retention_gate_satisfied":False,
      "production_access_granted":False,"deployment_triggered":False}
    schema=decode_unique_json((ROOT/"vision/schemas/provider-audit-operator-review-reconciliation-v1.schema.json").read_text())
    Draft202012Validator.check_schema(schema); Draft202012Validator(schema).validate(output)
    return output

def main()->int:
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("packet",type=Path); p.add_argument("--evidence-root",required=True,type=Path); p.add_argument("--index",required=True,type=Path)
    p.add_argument("--attestation",action="append",nargs=5,default=[],metavar=("RECEIPT","SIGNATURE","PUBLIC_KEY","TRUST_MANIFEST","TRUST_PIN"))
    p.add_argument("--oidc-identity-bindings",type=Path,help="Tenant-scoped API binding report JSON")
    p.add_argument("--expected-roster-sha256",help="Configured roster digest expected by the operator")
    p.add_argument("--roster-provenance-chain",type=Path)
    p.add_argument("--roster",type=Path,help="Current roster bytes to bind to the custody chain")
    p.add_argument("--roster-custody-public-key",type=Path)
    p.add_argument("--roster-custody-key-sha256",help="Separately configured custody public-key digest")
    p.add_argument("--roster-custody-package",type=Path)
    p.add_argument("--roster-custody-package-sha256",help="Separately stored digest of the custody package")
    p.add_argument("--recovery-drill",type=Path)
    p.add_argument("--recovery-primary-signature",type=Path)
    p.add_argument("--recovery-primary-public-key",type=Path)
    p.add_argument("--recovery-primary-key-sha256")
    p.add_argument("--recovery-witness-signature",type=Path)
    p.add_argument("--recovery-witness-public-key",type=Path)
    p.add_argument("--recovery-witness-key-sha256")
    a=p.parse_args()
    try:
        proofs=[(Path(r),Path(s),Path(k),Path(t),pin) for r,s,k,t,pin in a.attestation]
        output=reconcile(a.packet,a.evidence_root,a.index,proofs,a.oidc_identity_bindings,a.expected_roster_sha256,
            a.roster_provenance_chain,a.roster,a.roster_custody_public_key,a.roster_custody_key_sha256,
            a.roster_custody_package,a.roster_custody_package_sha256,a.recovery_drill,
            a.recovery_primary_signature,a.recovery_primary_public_key,a.recovery_primary_key_sha256,
            a.recovery_witness_signature,a.recovery_witness_public_key,a.recovery_witness_key_sha256)
    except Exception as exc:
        print(json.dumps({"valid_reconciliation":False,"error":str(exc),"operator_review_completed":False,"production_access_granted":False},sort_keys=True)); return 2
    print(json.dumps(output,sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
