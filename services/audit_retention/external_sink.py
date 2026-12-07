"""Fail-closed verifier boundary for an operator-selected audit archive sink.

This verifies a signed write acknowledgement over exact export bytes. It does
not authenticate the sink transport or prove independent durability.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Protocol

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from jsonschema import Draft202012Validator, FormatChecker

from scripts.decision_review_registry_checkpoint import MAX_KEY_BYTES, canonical_digest, read_file
from scripts.safe_artifact import atomic_create_artifact
from services.audit_retention.provider_adapter_checkpoint import (
    MAX_EXPORT_BYTES,
    verify_provider_adapter_audit_export_bytes,
)
from services.common.strict_json import decode_unique_json

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "vision/schemas/external-audit-sink-write-receipt-v1.schema.json"
DOMAIN = b"aetherstack-external-audit-sink-write-receipt-v1\0"
MAX_RECEIPT_BYTES = 64 * 1024
MAX_INTENT_BYTES = 24 * 1024 * 1024
MAX_ACK_AGE = timedelta(minutes=5)
MAX_FUTURE_SKEW = timedelta(seconds=30)
RECEIPT_SCHEMA = "aetherstack.external-audit-sink-write-receipt/1"
INTENT_SCHEMA = "aetherstack.external-audit-sink-write-intent/1"
CHALLENGE = re.compile(r"^[A-Za-z0-9_-]{32,128}$")
_SCHEMA = decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))
Draft202012Validator.check_schema(_SCHEMA)
_VALIDATOR = Draft202012Validator(_SCHEMA, format_checker=FormatChecker())


class ExternalAuditSink(Protocol):
    """Operator supplied adapter. Implementations must write one exact blob."""

    sink_id: str

    def store(self, export_bytes: bytes, write_challenge: str) -> bytes: ...

    def readback(self, object_identity: str) -> bytes: ...


def new_write_challenge() -> str:
    return secrets.token_urlsafe(32)


def _timestamp(value: str, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.utcoffset() is None:
            raise ValueError
        return parsed.astimezone(timezone.utc)
    except (AttributeError, TypeError, ValueError):
        raise ValueError(f"external_audit_sink_{field}_invalid") from None


def _verify_receipt(receipt_raw: bytes, *, sink_id: str, challenge: str,
                    export_sha256: str, checkpoint_sha256: str,
                    receipt_public_key_path: Path, expected_receipt_public_key_sha256: str,
                    now: datetime, minimum_retention: timedelta, allow_stale_ack: bool = False,
                    minimum_acknowledged_at: datetime | None = None) -> dict:
    if not isinstance(receipt_raw, bytes) or len(receipt_raw) > MAX_RECEIPT_BYTES:
        raise ValueError("external_audit_sink_receipt_size_invalid")
    try:
        receipt = decode_unique_json(receipt_raw.decode("utf-8"))
    except Exception:
        raise ValueError("external_audit_sink_receipt_invalid") from None
    if not isinstance(receipt, dict) or list(_VALIDATOR.iter_errors(receipt)):
        raise ValueError("external_audit_sink_receipt_invalid")
    if (receipt["sink_id"] != sink_id or receipt["write_challenge"] != challenge
            or receipt["export_sha256"] != export_sha256
            or receipt["stored_artifact_sha256"] != export_sha256
            or receipt["checkpoint_sha256"] != checkpoint_sha256):
        raise ValueError("external_audit_sink_receipt_binding_mismatch")
    public_raw = read_file(receipt_public_key_path, MAX_KEY_BYTES)
    if hashlib.sha256(public_raw).hexdigest() != expected_receipt_public_key_sha256:
        raise ValueError("external_audit_sink_receipt_key_pin_mismatch")
    public_key = serialization.load_pem_public_key(public_raw)
    if not isinstance(public_key, Ed25519PublicKey):
        raise ValueError("external_audit_sink_receipt_key_algorithm_invalid")
    public_der = public_key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(public_der).hexdigest()
    if receipt["signature"]["key_id"] != key_id:
        raise ValueError("external_audit_sink_receipt_signer_mismatch")
    unsigned = {key: value for key, value in receipt.items() if key != "signature"}
    digest = canonical_digest(unsigned)
    try:
        signature = base64.b64decode(receipt["signature"]["signature_base64"], validate=True)
        public_key.verify(signature, DOMAIN + digest.encode("ascii"))
    except (InvalidSignature, ValueError):
        raise ValueError("external_audit_sink_receipt_signature_invalid") from None
    current = now.astimezone(timezone.utc)
    stored_at = _timestamp(receipt["stored_at"], "stored_at")
    ack_at = _timestamp(receipt["acknowledged_at"], "acknowledged_at")
    retention_until = _timestamp(receipt["retention_until"], "retention_until")
    if (stored_at > ack_at or ack_at > current + MAX_FUTURE_SKEW
            or (not allow_stale_ack and ack_at < current - MAX_ACK_AGE)
            or (minimum_acknowledged_at is not None
                and ack_at < minimum_acknowledged_at.astimezone(timezone.utc) - MAX_FUTURE_SKEW)):
        raise ValueError("external_audit_sink_receipt_time_invalid")
    if retention_until < stored_at + minimum_retention:
        raise ValueError("external_audit_sink_retention_window_insufficient")
    return {"sink_write_receipt_verified": True, "sink_id_claim": sink_id,
        "receipt_id_claim": receipt["receipt_id"], "object_identity_claim": receipt["object_identity"],
        "write_challenge_sha256": hashlib.sha256(challenge.encode()).hexdigest(),
        "export_sha256": export_sha256, "checkpoint_sha256": checkpoint_sha256,
        "receipt_sha256": hashlib.sha256(receipt_raw).hexdigest(),
        "receipt_signature_verified": True, "receipt_key_pin_verified": True,
        "receipt_acknowledgement_fresh_at_verification": ack_at >= current - MAX_ACK_AGE,
        "acknowledged_at": receipt["acknowledged_at"], "retention_until_claim": receipt["retention_until"],
        "sink_transport_identity_verified": False, "native_sink_semantics_verified": False,
        "external_durability_verified": False, "audit_retention_gate_satisfied": False,
        "production_access_granted": False, "deployment_triggered": False}


def _verify_readback(sink: ExternalAuditSink, expected_bytes: bytes, object_identity: str) -> None:
    reader = getattr(sink, "readback", None)
    if not callable(reader):
        raise ValueError("external_audit_sink_readback_not_implemented")
    try:
        returned = reader(object_identity)
    except Exception:
        raise ValueError("external_audit_sink_readback_failed") from None
    if not isinstance(returned, bytes) or returned != expected_bytes:
        raise ValueError("external_audit_sink_readback_bytes_mismatch")


def write_provider_audit_export(sink: ExternalAuditSink, export_bytes: bytes, *,
        expected_sink_id: str, checkpoint_public_key_path: Path,
        expected_checkpoint_public_key_sha256: str, receipt_public_key_path: Path,
        expected_receipt_public_key_sha256: str, minimum_retention: timedelta,
        now: datetime | None = None) -> dict:
    """Verify a signed export, submit it once, and verify a fresh bound receipt."""
    if minimum_retention <= timedelta(0):
        raise ValueError("external_audit_sink_minimum_retention_invalid")
    if getattr(sink, "sink_id", None) != expected_sink_id:
        raise ValueError("external_audit_sink_adapter_identity_mismatch")
    if not callable(getattr(sink, "readback", None)):
        raise ValueError("external_audit_sink_readback_not_implemented")
    verified_export = verify_provider_adapter_audit_export_bytes(
        export_bytes, checkpoint_public_key_path, expected_checkpoint_public_key_sha256)
    challenge = new_write_challenge()
    try:
        receipt_raw = sink.store(export_bytes, challenge)
    except Exception:
        raise ValueError("external_audit_sink_write_failed") from None
    result = _verify_receipt(receipt_raw, sink_id=expected_sink_id, challenge=challenge,
        export_sha256=hashlib.sha256(export_bytes).hexdigest(),
        checkpoint_sha256=verified_export["checkpoint_sha256"],
        receipt_public_key_path=receipt_public_key_path,
        expected_receipt_public_key_sha256=expected_receipt_public_key_sha256,
        now=now or datetime.now(timezone.utc), minimum_retention=minimum_retention)
    _verify_readback(sink, export_bytes, result["object_identity_claim"])
    return {**result, "exact_readback_bytes_match": True,
        "readback_identity_independently_verified": False,
        "event_count": verified_export["event_count"],
        "checkpoint_signer_key_id": verified_export["checkpoint_signer_key_id"]}


def prepare_sink_write_intent(intent_path: Path, export_bytes: bytes, *, sink_id: str,
        checkpoint_public_key_path: Path, expected_checkpoint_public_key_sha256: str,
        now: datetime | None = None) -> dict:
    """Persist the exact export and stable idempotency challenge before network I/O."""
    if not isinstance(sink_id, str) or not sink_id.strip() or len(sink_id) > 200:
        raise ValueError("external_audit_sink_id_invalid")
    verified = verify_provider_adapter_audit_export_bytes(
        export_bytes, checkpoint_public_key_path, expected_checkpoint_public_key_sha256)
    challenge = new_write_challenge()
    value = {"schema": INTENT_SCHEMA, "sink_id": sink_id, "write_challenge": challenge,
        "created_at": (now or datetime.now(timezone.utc)).astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "export_sha256": hashlib.sha256(export_bytes).hexdigest(),
        "checkpoint_sha256": verified["checkpoint_sha256"],
        "checkpoint_signer_key_id": verified["checkpoint_signer_key_id"],
        "export_base64": base64.b64encode(export_bytes).decode("ascii")}
    value["intent_sha256"] = canonical_digest(value)
    raw = (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
    if len(raw) > MAX_INTENT_BYTES:
        raise ValueError("external_audit_sink_write_intent_too_large")
    atomic_create_artifact(intent_path, raw, mode=0o600)
    return {"write_intent_created": True, "sink_id_claim": sink_id,
        "write_challenge_sha256": hashlib.sha256(challenge.encode()).hexdigest(),
        "export_sha256": value["export_sha256"], "checkpoint_sha256": value["checkpoint_sha256"],
        "checkpoint_signer_key_id": value["checkpoint_signer_key_id"],
        "intent_sha256": value["intent_sha256"], "network_called": False,
        "production_access_granted": False, "deployment_triggered": False}


def _load_write_intent(intent_path: Path, *, expected_sink_id: str,
        checkpoint_public_key_path: Path, expected_checkpoint_public_key_sha256: str) -> tuple[dict, bytes, dict]:
    raw = read_file(intent_path, MAX_INTENT_BYTES)
    try:
        value = decode_unique_json(raw.decode("utf-8"))
    except Exception:
        raise ValueError("external_audit_sink_write_intent_invalid") from None
    fields = {"schema", "sink_id", "write_challenge", "created_at", "export_sha256",
        "checkpoint_sha256", "checkpoint_signer_key_id", "export_base64", "intent_sha256"}
    if not isinstance(value, dict) or set(value) != fields or value.get("schema") != INTENT_SCHEMA:
        raise ValueError("external_audit_sink_write_intent_invalid")
    unsigned = {key: item for key, item in value.items() if key != "intent_sha256"}
    if canonical_digest(unsigned) != value["intent_sha256"]:
        raise ValueError("external_audit_sink_write_intent_digest_mismatch")
    if value["sink_id"] != expected_sink_id:
        raise ValueError("external_audit_sink_write_intent_sink_mismatch")
    if not isinstance(value["write_challenge"], str) or not CHALLENGE.fullmatch(value["write_challenge"]):
        raise ValueError("external_audit_sink_write_intent_challenge_invalid")
    if not isinstance(value["export_base64"], str):
        raise ValueError("external_audit_sink_write_intent_export_invalid")
    try:
        export_bytes = base64.b64decode(value["export_base64"], validate=True)
    except (ValueError, TypeError):
        raise ValueError("external_audit_sink_write_intent_export_invalid") from None
    if hashlib.sha256(export_bytes).hexdigest() != value["export_sha256"]:
        raise ValueError("external_audit_sink_write_intent_export_digest_mismatch")
    verified = verify_provider_adapter_audit_export_bytes(
        export_bytes, checkpoint_public_key_path, expected_checkpoint_public_key_sha256)
    if (verified["checkpoint_sha256"] != value["checkpoint_sha256"]
            or verified["checkpoint_signer_key_id"] != value["checkpoint_signer_key_id"]):
        raise ValueError("external_audit_sink_write_intent_checkpoint_mismatch")
    created_at = _timestamp(value["created_at"], "intent_created_at")
    value["_created_at_parsed"] = created_at.isoformat()
    return value, export_bytes, verified


def submit_sink_write_intent(intent_path: Path, receipt_path: Path, sink: ExternalAuditSink, *,
        expected_sink_id: str, checkpoint_public_key_path: Path,
        expected_checkpoint_public_key_sha256: str, receipt_public_key_path: Path,
        expected_receipt_public_key_sha256: str, minimum_retention: timedelta,
        maximum_retry_age: timedelta,
        now: datetime | None = None) -> dict:
    """Submit using the persisted challenge, so retries remain idempotent."""
    if minimum_retention <= timedelta(0):
        raise ValueError("external_audit_sink_minimum_retention_invalid")
    if maximum_retry_age <= timedelta(0):
        raise ValueError("external_audit_sink_retry_window_invalid")
    intent, export_bytes, verified_export = _load_write_intent(intent_path,
        expected_sink_id=expected_sink_id, checkpoint_public_key_path=checkpoint_public_key_path,
        expected_checkpoint_public_key_sha256=expected_checkpoint_public_key_sha256)
    if getattr(sink, "sink_id", None) != expected_sink_id:
        raise ValueError("external_audit_sink_adapter_identity_mismatch")
    current = now or datetime.now(timezone.utc)
    if current.utcoffset() is None:
        raise ValueError("external_audit_sink_clock_timezone_required")
    intent_created = datetime.fromisoformat(intent["_created_at_parsed"])
    if intent_created > current.astimezone(timezone.utc) + MAX_FUTURE_SKEW:
        raise ValueError("external_audit_sink_intent_creation_time_invalid")
    if current.astimezone(timezone.utc) > intent_created + maximum_retry_age:
        raise ValueError("external_audit_sink_intent_retry_window_expired")
    if not callable(getattr(sink, "readback", None)):
        raise ValueError("external_audit_sink_readback_not_implemented")
    if os.path.lexists(receipt_path):
        raise ValueError("external_audit_sink_receipt_output_already_exists")
    try:
        receipt_raw = sink.store(export_bytes, intent["write_challenge"])
    except Exception:
        # The remote write may have committed; retry the same intent/challenge.
        raise ValueError("external_audit_sink_write_failed_retry_same_intent") from None
    report = _verify_receipt(receipt_raw, sink_id=expected_sink_id,
        challenge=intent["write_challenge"], export_sha256=intent["export_sha256"],
        checkpoint_sha256=intent["checkpoint_sha256"],
        receipt_public_key_path=receipt_public_key_path,
        expected_receipt_public_key_sha256=expected_receipt_public_key_sha256,
        now=current, minimum_retention=minimum_retention,
        allow_stale_ack=True, minimum_acknowledged_at=intent_created)
    _verify_readback(sink, export_bytes, report["object_identity_claim"])
    try:
        atomic_create_artifact(receipt_path, receipt_raw, mode=0o600)
    except FileExistsError:
        # Concurrent submissions of the same challenge must return one receipt.
        existing = read_file(receipt_path, MAX_RECEIPT_BYTES)
        if existing != receipt_raw:
            raise ValueError("external_audit_sink_idempotent_receipt_mismatch") from None
    return {**report, "exact_readback_bytes_match": True,
        "readback_identity_independently_verified": False,
        "event_count": verified_export["event_count"],
        "checkpoint_signer_key_id": verified_export["checkpoint_signer_key_id"],
        "write_intent_sha256": intent["intent_sha256"], "receipt_evidence_saved": True,
        "external_durability_verified": False, "audit_retention_gate_satisfied": False,
        "production_access_granted": False, "deployment_triggered": False}
