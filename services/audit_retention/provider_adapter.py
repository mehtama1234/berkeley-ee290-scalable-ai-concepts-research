"""Provider-neutral, read-only audit-retention adapter boundary.

The normalized observation validates mechanics and source binding only. Each real
adapter must separately verify its provider's authenticated transport and native
receipt signature. This contract cannot promote those claims into a production gate.
"""
from __future__ import annotations
from datetime import datetime, timezone
from pathlib import Path
from typing import Protocol
import base64, hashlib, json
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from jsonschema import Draft202012Validator
from services.common.strict_json import decode_unique_json
from scripts.decision_review_registry_checkpoint import read_file, canonical_digest, MAX_BYTES, MAX_KEY_BYTES
from scripts.signer_rotation_controller import verify_ledger_checkpoint_bytes
from scripts.decision_feedback_audit_anchor import verify_anchor

ROOT=Path(__file__).resolve().parents[2]
OBSERVATION_SCHEMA=ROOT/"vision/schemas/external-audit-provider-readback-observation-v1.schema.json"
MAX_RECEIPT_BYTES=1024*1024
MAX_CHECKPOINT_BYTES=16*1024*1024
MAX_OBSERVATION_AGE_SECONDS=300
RECEIPT_DOMAIN=b"aetherstack-external-audit-provider-retention-receipt-v1\0"
PROVIDER_ERROR_CODES={"unauthorized","forbidden","not_found","rate_limited","server_error","timeout"}

class ProviderAdapterError(Exception):
    """Sanitized failure category; never include provider response bodies or credentials."""
    def __init__(self,code:str):
        if code not in PROVIDER_ERROR_CODES: raise ValueError("provider_adapter_error_code_invalid")
        self.code=code
        super().__init__(code)

class ReadOnlyAuditRetentionProvider(Protocol):
    """Implement authenticated read-only receipt lookup and exact object readback.

    Map provider responses to ProviderAdapterError categories and never put response
    bodies, authorization data, or raw exception text in exception messages.
    """
    @property
    def provider_id(self)->str: ...
    @property
    def synthetic_evidence(self)->bool: ...
    def lookup_receipt(self,external_receipt_id:str)->bytes: ...
    def retrieve_checkpoint(self,object_identity:str)->bytes: ...

def _timestamp(value:str,name:str)->datetime:
    try: parsed=datetime.fromisoformat(value.replace("Z","+00:00"))
    except (AttributeError,ValueError): raise ValueError("provider_observation_"+name+"_invalid") from None
    if parsed.utcoffset() is None: raise ValueError("provider_observation_"+name+"_timezone_required")
    return parsed.astimezone(timezone.utc)

def _adapter_read(stage:str,operation):
    try: return operation()
    except ProviderAdapterError as exc: raise ValueError("provider_"+stage+"_"+exc.code) from None
    except Exception: raise ValueError("provider_"+stage+"_failed") from None

def verify_provider_retention_receipt(receipt_raw:bytes,public_key_path:Path,expected_public_key_sha256:str)->tuple[dict,str]:
    if not isinstance(receipt_raw,bytes) or len(receipt_raw)>MAX_RECEIPT_BYTES: raise ValueError("provider_receipt_size_invalid")
    observation=decode_unique_json(receipt_raw.decode("utf-8"))
    schema=decode_unique_json(OBSERVATION_SCHEMA.read_text(encoding="utf-8")); Draft202012Validator(schema).validate(observation)
    observed_digest=canonical_digest({k:v for k,v in observation.items() if k not in {"receipt_sha256","signature"}})
    if observed_digest!=observation["receipt_sha256"]: raise ValueError("provider_receipt_digest_mismatch")
    public_raw=read_file(public_key_path,MAX_KEY_BYTES)
    if hashlib.sha256(public_raw).hexdigest()!=expected_public_key_sha256: raise ValueError("provider_receipt_public_key_pin_mismatch")
    public=serialization.load_pem_public_key(public_raw)
    if not isinstance(public,Ed25519PublicKey): raise ValueError("provider_receipt_requires_ed25519_public_key")
    der=public.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id=hashlib.sha256(der).hexdigest()
    if key_id!=observation["signature"]["key_id"]: raise ValueError("provider_receipt_signer_key_id_mismatch")
    try: public.verify(base64.b64decode(observation["signature"]["signature_base64"],validate=True),RECEIPT_DOMAIN+observed_digest.encode())
    except (InvalidSignature,ValueError): raise ValueError("provider_receipt_signature_invalid") from None
    return observation,key_id

def read_only_observation(intake:dict,provider:ReadOnlyAuditRetentionProvider,checkpoint_path:Path,ledger_path:Path,
        checkpoint_public_key_path:Path,checkpoint_public_key_sha256:str,provider_receipt_public_key_path:Path,
        *,now:datetime|None=None)->dict:
    """Verify a signed ledger checkpoint, then bind exact provider readback bytes to it."""
    checkpoint_bytes=read_file(checkpoint_path,min(MAX_CHECKPOINT_BYTES,MAX_BYTES))
    checkpoint_verification=verify_ledger_checkpoint_bytes(checkpoint_bytes,ledger_path,checkpoint_public_key_path,checkpoint_public_key_sha256)
    if checkpoint_verification.get("valid_checkpoint") is not True: raise ValueError("audit_checkpoint_not_verified")
    if not isinstance(intake,dict) or intake.get("status")!="operator_reviewed": raise ValueError("provider_intake_not_operator_reviewed")
    from scripts.check_external_audit_provider_intake import evaluate_intake
    intake_report=evaluate_intake(json.dumps(intake).encode())
    if not intake_report["intake_complete"]: raise ValueError("provider_intake_not_preflight_complete")
    selected=intake.get("provider",{}).get("provider_id")
    if provider.provider_id!=selected: raise ValueError("adapter_provider_does_not_match_intake")
    contract=intake.get("retention",{}); receipt_id=contract.get("external_receipt_id")
    receipt_contract=intake.get("receipt_contract",{})
    if receipt_contract.get("signature_algorithm")!="Ed25519": raise ValueError("provider_receipt_signature_algorithm_not_supported")
    provider_key_pin=receipt_contract.get("signer_key_sha256")
    if not isinstance(provider_key_pin,str) or len(provider_key_pin)!=64: raise ValueError("provider_receipt_signer_key_pin_missing")
    retrieval=intake.get("retrieval",{}); object_identity=retrieval.get("object_identity_reference")
    if not receipt_id or not object_identity: raise ValueError("provider_intake_receipt_or_object_missing")
    receipt_raw=_adapter_read("lookup",lambda:provider.lookup_receipt(receipt_id))
    if not isinstance(receipt_raw,bytes) or len(receipt_raw)>MAX_RECEIPT_BYTES: raise ValueError("provider_receipt_size_invalid")
    observation,provider_signer_key_id=verify_provider_retention_receipt(receipt_raw,provider_receipt_public_key_path,provider_key_pin)
    expected_artifact_sha=hashlib.sha256(checkpoint_bytes).hexdigest()
    try: checkpoint=decode_unique_json(checkpoint_bytes.decode("utf-8"))
    except Exception: raise ValueError("audit_checkpoint_json_invalid") from None
    if not isinstance(checkpoint,dict) or not isinstance(checkpoint.get("checkpoint_sha256"),str): raise ValueError("audit_checkpoint_digest_missing")
    if (observation["provider_id"]!=selected or observation["external_receipt_id"]!=receipt_id
            or observation["object_identity"]!=object_identity
            or observation["checkpoint_sha256"]!=checkpoint["checkpoint_sha256"]
            or observation["stored_artifact_sha256"]!=expected_artifact_sha):
        raise ValueError("provider_observation_source_binding_mismatch")
    retrieved=_adapter_read("readback",lambda:provider.retrieve_checkpoint(object_identity))
    if not isinstance(retrieved,bytes) or len(retrieved)>MAX_CHECKPOINT_BYTES: raise ValueError("provider_readback_size_invalid")
    if retrieved!=checkpoint_bytes: raise ValueError("provider_readback_bytes_mismatch")
    instant=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    observed=_timestamp(observation["observed_at"],"observed_at"); retained_until=_timestamp(observation["retention_until"],"retention_until")
    if observed>instant or (instant-observed).total_seconds()>MAX_OBSERVATION_AGE_SECONDS or retained_until<=instant:
        raise ValueError("provider_observation_stale_or_expired")
    minimum_days=contract.get("minimum_days")
    if type(minimum_days) is not int or minimum_days<=0 or (retained_until-instant).total_seconds()<minimum_days*86400:
        raise ValueError("provider_observation_retention_window_below_intake_minimum")
    return {"observation_complete":True,"provider_id_claim":selected,"external_receipt_id":receipt_id,
      "checkpoint_sha256":checkpoint["checkpoint_sha256"],"checkpoint_artifact_sha256":expected_artifact_sha,
      "readback_bytes_match":True,"retention_until":observation["retention_until"],
      "checkpoint_signature_verified":True,"checkpoint_history_prefix_verified":True,
      "checkpoint_signer_key_id":checkpoint_verification["checkpoint_signer_key_id"],
      "provider_receipt_sha256":observation["receipt_sha256"],"provider_signer_key_id":provider_signer_key_id,
      "adapter_claims_synthetic_evidence":bool(provider.synthetic_evidence),
      "retention_window_current":True,"provider_receipt_signature_verified":True,
      "provider_transport_identity_verified":False,"provider_identity_independently_verified":False,
      "external_retention_verified":False,"audit_retention_gate_satisfied":False,
      "production_access_granted":False,"deployment_triggered":False}

def read_only_feedback_anchor_observation(intake:dict,provider:ReadOnlyAuditRetentionProvider,anchor_path:Path,
        custodian_public_key_path:Path,custodian_public_key_sha256:str,expected_latest_anchor_sha256:str,
        provider_receipt_public_key_path:Path,*,previous_anchor_path:Path|None=None,
        key_transition_path:Path|None=None,transition_key_inputs:dict|None=None,now:datetime|None=None)->dict:
    """Verify a feedback anchor before authenticated-provider receipt/readback calls."""
    anchor_bytes=read_file(anchor_path,MAX_CHECKPOINT_BYTES)
    try: anchor=decode_unique_json(anchor_bytes.decode("utf-8"))
    except Exception: raise ValueError("feedback_anchor_json_invalid") from None
    if not isinstance(anchor,dict): raise ValueError("feedback_anchor_json_invalid")
    previous=None
    if previous_anchor_path is not None:
        try: previous=decode_unique_json(read_file(previous_anchor_path,MAX_CHECKPOINT_BYTES).decode("utf-8"))
        except Exception: raise ValueError("feedback_anchor_previous_json_invalid") from None
        if not isinstance(previous,dict): raise ValueError("feedback_anchor_previous_json_invalid")
    transition=None
    if key_transition_path is not None:
        try: transition=decode_unique_json(read_file(key_transition_path,MAX_RECEIPT_BYTES).decode("utf-8"))
        except Exception: raise ValueError("feedback_anchor_transition_json_invalid") from None
        if not isinstance(transition,dict): raise ValueError("feedback_anchor_transition_json_invalid")
    verification=verify_anchor(anchor,custodian_public_key_path,custodian_public_key_sha256,
        previous_anchor=previous,expected_anchor_sha256=expected_latest_anchor_sha256,
        key_transition=transition,transition_key_inputs=transition_key_inputs)
    if not isinstance(intake,dict) or intake.get("status")!="operator_reviewed":
        raise ValueError("provider_intake_not_operator_reviewed")
    from scripts.check_external_audit_provider_intake import evaluate_intake
    if not evaluate_intake(json.dumps(intake).encode())["intake_complete"]:
        raise ValueError("provider_intake_not_preflight_complete")
    selected=intake.get("provider",{}).get("provider_id")
    if provider.provider_id!=selected: raise ValueError("adapter_provider_does_not_match_intake")
    contract=intake.get("retention",{}); receipt_id=contract.get("external_receipt_id")
    receipt_contract=intake.get("receipt_contract",{})
    if receipt_contract.get("signature_algorithm")!="Ed25519": raise ValueError("provider_receipt_signature_algorithm_not_supported")
    provider_key_pin=receipt_contract.get("signer_key_sha256")
    if not isinstance(provider_key_pin,str) or len(provider_key_pin)!=64: raise ValueError("provider_receipt_signer_key_pin_missing")
    object_identity=intake.get("retrieval",{}).get("object_identity_reference")
    if not receipt_id or not object_identity: raise ValueError("provider_intake_receipt_or_object_missing")
    receipt_raw=_adapter_read("lookup",lambda:provider.lookup_receipt(receipt_id))
    if not isinstance(receipt_raw,bytes) or len(receipt_raw)>MAX_RECEIPT_BYTES: raise ValueError("provider_receipt_size_invalid")
    observation,provider_key_id=verify_provider_retention_receipt(receipt_raw,provider_receipt_public_key_path,provider_key_pin)
    artifact_sha=hashlib.sha256(anchor_bytes).hexdigest()
    if (observation["provider_id"]!=selected or observation["external_receipt_id"]!=receipt_id
            or observation["object_identity"]!=object_identity
            or observation["checkpoint_sha256"]!=anchor["anchor_sha256"]
            or observation["stored_artifact_sha256"]!=artifact_sha):
        raise ValueError("provider_observation_feedback_anchor_binding_mismatch")
    retrieved=_adapter_read("readback",lambda:provider.retrieve_checkpoint(object_identity))
    if not isinstance(retrieved,bytes) or len(retrieved)>MAX_CHECKPOINT_BYTES: raise ValueError("provider_readback_size_invalid")
    if retrieved!=anchor_bytes: raise ValueError("provider_readback_bytes_mismatch")
    instant=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    observed=_timestamp(observation["observed_at"],"observed_at")
    retained_until=_timestamp(observation["retention_until"],"retention_until")
    if observed>instant or (instant-observed).total_seconds()>MAX_OBSERVATION_AGE_SECONDS or retained_until<=instant:
        raise ValueError("provider_observation_stale_or_expired")
    minimum_days=contract.get("minimum_days")
    if type(minimum_days) is not int or minimum_days<=0 or (retained_until-instant).total_seconds()<minimum_days*86400:
        raise ValueError("provider_observation_retention_window_below_intake_minimum")
    return {"observation_complete":True,"feedback_audit_anchor_verified":True,
      "anchor_sha256":anchor["anchor_sha256"],"anchor_artifact_sha256":artifact_sha,
      "anchor_sequence":anchor["sequence"],"anchor_history_continuity_checked":verification["history_continuity_checked"],
      "anchor_key_transition_verified":verification["key_transition_verified"],
      "provider_id_claim":selected,"external_receipt_id":receipt_id,"readback_bytes_match":True,
      "retention_until":observation["retention_until"],"provider_receipt_sha256":observation["receipt_sha256"],
      "provider_signer_key_id":provider_key_id,"adapter_claims_synthetic_evidence":bool(provider.synthetic_evidence),
      "provider_receipt_signature_verified":True,"provider_transport_identity_verified":False,
      "provider_identity_independently_verified":False,"external_retention_verified":False,
      "audit_retention_gate_satisfied":False,"production_access_granted":False,"deployment_triggered":False}

def read_only_audit_export_observation(intake:dict,provider:ReadOnlyAuditRetentionProvider,audit_export_path:Path,
        checkpoint_public_key_path:Path,checkpoint_public_key_sha256:str,provider_receipt_public_key_path:Path,
        *,now:datetime|None=None)->dict:
    """Verify and read back one signed audit-log export before accepting retention claims."""
    from services.audit_retention.provider_adapter_checkpoint import MAX_EXPORT_BYTES, verify_provider_adapter_audit_export_bytes
    export_raw=read_file(audit_export_path,MAX_EXPORT_BYTES)
    verified=verify_provider_adapter_audit_export_bytes(export_raw,checkpoint_public_key_path,checkpoint_public_key_sha256)
    checkpoint=verified["checkpoint"]
    if not isinstance(intake,dict) or intake.get("status")!="operator_reviewed": raise ValueError("provider_intake_not_operator_reviewed")
    from scripts.check_external_audit_provider_intake import evaluate_intake
    if not evaluate_intake(json.dumps(intake).encode())["intake_complete"]: raise ValueError("provider_intake_not_preflight_complete")
    selected=intake.get("provider",{}).get("provider_id")
    if provider.provider_id!=selected: raise ValueError("adapter_provider_does_not_match_intake")
    retention=intake.get("retention",{}); receipt_id=retention.get("external_receipt_id")
    receipt_contract=intake.get("receipt_contract",{})
    if receipt_contract.get("signature_algorithm")!="Ed25519": raise ValueError("provider_receipt_signature_algorithm_not_supported")
    provider_key_pin=receipt_contract.get("signer_key_sha256")
    if not isinstance(provider_key_pin,str) or len(provider_key_pin)!=64: raise ValueError("provider_receipt_signer_key_pin_missing")
    object_identity=intake.get("retrieval",{}).get("object_identity_reference")
    if not receipt_id or not object_identity: raise ValueError("provider_intake_receipt_or_object_missing")
    receipt_raw=_adapter_read("lookup",lambda:provider.lookup_receipt(receipt_id))
    if not isinstance(receipt_raw,bytes) or len(receipt_raw)>MAX_RECEIPT_BYTES: raise ValueError("provider_receipt_size_invalid")
    observation,provider_key_id=verify_provider_retention_receipt(receipt_raw,provider_receipt_public_key_path,provider_key_pin)
    export_sha=hashlib.sha256(export_raw).hexdigest()
    if (observation["provider_id"]!=selected or observation["external_receipt_id"]!=receipt_id
            or observation["object_identity"]!=object_identity
            or observation["checkpoint_sha256"]!=checkpoint["checkpoint_sha256"]
            or observation["stored_artifact_sha256"]!=export_sha):
        raise ValueError("provider_observation_source_binding_mismatch")
    retrieved=_adapter_read("readback",lambda:provider.retrieve_checkpoint(object_identity))
    if not isinstance(retrieved,bytes) or len(retrieved)>MAX_EXPORT_BYTES: raise ValueError("provider_readback_size_invalid")
    if retrieved!=export_raw: raise ValueError("provider_readback_bytes_mismatch")
    instant=(now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    observed=_timestamp(observation["observed_at"],"observed_at"); retained_until=_timestamp(observation["retention_until"],"retention_until")
    if observed>instant or (instant-observed).total_seconds()>MAX_OBSERVATION_AGE_SECONDS or retained_until<=instant:
        raise ValueError("provider_observation_stale_or_expired")
    minimum_days=retention.get("minimum_days")
    if type(minimum_days) is not int or minimum_days<=0 or (retained_until-instant).total_seconds()<minimum_days*86400:
        raise ValueError("provider_observation_retention_window_below_intake_minimum")
    return {"observation_complete":True,"provider_id_claim":selected,"external_receipt_id":receipt_id,
      "checkpoint_sha256":checkpoint["checkpoint_sha256"],"checkpoint_artifact_sha256":verified["checkpoint_artifact_sha256"],
      "provider_audit_export_sha256":export_sha,"provider_audit_event_log_sha256":checkpoint["event_log_sha256"],
      "provider_audit_event_count":checkpoint["event_count"],"stored_artifact_sha256":export_sha,
      "provider_audit_export_verified":True,
      "readback_bytes_match":True,"retention_until":observation["retention_until"],
      "checkpoint_signature_verified":True,"checkpoint_history_prefix_verified":True,
      "checkpoint_signer_key_id":verified["checkpoint_signer_key_id"],
      "provider_receipt_sha256":observation["receipt_sha256"],"provider_signer_key_id":provider_key_id,
      "adapter_claims_synthetic_evidence":bool(provider.synthetic_evidence),"retention_window_current":True,
      "provider_receipt_signature_verified":True,"provider_transport_identity_verified":False,
      "provider_identity_independently_verified":False,"external_retention_verified":False,
      "audit_retention_gate_satisfied":False,"production_access_granted":False,"deployment_triggered":False}
