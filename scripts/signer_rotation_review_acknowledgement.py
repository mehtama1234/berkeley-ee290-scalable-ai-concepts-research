"""Create and sign a reviewer acknowledgement for an exact lifecycle snapshot."""
from __future__ import annotations
import base64, hashlib, json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from jsonschema import Draft202012Validator
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from scripts.decision_review_registry_checkpoint import read_file, canonical_digest, MAX_KEY_BYTES, MAX_BYTES
from scripts.signer_rotation_lifecycle_artifact import verify_snapshot
from services.common.strict_json import decode_unique_json

ROOT=Path(__file__).resolve().parents[1]
ACK_SCHEMA=ROOT/"vision/schemas/signer-rotation-review-acknowledgement-v1.schema.json"
SIGNATURE_SCHEMA=ROOT/"vision/schemas/external-governance-receipt-signature-v1.schema.json"
KIND="signer_rotation_review_acknowledgement"
MAX_VALIDITY_SECONDS=90*24*60*60

def _schema(path):
 value=decode_unique_json(path.read_text(encoding="utf-8")); Draft202012Validator.check_schema(value); return value

def create_acknowledgement(snapshot_path:Path,receipt_id:str,approver_id:str,disposition:str,rationale:str,trust_manifest_sha256:str,
                            *,expires_at:str|None=None,decision:str="accept",sequence:int=1,
                            supersedes_receipt_sha256:str|None=None,now:datetime|None=None)->dict:
 snapshot=verify_snapshot(snapshot_path)
 instant=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
 expiry=datetime.fromisoformat(expires_at.replace("Z","+00:00")) if expires_at else instant+timedelta(days=30)
 if expiry.tzinfo is None or expiry<=instant or (expiry-instant).total_seconds()>MAX_VALIDITY_SECONDS:
  raise ValueError("review_acknowledgement_expiry_must_be_within_90_days")
 if decision not in {"accept","revoke"}: raise ValueError("review_acknowledgement_decision_invalid")
 if type(sequence) is not int or sequence<1 or ((sequence==1)!=(supersedes_receipt_sha256 is None)):
  raise ValueError("review_acknowledgement_sequence_supersession_invalid")
 value={"schema":"aetherstack.signer-rotation-review-acknowledgement/1","receipt_id":receipt_id,
        "approver_id":approver_id,"reviewed_at":instant.isoformat().replace("+00:00","Z"),
        "expires_at":expiry.astimezone(timezone.utc).isoformat().replace("+00:00","Z"),
        "sequence":sequence,"supersedes_receipt_sha256":supersedes_receipt_sha256,"decision":decision,
        "disposition":disposition,"rationale":rationale,"snapshot_sha256":snapshot["snapshot_sha256"],
        "previous_snapshot_sha256":snapshot["previous_snapshot_sha256"],"trust_manifest_sha256":trust_manifest_sha256}
 value["receipt_sha256"]=canonical_digest(value)
 Draft202012Validator(_schema(ACK_SCHEMA)).validate(value)
 return value

def sign_acknowledgement(receipt_path:Path,private_key_path:Path)->dict:
 receipt=decode_unique_json(read_file(receipt_path,MAX_BYTES).decode("utf-8"))
 Draft202012Validator(_schema(ACK_SCHEMA)).validate(receipt)
 if canonical_digest({key:value for key,value in receipt.items() if key!="receipt_sha256"})!=receipt["receipt_sha256"]:
  raise ValueError("review_acknowledgement_digest_mismatch")
 key=serialization.load_pem_private_key(read_file(private_key_path,MAX_KEY_BYTES),password=None)
 if not isinstance(key,Ed25519PrivateKey): raise ValueError("review_acknowledgement_requires_ed25519_private_key")
 public_der=key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
 key_id=hashlib.sha256(public_der).hexdigest()
 message=f"aetherstack-external-governance-receipt-v1\0{KIND}\0{receipt['receipt_sha256']}".encode()
 envelope={"schema":"aetherstack.external-governance-receipt-signature/1","algorithm":"Ed25519",
           "artifact_kind":KIND,"artifact_sha256":receipt["receipt_sha256"],"key_id":key_id,
           "signature_base64":base64.b64encode(key.sign(message)).decode()}
 Draft202012Validator(_schema(SIGNATURE_SCHEMA)).validate(envelope)
 return envelope
