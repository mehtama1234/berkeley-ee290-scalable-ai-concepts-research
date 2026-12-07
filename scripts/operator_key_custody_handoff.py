"""Create and verify an operator key-custody and signer-rotation evidence handoff."""
from __future__ import annotations
import hashlib, json
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from jsonschema import Draft202012Validator
from scripts.decision_review_registry_checkpoint import read_file, MAX_BYTES
from services.common.strict_json import decode_unique_json
from services.common.private_files import hash_file_no_follow

ROOT=Path(__file__).resolve().parents[1]
MAX_EVIDENCE_BYTES=192*1024*1024
SCHEMA=ROOT/"vision/schemas/operator-key-custody-readiness-handoff-v1.schema.json"
CONTROLS=[
 ("current_signer_provenance","Organization Key Custodian",["key_generation_attestation", "key_identifier_and_algorithm", "custody_location_and_access_roster"]),
 ("current_policy_pin_provenance","Trust Policy Approver",["current_trust_manifest_exact_bytes", "current_pin_approval_receipt"]),
 ("successor_signer_provenance","Organization Key Custodian",["successor_key_generation_attestation", "successor_public_key_fingerprint", "validity_interval"]),
 ("rotation_approval_and_pin","Independent Pin Witness",["reviewed_rollover_packet", "signed_rotation_pin_approval_receipt", "independent_pin_witness_record"]),
 ("revocation_and_validity_review","Trust Policy Approver",["old_key_revocation_record", "successor_allowed_artifact_scope", "expiry_and_overlap_review"]),
 ("recovery_recipient_coverage","Audit Recovery Custodian",["recipient_public_key_fingerprints", "encrypted_package_recipient_coverage", "successful_restore_drill_receipt"]),
]

def _schema():
 data=decode_unique_json(SCHEMA.read_text(encoding="utf-8")); Draft202012Validator.check_schema(data); return data

def create_handoff(handoff_id:str)->dict:
 controls=[{"control_id":cid,"responsible_role":role,"required_evidence":items,"evidence_status":"missing","evidence_reference":None,"evidence_sha256":None} for cid,role,items in CONTROLS]
 handoff={"schema":"aetherstack.operator-key-custody-readiness-handoff/1","handoff_id":handoff_id,"created_at":datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),"controls":controls,"production_key_custody_ready":False,"production_access_granted":False,"authorization_changed":False}
 Draft202012Validator(_schema()).validate(handoff); return handoff

def _safe_ref(value:str)->str:
 p=PurePosixPath(value)
 if not value or p.is_absolute() or ".." in p.parts or "\\" in value or "." in p.parts: raise ValueError("evidence_reference_must_be_safe_relative_path")
 return value

def verify_handoff(path:Path,evidence_root:Path)->dict:
 raw=read_file(path,MAX_BYTES); handoff=decode_unique_json(raw.decode("utf-8")); Draft202012Validator(_schema()).validate(handoff)
 controls=handoff["controls"]
 ids=[c["control_id"] for c in controls]
 if len(set(ids))!=len(ids) or set(ids)!={row[0] for row in CONTROLS}: raise ValueError("handoff_controls_must_cover_each_required_control_once")
 expected={control_id:(role,evidence) for control_id,role,evidence in CONTROLS}
 for control in controls:
  role,evidence=expected[control["control_id"]]
  if control["responsible_role"]!=role or control["required_evidence"]!=evidence:
   raise ValueError("handoff_control_role_or_evidence_requirements_changed:"+control["control_id"])
 root=evidence_root.resolve(strict=True); results=[]
 for control in controls:
  status=control["evidence_status"]; ref=control["evidence_reference"]; expected=control["evidence_sha256"]
  if status=="missing":
   if ref is not None or expected is not None: raise ValueError("missing_evidence_must_not_claim_reference_or_digest")
   results.append({"control_id":control["control_id"],"status":"missing","digest_matches":False}); continue
  if not ref or not expected: raise ValueError("provided_evidence_requires_reference_and_sha256")
  relative=_safe_ref(ref); candidate=root.joinpath(*PurePosixPath(relative).parts)
  try: candidate.resolve(strict=True).relative_to(root)
  except (OSError,ValueError): raise ValueError("evidence_reference_outside_root_or_missing") from None
  observed,size,_=hash_file_no_follow(candidate,max_bytes=MAX_EVIDENCE_BYTES,collect_bytes=False)
  if observed!=expected: raise ValueError("handoff_evidence_digest_mismatch:"+control["control_id"])
  results.append({"control_id":control["control_id"],"status":"provided_digest_matched","digest_matches":True,"size_bytes":size})
 complete=all(item["digest_matches"] for item in results) and all(c["evidence_status"]=="provided" for c in controls)
 return {"valid_handoff":True,"handoff_id":handoff["handoff_id"],"controls":results,"evidence_inventory_complete":complete,"evidence_claims_authenticated":False,"production_key_custody_ready":False,"production_access_granted":False,"authorization_changed":False}
