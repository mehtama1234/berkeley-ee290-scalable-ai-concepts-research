"""Detached signing and trust-manifest verification for preflight report bytes."""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from jsonschema import Draft202012Validator

from scripts.decision_review_registry_checkpoint import MAX_BYTES, read_file
from scripts.verify_trial_readiness_export import verify_trust_manifest
from services.common.strict_json import decode_unique_json

SIGNATURE_SCHEMA = Path(__file__).resolve().parents[1] / "vision/schemas/preflight-report-signature-v1.schema.json"
ALLOWED_KINDS = {"trial_input_preflight_report", "decision_outcome_preflight_report"}
DOMAIN = b"aetherstack-preflight-report-signature-v1\0"


def report_signature_message(artifact_kind: str, report_sha256: str) -> bytes:
    if artifact_kind not in ALLOWED_KINDS or len(report_sha256) != 64:
        raise ValueError("preflight_signature_kind_or_digest_invalid")
    return DOMAIN + artifact_kind.encode("ascii") + b"\0" + report_sha256.encode("ascii")


def sign_report(*, report_path: Path, private_key_path: Path, artifact_kind: str) -> dict:
    if artifact_kind not in ALLOWED_KINDS:
        raise ValueError("unsupported_preflight_report_kind")
    report_bytes = read_file(report_path, MAX_BYTES)
    key_bytes = read_file(private_key_path, 64 * 1024)
    try:
        private_key = serialization.load_pem_private_key(key_bytes, password=None)
    except (ValueError, TypeError):
        raise ValueError("preflight_signing_key_is_not_unencrypted_pem") from None
    if not isinstance(private_key, Ed25519PrivateKey):
        raise ValueError("preflight_report_signatures_require_ed25519")
    public_der = private_key.public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    report_sha = hashlib.sha256(report_bytes).hexdigest()
    signature = private_key.sign(report_signature_message(artifact_kind, report_sha))
    return {
        "schema": "aetherstack.preflight-report-signature/1",
        "algorithm": "Ed25519",
        "artifact_kind": artifact_kind,
        "report_sha256": report_sha,
        "key_id": hashlib.sha256(public_der).hexdigest(),
        "signature_base64": base64.b64encode(signature).decode("ascii"),
    }


def verify_report_signature(*, report_path: Path, signature_path: Path,
                             public_key_path: Path, trust_manifest_path: Path,
                             trust_manifest_sha256: str, expected_kind: str) -> dict:
    if expected_kind not in ALLOWED_KINDS:
        raise ValueError("unsupported_preflight_report_kind")
    report_bytes = read_file(report_path, MAX_BYTES)
    signature_raw = read_file(signature_path, 64 * 1024)
    public_raw = read_file(public_key_path, 64 * 1024)
    trust_raw = read_file(trust_manifest_path, 1024 * 1024)
    signature = decode_unique_json(signature_raw.decode("utf-8"))
    if not isinstance(signature, dict):
        raise ValueError("preflight_report_signature_must_be_object")
    schema = json.loads(SIGNATURE_SCHEMA.read_text(encoding="utf-8"))
    Draft202012Validator(schema).validate(signature)
    report_sha = hashlib.sha256(report_bytes).hexdigest()
    if signature["artifact_kind"] != expected_kind or signature["report_sha256"] != report_sha:
        raise ValueError("preflight_report_signature_binding_mismatch")
    try:
        public_key = serialization.load_pem_public_key(public_raw)
    except (ValueError, TypeError):
        raise ValueError("preflight_signer_public_key_invalid") from None
    if not isinstance(public_key, Ed25519PublicKey):
        raise ValueError("preflight_report_signatures_require_ed25519")
    public_der = public_key.public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    key_id = hashlib.sha256(public_der).hexdigest()
    if signature["key_id"] != key_id:
        raise ValueError("preflight_signature_key_id_mismatch")
    trust = verify_trust_manifest(
        trust_raw, expected_sha256=trust_manifest_sha256,
        key_id=key_id, artifact_kind=expected_kind,
    )
    if hashlib.sha256(trust_raw).hexdigest() != trust_manifest_sha256:
        raise ValueError("preflight_trust_manifest_pin_mismatch")
    try:
        public_key.verify(
            base64.b64decode(signature["signature_base64"], validate=True),
            report_signature_message(expected_kind, report_sha),
        )
    except (InvalidSignature, ValueError):
        raise ValueError("preflight_report_signature_invalid") from None
    return {
        "status": "verified_under_pinned_trust_manifest",
        "artifact_kind": expected_kind,
        "report_sha256": report_sha,
        "key_id": key_id,
        "signer_owner_claim": trust["owner"],
        "trust_manifest_sha256": trust_manifest_sha256,
        "trust_manifest_origin_independently_verified": False,
    }
