"""Strict, source-pinned records describing what a runner says it executed."""
from __future__ import annotations

import base64
import hashlib
import json
from typing import Literal

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import BaseModel, ConfigDict, Field, model_validator

OBSERVATION_SIGNATURE_DOMAIN = b"aetherstack-execution-observations-v2\0"


class ObservationSignature(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_: Literal["aetherstack.execution-observations-signature/1"] = Field(alias="schema")
    algorithm: Literal["Ed25519"]
    key_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    signature_base64: str = Field(min_length=1, max_length=256)


class TaskRuntimeEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_: Literal["aetherstack.task-runtime-evidence/2"] = Field(alias="schema")
    run_id: str = Field(min_length=1, max_length=200)
    task_id: str = Field(min_length=1, max_length=200)
    task_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    environment_snapshot_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    model_toolchain_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class TaskExecutionObservation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    task_id: str = Field(min_length=1, max_length=200)
    task_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    environment_snapshot_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    model_toolchain_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    runtime_evidence_reference: str = Field(min_length=1, max_length=2000)
    runtime_evidence_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ExecutorCustodyProof(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_: Literal["aetherstack.executor-key-custody-proof/1"] = Field(alias="schema")
    custody_receipt_reference: str = Field(min_length=1, max_length=2000)
    custody_receipt_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    custody_signature_reference: str = Field(min_length=1, max_length=2000)
    custody_signature_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    custody_signer_public_key_reference: str = Field(min_length=1, max_length=2000)
    custody_signer_public_key_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    executor_public_key_reference: str = Field(min_length=1, max_length=2000)
    executor_public_key_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    trust_manifest_reference: str = Field(min_length=1, max_length=2000)
    trust_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ExecutionObservationManifest(BaseModel):
    """A runner observation manifest that may carry a detached-style signature."""
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_: Literal["aetherstack.execution-observations/2"] = Field(alias="schema")
    run_id: str = Field(min_length=1, max_length=200)
    trial_input_manifest_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    execution_context_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    observations: list[TaskExecutionObservation] = Field(min_length=1, max_length=50_000)
    signature: ObservationSignature | None = None

    @model_validator(mode="after")
    def unique_task_observations(self):
        task_ids = [item.task_id for item in self.observations]
        if len(set(task_ids)) != len(task_ids):
            raise ValueError("execution observations must be unique by task ID")
        environments = {item.environment_snapshot_sha256 for item in self.observations}
        toolchains = {item.model_toolchain_manifest_sha256 for item in self.observations}
        if len(environments) != 1 or len(toolchains) != 1:
            raise ValueError("one execution observation manifest must use one environment and toolchain pin")
        return self


def canonical_observation_bytes(value: ExecutionObservationManifest) -> bytes:
    payload = value.model_dump(mode="json", by_alias=True, exclude={"signature"})
    return (json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def verify_observation_signature(
    value: ExecutionObservationManifest, public_key_pem: bytes, expected_pem_sha256: str,
) -> str:
    """Verify signature and the PEM key hash pinned in the trial toolchain manifest."""
    if hashlib.sha256(public_key_pem).hexdigest() != expected_pem_sha256:
        raise ValueError("executor public key differs from the preregistered pin")
    try:
        public_key = serialization.load_pem_public_key(public_key_pem)
    except (TypeError, ValueError):
        raise ValueError("executor public key is not valid PEM") from None
    if not isinstance(public_key, Ed25519PublicKey):
        raise ValueError("executor public key must use Ed25519")
    signer_id = hashlib.sha256(public_key.public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )).hexdigest()
    signature = value.signature
    if signature is None:
        raise ValueError("execution observation signature is missing")
    if signature.key_id != signer_id:
        raise ValueError("execution observation signer ID differs from the pinned key")
    try:
        signature_bytes = base64.b64decode(signature.signature_base64, validate=True)
        public_key.verify(
            signature_bytes,
            OBSERVATION_SIGNATURE_DOMAIN + canonical_observation_bytes(value),
        )
    except (InvalidSignature, ValueError):
        raise ValueError("execution observation signature is invalid") from None
    return signer_id
