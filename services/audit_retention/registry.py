"""Disabled-by-default registration seam for reviewed provider adapters.

Registration pins the exact acceptance checklist and matching provider intake.
It is a local runtime guard only: it does not prove provider identity, native API
behavior, retention, or production authorization.
"""
from __future__ import annotations
import hashlib, re
from datetime import datetime
from pathlib import Path
from typing import Any
from scripts.decision_review_registry_checkpoint import read_file, MAX_BYTES
from services.common.strict_json import decode_unique_json
from services.audit_retention.provider_adapter import (ReadOnlyAuditRetentionProvider, read_only_observation,
    read_only_feedback_anchor_observation)
from services.audit_retention.provider_adapter_audit_log import append_provider_adapter_audit_event

SHA256=re.compile(r"^[0-9a-f]{64}$")

class ProviderAdapterRegistry:
    def __init__(self, *, enabled:bool=False, acceptance_sha256:str|None=None,audit_log_path:Path|None=None,
                 actor_id:str|None=None,configuration_id:str|None=None):
        if type(enabled) is not bool: raise ValueError("provider_registry_enabled_flag_invalid")
        if acceptance_sha256 is not None and (not isinstance(acceptance_sha256,str) or not SHA256.fullmatch(acceptance_sha256)):
            raise ValueError("provider_registry_acceptance_pin_invalid")
        self._enabled=enabled
        self._acceptance_pin=acceptance_sha256
        if enabled and (audit_log_path is None or not isinstance(actor_id,str) or not actor_id.strip()
                or not isinstance(configuration_id,str) or not configuration_id.strip()):
            raise ValueError("provider_registry_audit_configuration_required")
        if actor_id is not None and (not isinstance(actor_id,str) or not actor_id.strip() or len(actor_id)>200):
            raise ValueError("provider_registry_actor_id_invalid")
        if configuration_id is not None and (not isinstance(configuration_id,str) or not configuration_id.strip() or len(configuration_id)>200):
            raise ValueError("provider_registry_configuration_id_invalid")
        self._audit_log_path=Path(audit_log_path) if audit_log_path is not None else None
        self._actor_id=actor_id; self._configuration_id=configuration_id
        self._adapters:dict[str,dict[str,Any]]={}

    @property
    def enabled(self)->bool: return self._enabled

    @property
    def acceptance_sha256(self)->str|None: return self._acceptance_pin

    def has_provider(self,provider_id:str)->bool: return provider_id in self._adapters

    def verify_provider_receipt_public_key(self,provider_id:str,path:Path)->None:
        registration=self._adapters.get(provider_id)
        if registration is None: raise ValueError("provider_adapter_not_registered")
        _,intake_raw,_,intake=self._verified_contract(registration["acceptance_path"],registration["intake_path"])
        if hashlib.sha256(intake_raw).hexdigest()!=registration["intake_sha256"]:
            raise ValueError("provider_adapter_intake_changed_after_registration")
        pin=intake.get("receipt_contract",{}).get("signer_key_sha256")
        raw=read_file(path,MAX_BYTES)
        if not isinstance(pin,str) or not SHA256.fullmatch(pin) or hashlib.sha256(raw).hexdigest()!=pin:
            raise ValueError("provider_receipt_public_key_pin_mismatch")

    def _verified_contract(self,acceptance_path:Path,intake_path:Path)->tuple[bytes,bytes,dict,dict]:
        if not self._enabled: raise ValueError("provider_adapter_registration_disabled")
        if self._acceptance_pin is None: raise ValueError("provider_adapter_acceptance_pin_required")
        acceptance_raw=read_file(acceptance_path,MAX_BYTES); intake_raw=read_file(intake_path,MAX_BYTES)
        if hashlib.sha256(acceptance_raw).hexdigest()!=self._acceptance_pin:
            raise ValueError("provider_adapter_acceptance_pin_mismatch")
        from scripts.check_external_audit_provider_adapter_acceptance import evaluate_acceptance
        report=evaluate_acceptance(acceptance_raw,intake_raw)
        if report.get("acceptance_checklist_complete") is not True:
            raise ValueError("provider_adapter_acceptance_incomplete")
        acceptance=decode_unique_json(acceptance_raw.decode("utf-8"))
        intake=decode_unique_json(intake_raw.decode("utf-8"))
        return acceptance_raw,intake_raw,acceptance,intake

    def _record(self,action:str,outcome:str,provider_id:str|None,acceptance_sha256:str|None,
                intake_sha256:str|None,adapter_version:str|None,source_artifact_sha256:str|None=None,
                actor_id:str|None=None)->dict:
        if self._audit_log_path is None or self._actor_id is None or self._configuration_id is None:
            raise ValueError("provider_registry_audit_configuration_required")
        actor=actor_id if actor_id is not None else self._actor_id
        if not isinstance(actor,str) or not actor.strip() or len(actor)>200:
            raise ValueError("provider_registry_actor_id_invalid")
        return append_provider_adapter_audit_event(self._audit_log_path,actor_id=actor,
          configuration_id=self._configuration_id,action=action,outcome=outcome,provider_id=provider_id,
          acceptance_sha256=acceptance_sha256,intake_sha256=intake_sha256,adapter_version=adapter_version,
          source_artifact_sha256=source_artifact_sha256)

    def register(self,provider:ReadOnlyAuditRetentionProvider,acceptance_path:Path,intake_path:Path)->dict:
        if not self._enabled: raise ValueError("provider_adapter_registration_disabled")
        provider_id=getattr(provider,"provider_id",None)
        if not isinstance(provider_id,str) or not provider_id.strip() or len(provider_id)>200: provider_id=None
        adapter_version=getattr(provider,"adapter_version",None)
        if not isinstance(adapter_version,str) or not adapter_version.strip() or len(adapter_version)>200: adapter_version=None
        acceptance_digest=self._acceptance_pin; intake_digest=None
        try:
            _,intake_raw,acceptance,intake=self._verified_contract(acceptance_path,intake_path)
            intake_digest=hashlib.sha256(intake_raw).hexdigest()
            if provider_id is None: raise ValueError("provider_adapter_id_missing")
            if provider_id!=acceptance.get("provider_id") or provider_id!=intake.get("provider",{}).get("provider_id"):
                raise ValueError("provider_adapter_id_does_not_match_reviewed_acceptance")
            synthetic=getattr(provider,"synthetic_evidence",None)
            if type(synthetic) is not bool: raise ValueError("provider_adapter_evidence_type_missing")
            if adapter_version is None: raise ValueError("provider_adapter_version_missing")
            if provider_id in self._adapters: raise ValueError("provider_adapter_already_registered")
        except Exception:
            self._record("registration","rejected",provider_id,acceptance_digest,intake_digest,adapter_version)
            raise
        audit=self._record("registration","accepted",provider_id,acceptance_digest,intake_digest,adapter_version)
        self._adapters[provider_id]={"provider":provider,"acceptance_path":acceptance_path,"intake_path":intake_path,
          "intake_sha256":intake_digest,"synthetic":synthetic,"adapter_version":adapter_version}
        return {"adapter_registered":True,"provider_id_claim":provider_id,"adapter_claims_synthetic_evidence":synthetic,
          "provider_adapter_acceptance_sha256":self._acceptance_pin,
          "local_audit_entry_sha256":audit["entry_sha256"],
          "provider_native_identity_verified":False,"external_retention_verified":False,
          "audit_retention_gate_satisfied":False,"production_access_granted":False,"deployment_triggered":False}

    def observe(self,provider_id:str,checkpoint_path:Path,ledger_path:Path,checkpoint_public_key_path:Path,
        checkpoint_public_key_sha256:str,provider_receipt_public_key_path:Path,*,now:datetime|None=None)->dict:
        if not self._enabled: raise ValueError("provider_adapter_registration_disabled")
        registration=self._adapters.get(provider_id)
        accepted_sha=self._acceptance_pin
        intake_sha=registration["intake_sha256"] if registration else None
        version=registration["adapter_version"] if registration else None
        start=self._record("observation_started","started",provider_id,accepted_sha,intake_sha,version)
        try:
            if registration is None: raise ValueError("provider_adapter_not_registered")
            _,intake_raw,_,intake=self._verified_contract(registration["acceptance_path"],registration["intake_path"])
            if hashlib.sha256(intake_raw).hexdigest()!=registration["intake_sha256"]:
                raise ValueError("provider_adapter_intake_changed_after_registration")
            provider=registration["provider"]
            if (getattr(provider,"provider_id",None)!=provider_id
                    or getattr(provider,"synthetic_evidence",None)!=registration["synthetic"]
                    or getattr(provider,"adapter_version",None)!=registration["adapter_version"]):
                raise ValueError("provider_adapter_identity_changed_after_registration")
            report=read_only_observation(intake,provider,checkpoint_path,ledger_path,checkpoint_public_key_path,
              checkpoint_public_key_sha256,provider_receipt_public_key_path,now=now)
        except Exception:
            self._record("observation_failed","failed",provider_id,accepted_sha,intake_sha,version)
            raise
        source_sha=report.get("checkpoint_artifact_sha256",report.get("provider_audit_export_sha256"))
        result=self._record("observation_complete","complete",provider_id,accepted_sha,intake_sha,version,
                            source_artifact_sha256=source_sha)
        return {**report,"adapter_registered":True,"provider_adapter_acceptance_sha256":self._acceptance_pin,
          "local_audit_started_entry_sha256":start["entry_sha256"],"local_audit_result_entry_sha256":result["entry_sha256"],
          "provider_native_identity_verified":False,"external_retention_verified":False,
          "audit_retention_gate_satisfied":False,"production_access_granted":False,"deployment_triggered":False}

    def observe_feedback_anchor(self,provider_id:str,anchor_path:Path,custodian_public_key_path:Path,
        custodian_public_key_sha256:str,expected_latest_anchor_sha256:str,provider_receipt_public_key_path:Path,
        *,previous_anchor_path:Path|None=None,key_transition_path:Path|None=None,
        transition_key_inputs:dict|None=None,actor_id:str|None=None,now:datetime|None=None)->dict:
        """Use the reviewed read-only adapter to check one signed feedback anchor."""
        if not self._enabled: raise ValueError("provider_adapter_registration_disabled")
        registration=self._adapters.get(provider_id)
        accepted_sha=self._acceptance_pin
        intake_sha=registration["intake_sha256"] if registration else None
        version=registration["adapter_version"] if registration else None
        start=self._record("observation_started","started",provider_id,accepted_sha,intake_sha,version,actor_id=actor_id)
        try:
            if registration is None: raise ValueError("provider_adapter_not_registered")
            _,intake_raw,_,intake=self._verified_contract(registration["acceptance_path"],registration["intake_path"])
            if hashlib.sha256(intake_raw).hexdigest()!=registration["intake_sha256"]:
                raise ValueError("provider_adapter_intake_changed_after_registration")
            provider=registration["provider"]
            if (getattr(provider,"provider_id",None)!=provider_id
                    or getattr(provider,"synthetic_evidence",None)!=registration["synthetic"]
                    or getattr(provider,"adapter_version",None)!=registration["adapter_version"]):
                raise ValueError("provider_adapter_identity_changed_after_registration")
            report=read_only_feedback_anchor_observation(intake,provider,anchor_path,
                custodian_public_key_path,custodian_public_key_sha256,expected_latest_anchor_sha256,
                provider_receipt_public_key_path,previous_anchor_path=previous_anchor_path,
                key_transition_path=key_transition_path,transition_key_inputs=transition_key_inputs,now=now)
        except Exception:
            self._record("observation_failed","failed",provider_id,accepted_sha,intake_sha,version,actor_id=actor_id)
            raise
        result=self._record("observation_complete","complete",provider_id,accepted_sha,intake_sha,version,
                            source_artifact_sha256=report["anchor_artifact_sha256"],actor_id=actor_id)
        return {**report,"adapter_registered":True,"provider_adapter_acceptance_sha256":self._acceptance_pin,
          "local_audit_started_entry_sha256":start["entry_sha256"],"local_audit_result_entry_sha256":result["entry_sha256"],
          "provider_native_identity_verified":False,"external_retention_verified":False,
          "audit_retention_gate_satisfied":False,"production_access_granted":False,"deployment_triggered":False}
