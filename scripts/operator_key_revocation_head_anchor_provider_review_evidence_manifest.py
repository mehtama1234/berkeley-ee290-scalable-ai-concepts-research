#!/usr/bin/env python3
"""Build and verify a content-addressed local evidence bundle for a provider review."""
from __future__ import annotations
import argparse, hashlib, json, os, sys
from pathlib import Path
from jsonschema import Draft202012Validator
ROOT=Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path: sys.path.insert(0,str(ROOT))
from scripts.decision_review_registry_checkpoint import MAX_BYTES, canonical_digest, read_file
from scripts.safe_artifact import atomic_create_artifact
from services.common.strict_json import decode_unique_json
SCHEMA=ROOT/"vision/schemas/operator-key-revocation-head-anchor-provider-review-evidence-manifest-v1.schema.json"
CLAIMS={"provider_identity":("provider_identity_reference","provider_identity_evidence_sha256","provider_identity_source_receipt_sha256","provider_identity_capture_attestation_sha256"),"persistence":("persistence_evidence_reference","persistence_evidence_sha256","persistence_source_receipt_sha256","persistence_capture_attestation_sha256"),"anti_rollback":("anti_rollback_evidence_reference","anti_rollback_evidence_sha256","anti_rollback_source_receipt_sha256","anti_rollback_capture_attestation_sha256"),"recovery_drill":("recovery_drill_reference","recovery_drill_evidence_sha256","recovery_drill_source_receipt_sha256","recovery_drill_capture_attestation_sha256")}
def _safe_file(root:Path,relative:str)->Path:
    rel=Path(relative)
    if rel.is_absolute() or not rel.parts or any(part in {".",".."} for part in rel.parts): raise ValueError("provider_review_evidence_path_invalid")
    path=root/rel; cursor=root
    for part in rel.parts:
        cursor=cursor/part
        if cursor.is_symlink(): raise ValueError("provider_review_evidence_symlink_rejected")
    if not path.is_file(): raise ValueError("provider_review_evidence_file_missing")
    return path
def create_manifest(review_path:Path,package_root:Path,evidence_files:dict[str,Path],source_receipt_files:dict[str,Path],rights_files:dict[str,dict[str,Path]]|None=None,capture_files:dict[str,dict[str,Path]]|None=None)->dict:
    review=decode_unique_json(read_file(review_path,MAX_BYTES).decode()); root=Path(package_root).resolve(strict=True)
    if not root.is_dir() or set(evidence_files)!=set(CLAIMS) or set(source_receipt_files)!=set(CLAIMS): raise ValueError("provider_review_evidence_package_inputs_invalid")
    entries=[]
    for claim,(ref_key,digest_key,receipt_digest_key,capture_digest_key) in CLAIMS.items():
        path=Path(evidence_files[claim])
        if not path.is_absolute(): path=root/path
        path=Path(os.path.abspath(path))
        try: relative=path.relative_to(root).as_posix()
        except ValueError: raise ValueError("provider_review_evidence_outside_package_root") from None
        safe=_safe_file(root,relative); digest=hashlib.sha256(read_file(safe,MAX_BYTES)).hexdigest()
        if digest!=review[digest_key]: raise ValueError("provider_review_evidence_digest_does_not_match_review")
        receipt_path=Path(source_receipt_files[claim]); receipt_path=receipt_path if receipt_path.is_absolute() else root/receipt_path
        receipt_path=Path(os.path.abspath(receipt_path))
        try: receipt_relative=receipt_path.relative_to(root).as_posix()
        except ValueError: raise ValueError("provider_review_source_receipt_outside_package_root") from None
        receipt_file=_safe_file(root,receipt_relative)
        receipt=decode_unique_json(read_file(receipt_file,MAX_BYTES).decode())
        if receipt.get("receipt_sha256")!=review[receipt_digest_key]: raise ValueError("provider_review_source_receipt_digest_does_not_match_review")
        from scripts.source_evidence_contract import verify_receipt
        use_by_source={"synthetic":"synthetic_validation","public":"public_evaluation","private":"private_workload","restricted":"held_out_workload"}
        use=use_by_source.get(receipt.get("source_class"))
        if rights_files and claim in rights_files:
            decision_path=Path(rights_files[claim]["decision"]); decision_path=decision_path if decision_path.is_absolute() else root/decision_path
            decision_value=decode_unique_json(read_file(decision_path,MAX_BYTES).decode())
            use=decision_value.get("requested_use")
        if use is None: raise ValueError("provider_review_source_class_invalid")
        verify_receipt(receipt=receipt,content=read_file(safe,MAX_BYTES),required_use=use)
        rights_entry={"rights_decision_relative_path":None,"rights_signature_relative_path":None,"rights_public_key_relative_path":None,
                      "rights_decision_sha256":None,"rights_signature_sha256":None,"rights_public_key_sha256":None}
        if rights_files and claim in rights_files:
            for key,name,digest_name in (("decision","rights_decision_relative_path","rights_decision_sha256"),
                    ("signature","rights_signature_relative_path","rights_signature_sha256"),
                    ("public_key","rights_public_key_relative_path","rights_public_key_sha256")):
                artifact=Path(rights_files[claim][key]); artifact=artifact if artifact.is_absolute() else root/artifact
                try: rights_entry[name]=Path(os.path.abspath(artifact)).relative_to(root).as_posix()
                except ValueError: raise ValueError("provider_review_rights_artifact_outside_package_root") from None
                rights_entry[digest_name]=hashlib.sha256(read_file(_safe_file(root,rights_entry[name]),MAX_BYTES)).hexdigest()
        capture_entry={"capture_attestation_relative_path":None,"capture_signature_relative_path":None,"capture_public_key_relative_path":None,
            "capture_attestation_file_sha256":None,"capture_signature_sha256":None,"capture_public_key_sha256":None,
            "retriever_identity_binding_relative_path":None,"retriever_identity_binding_signature_relative_path":None,
            "retriever_identity_binding_sha256":None,"retriever_identity_binding_signature_sha256":None}
        if capture_files and claim in capture_files:
            for key,name,digest_name in (("attestation","capture_attestation_relative_path","capture_attestation_file_sha256"),
                    ("signature","capture_signature_relative_path","capture_signature_sha256"),
                    ("public_key","capture_public_key_relative_path","capture_public_key_sha256")):
                artifact=Path(capture_files[claim][key]); artifact=artifact if artifact.is_absolute() else root/artifact
                try: capture_entry[name]=Path(os.path.abspath(artifact)).relative_to(root).as_posix()
                except ValueError: raise ValueError("provider_review_capture_artifact_outside_package_root") from None
                capture_entry[digest_name]=hashlib.sha256(read_file(_safe_file(root,capture_entry[name]),MAX_BYTES)).hexdigest()
            attestation_value=decode_unique_json(read_file(_safe_file(root,capture_entry["capture_attestation_relative_path"]),MAX_BYTES).decode())
            if attestation_value.get("attestation_sha256")!=review.get(capture_digest_key): raise ValueError("provider_review_capture_attestation_digest_does_not_match_review")
            binding_values=(capture_files[claim].get("identity_binding_receipt"),capture_files[claim].get("identity_binding_signature"))
            if any(v is not None for v in binding_values):
                if any(v is None for v in binding_values): raise ValueError("provider_review_retriever_identity_binding_inputs_incomplete")
                for value,name,digest_name in zip(binding_values,
                        ("retriever_identity_binding_relative_path","retriever_identity_binding_signature_relative_path"),
                        ("retriever_identity_binding_sha256","retriever_identity_binding_signature_sha256")):
                    artifact=Path(value); artifact=artifact if artifact.is_absolute() else root/artifact
                    try: capture_entry[name]=Path(os.path.abspath(artifact)).relative_to(root).as_posix()
                    except ValueError: raise ValueError("provider_review_retriever_identity_binding_outside_package_root") from None
                    capture_entry[digest_name]=hashlib.sha256(read_file(_safe_file(root,capture_entry[name]),MAX_BYTES)).hexdigest()
        entries.append({"claim":claim,"reference":review[ref_key],"relative_path":relative,"sha256":digest,
                        "source_receipt_relative_path":receipt_relative,"required_use":use,**rights_entry,**capture_entry})
    result={"schema":"aetherstack.operator-key-revocation-head-anchor-provider-review-evidence-manifest/1","review_receipt_sha256":review["receipt_sha256"],"entries":entries}
    result["manifest_sha256"]=canonical_digest(result); Draft202012Validator(decode_unique_json(SCHEMA.read_text())).validate(result); return result
def verify_manifest(manifest_path:Path,package_root:Path,review:dict,rights_trust_manifest_path:Path|None=None,rights_trust_manifest_sha256:str|None=None,capture_trust_manifest_path:Path|None=None,capture_trust_manifest_sha256:str|None=None,identity_authority_public_key_path:Path|None=None,identity_trust_manifest_path:Path|None=None,identity_trust_manifest_sha256:str|None=None,revocation_registry_receipt_path:Path|None=None,revocation_registry_signature_path:Path|None=None,expected_tenant_id:str|None=None)->dict:
    manifest=decode_unique_json(read_file(manifest_path,MAX_BYTES).decode()); Draft202012Validator(decode_unique_json(SCHEMA.read_text())).validate(manifest)
    if canonical_digest({k:v for k,v in manifest.items() if k!="manifest_sha256"})!=manifest["manifest_sha256"] or manifest["review_receipt_sha256"]!=review.get("receipt_sha256"):
        raise ValueError("provider_review_evidence_manifest_digest_or_review_mismatch")
    root=Path(package_root).resolve(strict=True)
    if not root.is_dir(): raise ValueError("provider_review_evidence_root_not_directory")
    entries={entry["claim"]:entry for entry in manifest["entries"]}
    if set(entries)!=set(CLAIMS): raise ValueError("provider_review_evidence_manifest_claims_incomplete")
    rights_verified_count=0; rights_permitted_count=0; rights_denied_count=0; capture_verified_count=0; capture_identity_binding_count=0
    for claim,(ref_key,digest_key,receipt_digest_key,capture_digest_key) in CLAIMS.items():
        entry=entries[claim]
        if entry["reference"]!=review[ref_key] or entry["sha256"]!=review[digest_key]: raise ValueError("provider_review_evidence_manifest_binding_mismatch")
        artifact_pins=(
            ("rights_decision_relative_path","rights_decision_sha256"),
            ("rights_signature_relative_path","rights_signature_sha256"),
            ("rights_public_key_relative_path","rights_public_key_sha256"),
            ("capture_attestation_relative_path","capture_attestation_file_sha256"),
            ("capture_signature_relative_path","capture_signature_sha256"),
            ("capture_public_key_relative_path","capture_public_key_sha256"),
            ("retriever_identity_binding_relative_path","retriever_identity_binding_sha256"),
            ("retriever_identity_binding_signature_relative_path","retriever_identity_binding_signature_sha256"),
        )
        for path_key,digest_key_name in artifact_pins:
            relative=entry[path_key]; pinned=entry[digest_key_name]
            if (relative is None)!=(pinned is None): raise ValueError("provider_review_manifest_artifact_pin_incomplete")
            if relative is not None:
                actual=hashlib.sha256(read_file(_safe_file(root,relative),MAX_BYTES)).hexdigest()
                if actual!=pinned: raise ValueError("provider_review_manifest_artifact_digest_mismatch")
        evidence_path=_safe_file(root,entry["relative_path"])
        evidence_content=read_file(evidence_path,MAX_BYTES)
        observed=hashlib.sha256(evidence_content).hexdigest()
        if observed!=entry["sha256"]: raise ValueError("provider_review_evidence_content_digest_mismatch")
        source_receipt=decode_unique_json(read_file(_safe_file(root,entry["source_receipt_relative_path"]),MAX_BYTES).decode())
        if source_receipt.get("receipt_sha256")!=review[receipt_digest_key]: raise ValueError("provider_review_source_receipt_digest_mismatch")
        capture_paths=(entry["capture_attestation_relative_path"],entry["capture_signature_relative_path"],entry["capture_public_key_relative_path"])
        if any(v is not None for v in capture_paths) and (any(v is None for v in capture_paths) or capture_trust_manifest_path is None or capture_trust_manifest_sha256 is None):
            raise ValueError("provider_review_capture_attestation_inputs_incomplete")
        if source_receipt.get("source_class")!="synthetic" and not all(v is not None for v in capture_paths):
            raise ValueError("provider_review_source_capture_attestation_required")
        if all(v is not None for v in capture_paths):
            attestation_value=decode_unique_json(read_file(_safe_file(root,capture_paths[0]),MAX_BYTES).decode())
            if attestation_value.get("attestation_sha256")!=review.get(capture_digest_key): raise ValueError("provider_review_capture_attestation_digest_mismatch")
            from scripts.source_evidence_capture_attestation import verify_attestation
            capture_report=verify_attestation(attestation_path=_safe_file(root,capture_paths[0]),signature_path=_safe_file(root,capture_paths[1]),public_key_path=_safe_file(root,capture_paths[2]),trust_manifest_path=capture_trust_manifest_path,trust_manifest_sha256=capture_trust_manifest_sha256,source_receipt_path=_safe_file(root,entry["source_receipt_relative_path"]),content_path=evidence_path)
            if capture_report["source_evidence_receipt_sha256"]!=review[receipt_digest_key] or capture_report["content_sha256"]!=entry["sha256"]:
                raise ValueError("provider_review_capture_attestation_binding_mismatch")
            capture_verified_count+=1
            identity_paths=(entry["retriever_identity_binding_relative_path"],entry["retriever_identity_binding_signature_relative_path"])
            identity_inputs=(identity_authority_public_key_path,identity_trust_manifest_path,identity_trust_manifest_sha256,revocation_registry_receipt_path,revocation_registry_signature_path,expected_tenant_id)
            if source_receipt.get("source_class") in {"private", "restricted"} and (
                    any(v is None for v in identity_paths) or any(v is None for v in identity_inputs)):
                raise ValueError("provider_review_private_capture_requires_tenant_identity_binding")
            if any(v is not None for v in identity_inputs) and (any(v is None for v in identity_inputs) or any(v is None for v in identity_paths)):
                raise ValueError("provider_review_retriever_identity_binding_inputs_incomplete")
            if all(v is not None for v in identity_paths):
                from scripts.verify_external_governance_receipt import verify_receipt as verify_identity_binding
                binding=verify_identity_binding(_safe_file(root,identity_paths[0]),_safe_file(root,identity_paths[1]),identity_authority_public_key_path,identity_trust_manifest_path,identity_trust_manifest_sha256,subject_public_key_path=_safe_file(root,capture_paths[2]),revocation_registry_receipt_path=revocation_registry_receipt_path,revocation_registry_signature_path=revocation_registry_signature_path)
                if (binding["subject_id"]!=capture_report["retrieved_by"] or binding["tenant_namespace"]!=expected_tenant_id
                        or binding["role"]!="source_evidence_retriever" or binding["key_id"]!=capture_report["capture_signer_key_id"]):
                    raise ValueError("provider_review_retriever_identity_binding_mismatch")
                capture_identity_binding_count+=1
        from scripts.source_evidence_contract import verify_receipt
        rights_paths=(entry["rights_decision_relative_path"],entry["rights_signature_relative_path"],entry["rights_public_key_relative_path"])
        if any(v is not None for v in rights_paths) and (any(v is None for v in rights_paths) or rights_trust_manifest_path is None or rights_trust_manifest_sha256 is None):
            raise ValueError("provider_review_source_rights_inputs_incomplete")
        if source_receipt.get("source_class")!="synthetic" and not all(v is not None for v in rights_paths):
            raise ValueError("provider_review_source_rights_decision_required")
        kwargs={}
        if all(v is not None for v in rights_paths):
            kwargs={"rights_decision_path":_safe_file(root,rights_paths[0]),"rights_decision_signature_path":_safe_file(root,rights_paths[1]),"rights_decision_public_key_path":_safe_file(root,rights_paths[2]),"rights_decision_trust_manifest_path":rights_trust_manifest_path,"rights_decision_trust_manifest_sha256":rights_trust_manifest_sha256}
        source_report=verify_receipt(receipt=source_receipt,content=evidence_content,required_use=entry["required_use"],**kwargs)
        rights_verified_count+=int(source_report["data_rights_cryptographically_verified"])
        rights_permitted_count+=int(source_report["data_rights_cryptographically_verified"] and source_report["use_permitted_by_verified_decision"])
        rights_denied_count+=int(source_report["data_rights_cryptographically_verified"] and not source_report["use_permitted_by_verified_decision"])
        if source_report["source_reference"]!=entry["reference"] or source_report["content_sha256"]!=entry["sha256"]:
            raise ValueError("provider_review_source_receipt_binding_mismatch")
    return {"status":"verified_content_addressed_provider_review_evidence","manifest_sha256":manifest["manifest_sha256"],"review_receipt_sha256":manifest["review_receipt_sha256"],"verified_evidence_count":4,"all_content_digests_match":True,"source_receipts_verified":True,"source_authenticity_independently_verified":False,"source_capture_attestations_verified_count":capture_verified_count,"retriever_identity_bindings_verified_count":capture_identity_binding_count,"retriever_identity_policy_independently_verified":False,"rights_decisions_verified_count":rights_verified_count,"rights_permitted_decisions_count":rights_permitted_count,"rights_denied_decisions_count":rights_denied_count,"data_rights_cryptographically_verified":rights_verified_count==4,"evidence_semantics_independently_verified":False}
def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); sub=p.add_subparsers(dest="command",required=True)
    c=sub.add_parser("create"); c.add_argument("--review",type=Path,required=True); c.add_argument("--package-root",type=Path,required=True); c.add_argument("--provider-identity",type=Path,required=True); c.add_argument("--persistence",type=Path,required=True); c.add_argument("--anti-rollback",type=Path,required=True); c.add_argument("--recovery-drill",type=Path,required=True); c.add_argument("--provider-identity-receipt",type=Path,required=True); c.add_argument("--persistence-receipt",type=Path,required=True); c.add_argument("--anti-rollback-receipt",type=Path,required=True); c.add_argument("--recovery-drill-receipt",type=Path,required=True)
    for claim in CLAIMS:
        for artifact in ("rights-decision","rights-signature","rights-public-key"):
            c.add_argument(f"--{claim.replace('_','-')}-{artifact}",type=Path)
        for artifact in ("capture-attestation","capture-signature","capture-public-key","retriever-identity-binding","retriever-identity-binding-signature"):
            c.add_argument(f"--{claim.replace('_','-')}-{artifact}",type=Path)
    c.add_argument("--output",type=Path,required=True)
    v=sub.add_parser("verify"); v.add_argument("--manifest",type=Path,required=True); v.add_argument("--package-root",type=Path,required=True); v.add_argument("--review",type=Path,required=True); v.add_argument("--rights-trust-manifest",type=Path); v.add_argument("--rights-trust-manifest-sha256"); v.add_argument("--capture-trust-manifest",type=Path); v.add_argument("--capture-trust-manifest-sha256"); v.add_argument("--identity-authority-public-key",type=Path); v.add_argument("--identity-trust-manifest",type=Path); v.add_argument("--identity-trust-manifest-sha256"); v.add_argument("--revocation-registry-receipt",type=Path); v.add_argument("--revocation-registry-signature",type=Path); v.add_argument("--tenant-id")
    a=p.parse_args(argv)
    try:
        review=decode_unique_json(read_file(a.review,MAX_BYTES).decode())
        if a.command=="create":
            rights={}
            for claim in CLAIMS:
                values={"decision":getattr(a,f"{claim}_rights_decision"),"signature":getattr(a,f"{claim}_rights_signature"),"public_key":getattr(a,f"{claim}_rights_public_key")}
                if any(v is not None for v in values.values()):
                    if any(v is None for v in values.values()): raise ValueError("provider_review_source_rights_artifact_inputs_must_be_complete")
                    rights[claim]=values
            captures={}
            for claim in CLAIMS:
                values={"attestation":getattr(a,f"{claim}_capture_attestation"),"signature":getattr(a,f"{claim}_capture_signature"),"public_key":getattr(a,f"{claim}_capture_public_key")}
                if any(v is not None for v in values.values()):
                    if any(v is None for v in values.values()): raise ValueError("provider_review_capture_artifact_inputs_must_be_complete")
                    captures[claim]=values
                binding_values={"identity_binding_receipt":getattr(a,f"{claim}_retriever_identity_binding"),"identity_binding_signature":getattr(a,f"{claim}_retriever_identity_binding_signature")}
                if any(v is not None for v in binding_values.values()):
                    if any(v is None for v in binding_values.values()): raise ValueError("provider_review_retriever_identity_binding_inputs_must_be_complete")
                    if claim not in captures: raise ValueError("provider_review_retriever_identity_binding_requires_capture_artifact")
                    captures[claim].update(binding_values)
            manifest=create_manifest(a.review,a.package_root,{"provider_identity":a.provider_identity,"persistence":a.persistence,"anti_rollback":a.anti_rollback,"recovery_drill":a.recovery_drill},{"provider_identity":a.provider_identity_receipt,"persistence":a.persistence_receipt,"anti_rollback":a.anti_rollback_receipt,"recovery_drill":a.recovery_drill_receipt},rights,captures)
            atomic_create_artifact(a.output,(json.dumps(manifest,sort_keys=True,indent=2)+"\n").encode(),mode=0o600); result={"created":True,"manifest_sha256":manifest["manifest_sha256"]}
        else: result=verify_manifest(a.manifest,a.package_root,review,a.rights_trust_manifest,a.rights_trust_manifest_sha256,a.capture_trust_manifest,a.capture_trust_manifest_sha256,a.identity_authority_public_key,a.identity_trust_manifest,a.identity_trust_manifest_sha256,a.revocation_registry_receipt,a.revocation_registry_signature,a.tenant_id)
    except Exception as exc: print(json.dumps({"status":"blocked","error":str(exc)},sort_keys=True)); return 2
    print(json.dumps(result,sort_keys=True)); return 0
if __name__=="__main__": raise SystemExit(main())
