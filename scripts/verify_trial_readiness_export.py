#!/usr/bin/env python3
"""Offline-check AetherStack trial-readiness handoff and change-packet exports."""
from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
from pathlib import Path
import re
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from jsonschema import Draft202012Validator
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from services.common.private_files import hash_file_no_follow
from services.common.strict_json import decode_unique_json

MAX_EXPORT_BYTES = 8 * 1024 * 1024
MAX_SIGNATURE_BYTES = 64 * 1024
MAX_PUBLIC_KEY_BYTES = 64 * 1024
MAX_TRUST_MANIFEST_BYTES = 1024 * 1024
HANDOFF_SCHEMA = "aetherstack.trial-readiness-coordinator-handoff/1"
CHANGE_PACKET_SCHEMA = "aetherstack.trial-readiness-handoff-change-packet/1"
SIGNATURE_SCHEMA = "aetherstack.trial-readiness-export-signature/1"
TRUST_MANIFEST_SCHEMA = "aetherstack.trial-readiness-trust-manifest/1"


def _canonical_digest(value: object) -> str:
    raw = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _validate_schema(value: dict, schema_name: str) -> None:
    schema_path = ROOT / "vision" / "schemas" / schema_name
    schema = decode_unique_json(schema_path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    errors = list(Draft202012Validator(schema).iter_errors(value))
    if errors:
        location = "/".join(str(part) for part in errors[0].absolute_path) or "<root>"
        raise ValueError(f"export does not match {schema_name} at {location}: {errors[0].message}")


def _read_bounded_file(path: Path, *, max_bytes: int) -> bytes:
    _, _, content = hash_file_no_follow(path, max_bytes=max_bytes, collect_bytes=True)
    if content is None:
        raise ValueError("file could not be read")
    return content


def _signature_identity(export: dict) -> tuple[str, str]:
    kind = export.get("schema")
    if kind == HANDOFF_SCHEMA:
        return "coordinator_handoff", export["handoff_sha256"]
    if kind == CHANGE_PACKET_SCHEMA:
        return "coordinator_change_packet", export["change_packet_sha256"]
    raise ValueError("unsupported export for detached signature verification")


def detached_signature_message(artifact_kind: str, artifact_sha256: str) -> bytes:
    """Domain-separated bytes signed by an operator-held Ed25519 private key."""
    return (
        f"aetherstack-trial-readiness-export-signature-v1\0{artifact_kind}\0{artifact_sha256}"
    ).encode("ascii")


def verify_detached_signature(export: dict, envelope: object, public_key_pem: bytes) -> dict:
    verified_export = verify_export(export)
    if not isinstance(envelope, dict):
        raise ValueError("signature envelope must be a JSON object")
    _validate_schema(envelope, "trial-readiness-export-signature-v1.schema.json")
    artifact_kind, artifact_sha256 = _signature_identity(export)
    if verified_export["sha256"] != artifact_sha256:
        raise ValueError("export digest changed during signature verification")
    if envelope["artifact_kind"] != artifact_kind or envelope["artifact_sha256"] != artifact_sha256:
        raise ValueError("signature envelope does not bind to this export")
    try:
        public_key = serialization.load_pem_public_key(public_key_pem)
    except (ValueError, TypeError):
        raise ValueError("public key is not a valid PEM key") from None
    if not isinstance(public_key, Ed25519PublicKey):
        raise ValueError("detached signatures require an Ed25519 public key")
    public_der = public_key.public_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    key_id = hashlib.sha256(public_der).hexdigest()
    if envelope["key_id"] != key_id:
        raise ValueError("signature key_id does not match the supplied public key")
    try:
        signature = base64.b64decode(envelope["signature_base64"], validate=True)
    except (binascii.Error, ValueError):
        raise ValueError("signature_base64 is malformed") from None
    try:
        public_key.verify(signature, detached_signature_message(artifact_kind, artifact_sha256))
    except InvalidSignature:
        raise ValueError("detached Ed25519 signature is invalid") from None
    return {
        "status": "verified",
        "algorithm": "Ed25519",
        "key_id": key_id,
        "key_trust": "public-key provenance and trust-root must be established externally",
    }


def _parse_utc(value: str, label: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"trust manifest {label} is not a valid ISO 8601 timestamp") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"trust manifest {label} must include a timezone")
    return parsed.astimezone(timezone.utc)


def verify_trust_manifest(
    manifest_bytes: bytes, *, expected_sha256: str, key_id: str, artifact_kind: str,
    now: datetime | None = None,
) -> dict:
    """Accept a signer only under a manifest whose exact bytes are externally pinned."""
    if not re.fullmatch(r"[0-9a-f]{64}", expected_sha256):
        raise ValueError("expected trust-manifest SHA-256 must be lowercase hexadecimal")
    manifest_digest = hashlib.sha256(manifest_bytes).hexdigest()
    if manifest_digest != expected_sha256:
        raise ValueError("trust-manifest SHA-256 does not match the externally supplied pin")
    manifest = decode_unique_json(manifest_bytes.decode("utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("trust manifest must be a JSON object")
    _validate_schema(manifest, "trial-readiness-export-trust-manifest-v1.schema.json")
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None or current.utcoffset() is None:
        raise ValueError("trust-manifest verification time must include a timezone")
    current = current.astimezone(timezone.utc)
    issued_at = _parse_utc(manifest["issued_at"], "issued_at")
    manifest_expires_at = _parse_utc(manifest["expires_at"], "expires_at")
    if issued_at > current:
        raise ValueError("trust manifest is not yet valid")
    if current >= manifest_expires_at:
        raise ValueError("trust manifest has expired")
    key_ids = [entry["key_id"] for entry in manifest["keys"]]
    if len(key_ids) != len(set(key_ids)):
        raise ValueError("trust manifest contains duplicate key IDs")
    entry = next((item for item in manifest["keys"] if item["key_id"] == key_id), None)
    if entry is None:
        raise ValueError("signing key is not present in the pinned trust manifest")
    if entry["revoked"]:
        raise ValueError("signing key is revoked by the trust manifest")
    if artifact_kind not in entry["allowed_artifacts"]:
        raise ValueError("signing key is not authorized for this artifact kind")
    valid_from = _parse_utc(entry["valid_from"], "key valid_from")
    valid_until = _parse_utc(entry["valid_until"], "key valid_until")
    if valid_from > current or current >= valid_until:
        raise ValueError("signing key is outside its trust validity window")
    return {
        "status": "trusted_by_pinned_manifest",
        "owner": entry["owner"],
        "key_id": key_id,
        "artifact_kind": artifact_kind,
        "trust_manifest_id": manifest["manifest_id"],
        "trust_manifest_sha256": manifest_digest,
    }


def _verify_handoff(value: dict) -> dict:
    _validate_schema(value, "trial-readiness-coordinator-handoff-v1.schema.json")
    expected = value["handoff_sha256"]
    observed = _canonical_digest({key: item for key, item in value.items() if key != "handoff_sha256"})
    if observed != expected:
        raise ValueError("handoff SHA-256 mismatch")
    authorization = value["authorization"]
    if any(authorization.get(key) is not False for key in (
        "data_rights_verified", "held_out_execution_authorized", "production_access_granted",
    )):
        raise ValueError("handoff must keep rights, held-out, and production authorization false")
    if (isinstance(value["completed_field_count"], bool)
            or value["completed_field_count"] > value["required_field_count"]):
        raise ValueError("handoff readiness field counts are inconsistent")

    owners = [owner for action in value["open_actions"] for owner in action["owners"]]
    counts = value["coverage_summary"]
    if len(owners) != counts["open_owner_actions"]:
        raise ValueError("handoff open owner-action count does not reconcile")
    covered = sum(owner["citation_count"] > 0 for owner in owners)
    verified = sum(owner["citation_count"] > 0 and owner["latest_source_bytes_verified"] for owner in owners)
    if (covered != counts["actions_with_references"]
            or len(owners) - covered != counts["actions_without_references"]
            or verified != counts["latest_byte_pins_verified"]
            or covered - verified != counts["latest_byte_pins_unverified"]):
        raise ValueError("handoff citation coverage counts do not reconcile")
    for owner in owners:
        references = owner["references"]
        if len(references) != owner["citation_count"]:
            raise ValueError("owner citation count does not match the included citation list")
        audit_ids = [reference["audit_id"] for reference in references]
        if audit_ids != sorted(set(audit_ids)):
            raise ValueError("owner citations are not in unique audit order")
        if any(reference["current_source_bytes_verified"]
               and reference["current_source_check_status"] != "verified" for reference in references):
            raise ValueError("citation byte-verification flag conflicts with its source-check status")
        if references:
            if (owner["latest_source_check_status"] != references[-1]["current_source_check_status"]
                    or owner["latest_source_bytes_verified"] is not references[-1]["current_source_bytes_verified"]):
                raise ValueError("owner's latest source status does not match its last citation")
    if counts["historical_references"] < sum(owner["citation_count"] for owner in owners):
        raise ValueError("handoff historical citation count is below its open-action citations")
    return {
        "valid": True,
        "artifact_kind": "coordinator_handoff",
        "sha256": expected,
        "protocol_sha256": value["protocol_sha256"],
        "open_owner_actions": counts["open_owner_actions"],
        "citation_count": counts["historical_references"],
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "production_access_granted": False,
        "issuer_authentication": "not established by the content digest",
    }


def _verify_change_packet(value: dict) -> dict:
    _validate_schema(value, "trial-readiness-handoff-change-packet-v1.schema.json")
    expected = value["change_packet_sha256"]
    observed = _canonical_digest({key: item for key, item in value.items() if key != "change_packet_sha256"})
    if observed != expected:
        raise ValueError("change-packet SHA-256 mismatch")
    acknowledgement = value["acknowledgement"]
    expected_current = (
        acknowledgement["protocol_sha256"] == value["current_protocol_sha256"]
        and acknowledgement["handoff_sha256"] == value["current_handoff_sha256"]
    )
    if acknowledgement["is_current"] is not expected_current:
        raise ValueError("acknowledgement current flag does not match its protocol and handoff digests")
    if value["change_count"] != len(value["changes"]):
        raise ValueError("change count does not match the included changes")
    if value["status"] == "current":
        if not expected_current or value["changes"]:
            raise ValueError("current packet must match its acknowledgement and contain no changes")
    elif expected_current and not value["changes"]:
        raise ValueError("changed packet must contain a delta or a changed acknowledgement digest")
    authorization = value["authorization"]
    if any(authorization.get(key) is not False for key in (
        "data_rights_verified", "held_out_execution_authorized", "production_access_granted",
    )):
        raise ValueError("change packet must keep rights, held-out, and production authorization false")
    return {
        "valid": True,
        "artifact_kind": "coordinator_change_packet",
        "sha256": expected,
        "acknowledged_handoff_sha256": acknowledgement["handoff_sha256"],
        "current_handoff_sha256": value["current_handoff_sha256"],
        "status": value["status"],
        "change_count": value["change_count"],
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "production_access_granted": False,
        "issuer_authentication": "not established by the content digest",
    }


def verify_export(value: object) -> dict:
    if not isinstance(value, dict):
        raise ValueError("export root must be a JSON object")
    kind = value.get("schema")
    if kind == HANDOFF_SCHEMA:
        return _verify_handoff(value)
    if kind == CHANGE_PACKET_SCHEMA:
        return _verify_change_packet(value)
    raise ValueError("unsupported trial-readiness export schema")


def verify_file(
    path: Path, *, signature_path: Path | None = None, public_key_path: Path | None = None,
    trust_manifest_path: Path | None = None, expected_trust_manifest_sha256: str | None = None,
) -> dict:
    if bool(signature_path) != bool(public_key_path):
        raise ValueError("--signature and --public-key must be supplied together")
    if bool(trust_manifest_path) != bool(expected_trust_manifest_sha256):
        raise ValueError("--trust-manifest and --trust-manifest-sha256 must be supplied together")
    if trust_manifest_path is not None and signature_path is None:
        raise ValueError("trust-manifest verification requires --signature and --public-key")
    content = _read_bounded_file(path, max_bytes=MAX_EXPORT_BYTES)
    value = decode_unique_json(content.decode("utf-8"))
    report = verify_export(value)
    if signature_path is None:
        report["signature_verification"] = {"status": "not_provided"}
        return report
    signature_bytes = _read_bounded_file(signature_path, max_bytes=MAX_SIGNATURE_BYTES)
    envelope = decode_unique_json(signature_bytes.decode("utf-8"))
    public_key = _read_bounded_file(public_key_path, max_bytes=MAX_PUBLIC_KEY_BYTES)
    signature_report = verify_detached_signature(value, envelope, public_key)
    if trust_manifest_path is not None:
        manifest_bytes = _read_bounded_file(trust_manifest_path, max_bytes=MAX_TRUST_MANIFEST_BYTES)
        trust = verify_trust_manifest(
            manifest_bytes, expected_sha256=expected_trust_manifest_sha256,
            key_id=signature_report["key_id"], artifact_kind=envelope["artifact_kind"],
        )
        signature_report["key_trust"] = "trusted by externally pinned organization manifest"
        signature_report["trust"] = trust
        report["issuer_authentication"] = (
            "signature verified under externally pinned organization trust manifest; "
            "pin provenance must be independently established"
        )
    else:
        report["issuer_authentication"] = "signature verified; key ownership and trust must be established externally"
    report["signature_verification"] = signature_report
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("export", type=Path, help="downloaded coordinator handoff or change-packet JSON")
    parser.add_argument("--signature", type=Path, help="detached Ed25519 signature envelope JSON")
    parser.add_argument("--public-key", type=Path, help="externally trusted Ed25519 public key in PEM format")
    parser.add_argument("--trust-manifest", type=Path, help="organization signer trust manifest JSON")
    parser.add_argument("--trust-manifest-sha256", help="independently supplied lowercase SHA-256 pin of the exact manifest bytes")
    args = parser.parse_args()
    try:
        result = verify_file(
            args.export, signature_path=args.signature, public_key_path=args.public_key,
            trust_manifest_path=args.trust_manifest,
            expected_trust_manifest_sha256=args.trust_manifest_sha256,
        )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
