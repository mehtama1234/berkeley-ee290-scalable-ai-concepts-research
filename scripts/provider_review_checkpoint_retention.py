#!/usr/bin/env python3
"""Verify a provider-review retention receipt against exact local checkpoint bytes.

This offline verifier checks the receipt signature under a caller-pinned key. It
does not authenticate a real retention service or prove independent durability.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from jsonschema import Draft202012Validator, ValidationError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.provider_review_history_checkpoint import _validate_checkpoint
from scripts.provider_review_history_export import verify_export
from services.common.private_files import hash_file_no_follow
from services.common.strict_json import decode_unique_json

SCHEMA = ROOT / "vision/schemas/provider-review-checkpoint-retention-receipt-v1.schema.json"
SIGNATURE_SCHEMA_PATH = ROOT / "vision/schemas/provider-review-checkpoint-retention-signature-v1.schema.json"
RECEIPT_SCHEMA = "aetherstack.provider-review-checkpoint-retention-receipt/1"
SIGNATURE_SCHEMA = "aetherstack.provider-review-checkpoint-retention-signature/1"
DOMAIN = b"aetherstack-provider-review-checkpoint-retention-receipt-v1\0"
MAX_BYTES = 32 * 1024 * 1024


def canonical_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def canonical_digest(value: object) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def read_object(path: Path) -> dict:
    _, _, raw = hash_file_no_follow(path, max_bytes=MAX_BYTES, collect_bytes=True)
    if raw is None:
        raise ValueError("provider_review_retention_input_unavailable")
    value = decode_unique_json(raw.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("provider_review_retention_input_must_be_object")
    return value


def _key_id(public: Ed25519PublicKey) -> str:
    der = public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return hashlib.sha256(der).hexdigest()


def _time(value: str) -> datetime:
    result = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("provider_review_retention_timestamp_timezone_required")
    return result.astimezone(timezone.utc)


def _validate_receipt(receipt: object) -> dict:
    if not isinstance(receipt, dict):
        raise ValueError("provider_review_retention_receipt_must_be_object")
    try:
        Draft202012Validator(decode_unique_json(SCHEMA.read_text(encoding="utf-8")),
                             format_checker=Draft202012Validator.FORMAT_CHECKER).validate(receipt)
    except ValidationError:
        raise ValueError("provider_review_retention_receipt_schema_invalid") from None
    if receipt.get("schema") != RECEIPT_SCHEMA:
        raise ValueError("provider_review_retention_receipt_schema_invalid")
    if _time(receipt["expires_at"]) <= _time(receipt["published_at"]):
        raise ValueError("provider_review_retention_receipt_window_invalid")
    return receipt


def _validate_signature(signature: object, receipt: dict, public: Ed25519PublicKey) -> None:
    if not isinstance(signature, dict):
        raise ValueError("provider_review_retention_signature_binding_invalid")
    try:
        Draft202012Validator(decode_unique_json(SIGNATURE_SCHEMA_PATH.read_text(encoding="utf-8"))).validate(signature)
    except ValidationError:
        raise ValueError("provider_review_retention_signature_schema_invalid") from None
    if (signature.get("schema") != SIGNATURE_SCHEMA
            or signature.get("algorithm") != "Ed25519"
            or signature.get("receipt_sha256") != canonical_digest(receipt)
            or signature.get("key_id") != _key_id(public)):
        raise ValueError("provider_review_retention_signature_binding_invalid")
    try:
        raw = base64.b64decode(signature.get("signature_base64", ""), validate=True)
        public.verify(raw, DOMAIN + signature["receipt_sha256"].encode("ascii"))
    except (ValueError, TypeError, KeyError):
        raise ValueError("provider_review_retention_signature_encoding_invalid") from None
    except InvalidSignature:
        raise ValueError("provider_review_retention_signature_invalid") from None


def _check_last_seen(receipt: dict, last_seen: dict | None) -> dict:
    if last_seen is None:
        return {"provided": False, "monotonic_against_pin": False}
    try:
        prior_tenant = last_seen["tenant_id"]
        prior_bundle = last_seen["bundle_sha256"]
        prior_service = last_seen["service_id"]
        prior_key = last_seen["service_key_id"]
        prior_generation = last_seen["generation"]
        prior_sequence = last_seen["checkpoint_sequence"]
        prior_digest = last_seen["checkpoint_sha256"]
    except (KeyError, TypeError):
        raise ValueError("provider_review_retention_last_seen_pin_invalid") from None
    if type(prior_generation) is not int or type(prior_sequence) is not int:
        raise ValueError("provider_review_retention_last_seen_pin_invalid")
    if (prior_tenant != receipt["tenant_id"] or prior_bundle != receipt["bundle_sha256"]
            or prior_service != receipt["service_id"] or prior_key != receipt["service_key_id"]):
        raise ValueError("provider_review_retention_last_seen_scope_mismatch")
    if (not isinstance(prior_digest, str) or len(prior_digest) != 64
            or any(c not in "0123456789abcdef" for c in prior_digest)):
        raise ValueError("provider_review_retention_last_seen_pin_invalid")
    generation, sequence, digest = (receipt["generation"], receipt["checkpoint_sequence"],
                                    receipt["checkpoint_sha256"])
    if generation < prior_generation or sequence < prior_sequence:
        raise ValueError("provider_review_retention_receipt_is_stale")
    if sequence == prior_sequence:
        if digest != prior_digest or generation != prior_generation:
            raise ValueError("provider_review_retention_same_sequence_conflict")
    elif sequence != prior_sequence + 1 or receipt["previous_checkpoint_sha256"] != prior_digest:
        raise ValueError("provider_review_retention_successor_does_not_match_last_seen")
    elif generation <= prior_generation:
        raise ValueError("provider_review_retention_generation_not_monotonic")
    return {"provided": True, "monotonic_against_pin": True}


def verify_receipt(receipt: object, signature: object, checkpoint: object, export: object, *,
                   public_key: Ed25519PublicKey, expected_service_id: str,
                   expected_tenant_id: str, expected_bundle_sha256: str,
                   last_seen: dict | None = None, now: datetime | None = None) -> dict:
    checked = _validate_receipt(receipt)
    if (not isinstance(expected_service_id, str) or not expected_service_id
            or not isinstance(expected_tenant_id, str) or not expected_tenant_id
            or len(expected_bundle_sha256) != 64
            or any(c not in "0123456789abcdef" for c in expected_bundle_sha256)):
        raise ValueError("provider_review_retention_expected_scope_invalid")
    checkpoint_value = _validate_checkpoint(checkpoint)
    export_result = verify_export(export, expected_tenant_id=expected_tenant_id,
                                  expected_bundle_sha256=expected_bundle_sha256)
    if not isinstance(public_key, Ed25519PublicKey):
        raise ValueError("provider_review_retention_requires_ed25519_public_key")
    _validate_signature(signature, checked, public_key)
    if checked["service_id"] != expected_service_id:
        raise ValueError("provider_review_retention_service_id_mismatch")
    if (checked["tenant_id"] != expected_tenant_id
            or checked["bundle_sha256"] != expected_bundle_sha256
            or checked["checkpoint_sequence"] != checkpoint_value["sequence"]
            or checked["checkpoint_sha256"] != checkpoint_value["checkpoint_sha256"]
            or checked["previous_checkpoint_sha256"] != checkpoint_value["previous_checkpoint_sha256"]
            or checked["export_sha256"] != export_result["artifact_sha256"]
            or checkpoint_value["tenant_id"] != expected_tenant_id
            or checkpoint_value["bundle_sha256"] != expected_bundle_sha256
            or checkpoint_value["export_sha256"] != export_result["artifact_sha256"]
            or export_result["page_chain_complete"] is not True):
        raise ValueError("provider_review_retention_receipt_artifact_binding_invalid")
    instant = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    if _time(checked["published_at"]) > instant or instant >= _time(checked["expires_at"]):
        raise ValueError("provider_review_retention_receipt_stale_or_not_yet_valid")
    pin = _check_last_seen(checked, last_seen)
    return {
        "valid": True,
        "receipt_sha256": canonical_digest(checked),
        "service_id": checked["service_id"],
        "service_key_id": _key_id(public_key),
        "tenant_id": checked["tenant_id"],
        "bundle_sha256": checked["bundle_sha256"],
        "checkpoint_sequence": checked["checkpoint_sequence"],
        "checkpoint_sha256": checked["checkpoint_sha256"],
        "generation": checked["generation"],
        "receipt_fresh": True,
        "signature_verified_under_caller_pinned_key": True,
        "monotonic_against_caller_pin": pin["monotonic_against_pin"],
        "service_identity_authenticated": False,
        "external_durability_verified": False,
        "latest_head_independently_verified": False,
        "rollback_protection_independently_verified": False,
        "evidence_use_authorized": False,
        "held_out_execution_authorized": False,
        "production_access_granted": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("receipt", type=Path)
    parser.add_argument("signature", type=Path)
    parser.add_argument("checkpoint", type=Path)
    parser.add_argument("export", type=Path)
    parser.add_argument("--service-public-key", required=True, type=Path)
    parser.add_argument("--expected-service-id", required=True)
    parser.add_argument("--tenant-id", required=True)
    parser.add_argument("--bundle-sha256", required=True)
    parser.add_argument("--last-seen-pin", type=Path)
    args = parser.parse_args(argv)
    try:
        public = serialization.load_pem_public_key(args.service_public_key.read_bytes())
        if not isinstance(public, Ed25519PublicKey):
            raise ValueError("provider_review_retention_requires_ed25519_public_key")
        result = verify_receipt(
            read_object(args.receipt), read_object(args.signature), read_object(args.checkpoint),
            read_object(args.export), public_key=public, expected_service_id=args.expected_service_id,
            expected_tenant_id=args.tenant_id, expected_bundle_sha256=args.bundle_sha256,
            last_seen=read_object(args.last_seen_pin) if args.last_seen_pin else None,
        )
    except (OSError, UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
