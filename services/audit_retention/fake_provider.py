"""Deterministic in-memory fake for adapter contract tests only."""
from __future__ import annotations
import json
from services.audit_retention.provider_adapter import MAX_RECEIPT_BYTES, MAX_CHECKPOINT_BYTES, ProviderAdapterError

class SyntheticRetentionProvider:
    synthetic_evidence=True
    adapter_version="synthetic-retention-provider/1"
    def __init__(self,provider_id:str,external_receipt_id:str,object_identity:str,receipt:dict,checkpoint_bytes:bytes,
                 *,lookup_error:str|None=None,readback_error:str|None=None):
        self._provider_id=provider_id; self._receipt_id=external_receipt_id
        self._object_identity=object_identity
        self._receipt=json.dumps(receipt,sort_keys=True,separators=(",",":")).encode()
        self._checkpoint=checkpoint_bytes; self.lookup_count=0; self.readback_count=0
        self.lookup_attempts=0; self.readback_attempts=0; self.lookup_ids=[]; self.object_ids=[]
        self.lookup_error=lookup_error; self.readback_error=readback_error
        if lookup_error is not None and lookup_error not in {"unauthorized","forbidden","not_found","rate_limited","server_error","timeout"}: raise ValueError("synthetic_fixture_error_code_invalid")
        if readback_error is not None and readback_error not in {"unauthorized","forbidden","not_found","rate_limited","server_error","timeout"}: raise ValueError("synthetic_fixture_error_code_invalid")
        if len(self._receipt)>MAX_RECEIPT_BYTES or len(checkpoint_bytes)>MAX_CHECKPOINT_BYTES: raise ValueError("synthetic_fixture_size_invalid")
    @property
    def provider_id(self): return self._provider_id
    def lookup_receipt(self,external_receipt_id:str)->bytes:
        self.lookup_attempts+=1; self.lookup_ids.append(external_receipt_id)
        if self.lookup_error: raise ProviderAdapterError(self.lookup_error)
        if external_receipt_id!=self._receipt_id: raise ProviderAdapterError("not_found")
        self.lookup_count+=1; return self._receipt
    def retrieve_checkpoint(self,object_identity:str)->bytes:
        self.readback_attempts+=1; self.object_ids.append(object_identity)
        if self.readback_error: raise ProviderAdapterError(self.readback_error)
        if object_identity!=self._object_identity: raise ProviderAdapterError("not_found")
        self.readback_count+=1; return self._checkpoint
