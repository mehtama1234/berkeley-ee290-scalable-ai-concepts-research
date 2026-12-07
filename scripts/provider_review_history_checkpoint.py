#!/usr/bin/env python3
"""Create and verify custodian-signed checkpoints of complete provider-review exports.

A valid Ed25519 signature proves that a key signed an exact export digest under a
caller-pinned trust manifest. It does not prove that the custodian is independent,
that the key or manifest was obtained through a trustworthy channel, or that this is
the latest checkpoint retained outside the repository.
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
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from jsonschema import Draft202012Validator, ValidationError

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.provider_review_history_export import verify_export
from scripts.verify_trial_readiness_export import verify_trust_manifest
from services.common.private_files import hash_file_no_follow, read_private_file_no_follow
from services.common.strict_json import decode_unique_json

KIND = "provider_review_history_checkpoint"
SCHEMA = "aetherstack.provider-review-history-checkpoint/1"
SIGNATURE_SCHEMA = "aetherstack.provider-review-history-checkpoint-signature/1"
DOMAIN = b"aetherstack-provider-review-history-checkpoint-v1\0"
MAX_BYTES = 32 * 1024 * 1024
MAX_KEY_BYTES = 64 * 1024
MAX_TRUST_BYTES = 1024 * 1024


def canonical_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def canonical_digest(value: object) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def read_file(path: Path, limit: int = MAX_BYTES) -> bytes:
    _, _, value = hash_file_no_follow(path, max_bytes=limit, collect_bytes=True)
    if value is None:
        raise ValueError("provider_review_checkpoint_input_unavailable")
    return value


def _load_object(path: Path, limit: int = MAX_BYTES) -> dict:
    value = decode_unique_json(read_file(path, limit).decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("provider_review_checkpoint_input_must_be_object")
    return value


def _key_id(key: Ed25519PrivateKey | Ed25519PublicKey) -> str:
    der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo) \
        if isinstance(key, Ed25519PrivateKey) else key.public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    return hashlib.sha256(der).hexdigest()


def _load_export(path: Path, *, tenant_id: str, bundle_sha256: str) -> tuple[dict, dict]:
    export = _load_object(path)
    result = verify_export(export, expected_tenant_id=tenant_id,
                           expected_bundle_sha256=bundle_sha256)
    if result["page_chain_complete"] is not True:
        raise ValueError("provider_review_checkpoint_requires_complete_history")
    return export, result


def _validate_checkpoint(checkpoint: object) -> dict:
    if not isinstance(checkpoint, dict):
        raise ValueError("provider_review_checkpoint_must_be_object")
    schema = decode_unique_json((ROOT / "vision/schemas/provider-review-history-checkpoint-v1.schema.json").read_text(encoding="utf-8"))
    try:
        Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER).validate(checkpoint)
    except ValidationError:
        raise ValueError("provider_review_checkpoint_schema_invalid") from None
    expected = checkpoint.get("checkpoint_sha256")
    core = {key: value for key, value in checkpoint.items() if key != "checkpoint_sha256"}
    if (checkpoint.get("schema") != SCHEMA
            or canonical_digest(core) != expected
            or checkpoint.get("evidence_use_authorized") is not False
            or checkpoint.get("held_out_execution_authorized") is not False
            or checkpoint.get("production_access_granted") is not False):
        raise ValueError("provider_review_checkpoint_digest_schema_or_gate_invalid")
    if (type(checkpoint.get("sequence")) is not int or checkpoint["sequence"] < 1
            or type(checkpoint.get("page_count")) is not int or checkpoint["page_count"] < 1
            or type(checkpoint.get("attempt_count")) is not int or checkpoint["attempt_count"] < 0):
        raise ValueError("provider_review_checkpoint_counts_invalid")
    newest = checkpoint.get("newest_attempt_audit_id")
    oldest = checkpoint.get("oldest_attempt_audit_id")
    if ((checkpoint["attempt_count"] == 0 and (newest is not None or oldest is not None))
            or (checkpoint["attempt_count"] > 0 and (
                type(newest) is not int or type(oldest) is not int or oldest < 1 or newest < oldest
            ))):
        raise ValueError("provider_review_checkpoint_attempt_range_invalid")
    for field in ("tenant_id", "custodian_id"):
        if not isinstance(checkpoint.get(field), str) or not checkpoint[field]:
            raise ValueError("provider_review_checkpoint_identity_invalid")
    for field in ("bundle_sha256", "export_sha256", "signer_trust_manifest_sha256"):
        value = checkpoint.get(field)
        if not isinstance(value, str) or len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
            raise ValueError("provider_review_checkpoint_digest_field_invalid")
    previous = checkpoint.get("previous_checkpoint_sha256")
    if previous is not None and (not isinstance(previous, str) or len(previous) != 64
                                 or any(char not in "0123456789abcdef" for char in previous)):
        raise ValueError("provider_review_checkpoint_previous_digest_invalid")
    if (checkpoint["sequence"] == 1) != (previous is None):
        raise ValueError("provider_review_checkpoint_previous_sequence_invalid")
    return checkpoint


def _validate_signature(signature: object, checkpoint: dict, public_key: Ed25519PublicKey) -> str:
    schema = decode_unique_json((ROOT / "vision/schemas/provider-review-history-checkpoint-signature-v1.schema.json").read_text(encoding="utf-8"))
    try:
        Draft202012Validator(schema).validate(signature)
    except ValidationError:
        raise ValueError("provider_review_checkpoint_signature_schema_invalid") from None
    if (not isinstance(signature, dict) or signature.get("schema") != SIGNATURE_SCHEMA
            or signature.get("algorithm") != "Ed25519"
            or signature.get("artifact_sha256") != checkpoint["checkpoint_sha256"]
            or signature.get("key_id") != _key_id(public_key)):
        raise ValueError("provider_review_checkpoint_signature_binding_invalid")
    try:
        raw_signature = base64.b64decode(signature.get("signature_base64", ""), validate=True)
        public_key.verify(raw_signature, DOMAIN + checkpoint["checkpoint_sha256"].encode("ascii"))
    except (ValueError, TypeError):
        raise ValueError("provider_review_checkpoint_signature_encoding_invalid") from None
    except InvalidSignature:
        raise ValueError("provider_review_checkpoint_signature_invalid") from None
    return signature["key_id"]


def _load_key_and_trust(private_key_path: Path, trust_manifest_path: Path,
                        trust_manifest_sha256: str, custodian_id: str | None = None):
    if private_key_path.resolve().is_relative_to(ROOT.resolve()):
        raise ValueError("provider_review_checkpoint_private_key_must_be_outside_repository")
    private_key = serialization.load_pem_private_key(
        read_private_file_no_follow(private_key_path, max_bytes=MAX_KEY_BYTES), password=None,
    )
    if not isinstance(private_key, Ed25519PrivateKey):
        raise ValueError("provider_review_checkpoint_requires_ed25519_private_key")
    trust_bytes = read_file(trust_manifest_path, MAX_TRUST_BYTES)
    result = verify_trust_manifest(trust_bytes, expected_sha256=trust_manifest_sha256,
                                   key_id=_key_id(private_key), artifact_kind=KIND)
    if custodian_id is not None and result["owner"] != custodian_id:
        raise ValueError("provider_review_checkpoint_custodian_not_in_trust_manifest")
    return private_key, result, trust_bytes


def _verify_signature_and_trust(checkpoint: dict, signature: dict, public_key_source: Path | Ed25519PublicKey,
                                trust_manifest_path: Path, trust_manifest_sha256: str) -> tuple[Ed25519PublicKey, dict]:
    public = (public_key_source if isinstance(public_key_source, Ed25519PublicKey)
              else serialization.load_pem_public_key(read_file(public_key_source, MAX_KEY_BYTES)))
    if not isinstance(public, Ed25519PublicKey):
        raise ValueError("provider_review_checkpoint_requires_ed25519_public_key")
    key_id = _validate_signature(signature, checkpoint, public)
    trust = verify_trust_manifest(read_file(trust_manifest_path, MAX_TRUST_BYTES),
                                  expected_sha256=trust_manifest_sha256,
                                  key_id=key_id, artifact_kind=KIND)
    if (checkpoint["signer_trust_manifest_sha256"] != trust_manifest_sha256
            or checkpoint["custodian_id"] != trust["owner"]):
        raise ValueError("provider_review_checkpoint_trust_binding_invalid")
    return public, trust


def _check_successor(previous: dict, previous_export: dict, current: dict, current_export: dict) -> None:
    if (current["sequence"] != previous["sequence"] + 1
            or current["previous_checkpoint_sha256"] != previous["checkpoint_sha256"]
            or current["tenant_id"] != previous["tenant_id"]
            or current["bundle_sha256"] != previous["bundle_sha256"]
            or current["custodian_id"] != previous["custodian_id"]
            or current["signer_trust_manifest_sha256"] != previous["signer_trust_manifest_sha256"]):
        raise ValueError("provider_review_checkpoint_successor_binding_invalid")
    old_attempts = [attempt for page in previous_export["pages"] for attempt in page["attempts"]]
    new_attempts = [attempt for page in current_export["pages"] for attempt in page["attempts"]]
    old_hashes = {attempt["audit_event_sha256"] for attempt in old_attempts}
    new_hashes = {attempt["audit_event_sha256"] for attempt in new_attempts}
    if (not old_hashes.issubset(new_hashes)
            or len(new_attempts) < len(old_attempts)
            or current["attempt_count"] < previous["attempt_count"]):
        raise ValueError("provider_review_checkpoint_history_did_not_extend_predecessor")


def create_checkpoint(export_path: Path, *, tenant_id: str, bundle_sha256: str,
                      custodian_id: str, private_key_path: Path,
                      trust_manifest_path: Path, trust_manifest_sha256: str,
                      previous_checkpoint: dict | None = None,
                      previous_signature: dict | None = None,
                      previous_export_path: Path | None = None) -> tuple[dict, dict]:
    if any(value is not None for value in (previous_checkpoint, previous_signature, previous_export_path)) \
            and not all(value is not None for value in (previous_checkpoint, previous_signature, previous_export_path)):
        raise ValueError("provider_review_checkpoint_successor_inputs_incomplete")
    custodian = custodian_id.strip()
    if not custodian or len(custodian) > 200:
        raise ValueError("provider_review_checkpoint_custodian_invalid")
    export, report = _load_export(export_path, tenant_id=tenant_id, bundle_sha256=bundle_sha256)
    key, trust_result, _ = _load_key_and_trust(private_key_path, trust_manifest_path,
                                                trust_manifest_sha256, custodian)
    previous_digest = None
    sequence = 1
    if previous_checkpoint is not None:
        if previous_signature is None or previous_export_path is None:
            raise ValueError("provider_review_checkpoint_successor_inputs_incomplete")
        prior = _validate_checkpoint(previous_checkpoint)
        prior_export, _ = _load_export(previous_export_path, tenant_id=tenant_id,
                                       bundle_sha256=bundle_sha256)
        _verify_signature_and_trust(
            prior, previous_signature, key.public_key(), trust_manifest_path,
            trust_manifest_sha256,
        )
        if prior["export_sha256"] != prior_export["artifact_sha256"]:
            raise ValueError("provider_review_checkpoint_predecessor_export_mismatch")
        # The same custodian key is required for succession; rotation has its own review process.
        sequence = prior["sequence"] + 1
        previous_digest = prior["checkpoint_sha256"]
        _check_successor(prior, prior_export, {
            "sequence": sequence,
            "previous_checkpoint_sha256": previous_digest,
            "tenant_id": tenant_id,
            "bundle_sha256": bundle_sha256,
            "custodian_id": custodian,
            "signer_trust_manifest_sha256": trust_manifest_sha256,
            "attempt_count": report["attempt_count"],
        }, export)
    newest_id = max((attempt["audit_id"] for page in export["pages"] for attempt in page["attempts"]), default=None)
    oldest_id = min((attempt["audit_id"] for page in export["pages"] for attempt in page["attempts"]), default=None)
    core = {
        "schema": SCHEMA,
        "sequence": sequence,
        "custodian_id": custodian,
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "tenant_id": tenant_id,
        "bundle_sha256": bundle_sha256,
        "export_sha256": export["artifact_sha256"],
        "signer_trust_manifest_sha256": trust_manifest_sha256,
        "page_count": report["page_count"],
        "attempt_count": report["attempt_count"],
        "newest_attempt_audit_id": newest_id,
        "oldest_attempt_audit_id": oldest_id,
        "previous_checkpoint_sha256": previous_digest,
        "evidence_use_authorized": False,
        "held_out_execution_authorized": False,
        "production_access_granted": False,
    }
    checkpoint = _validate_checkpoint({**core, "checkpoint_sha256": canonical_digest(core)})
    signature = {
        "schema": SIGNATURE_SCHEMA,
        "algorithm": "Ed25519",
        "artifact_sha256": checkpoint["checkpoint_sha256"],
        "key_id": _key_id(key),
        "signature_base64": base64.b64encode(
            key.sign(DOMAIN + checkpoint["checkpoint_sha256"].encode("ascii"))
        ).decode("ascii"),
    }
    _validate_signature(signature, checkpoint, key.public_key())
    if trust_result["owner"] != checkpoint["custodian_id"]:
        raise ValueError("provider_review_checkpoint_custodian_not_in_trust_manifest")
    return checkpoint, signature


def verify_checkpoint(export_path: Path, checkpoint: object, signature: object, *,
                      tenant_id: str, bundle_sha256: str, public_key_path: Path,
                      trust_manifest_path: Path, trust_manifest_sha256: str,
                      previous_checkpoint: object | None = None,
                      previous_signature: object | None = None,
                      previous_export_path: Path | None = None) -> dict:
    if any(value is not None for value in (previous_checkpoint, previous_signature, previous_export_path)) \
            and not all(value is not None for value in (previous_checkpoint, previous_signature, previous_export_path)):
        raise ValueError("provider_review_checkpoint_predecessor_inputs_incomplete")
    checked = _validate_checkpoint(checkpoint)
    export, report = _load_export(export_path, tenant_id=tenant_id, bundle_sha256=bundle_sha256)
    public, trust = _verify_signature_and_trust(checked, signature, public_key_path,
                                               trust_manifest_path, trust_manifest_sha256)
    if (checked["tenant_id"] != tenant_id or checked["bundle_sha256"] != bundle_sha256
            or checked["export_sha256"] != export["artifact_sha256"]
            or checked["page_count"] != report["page_count"]
            or checked["attempt_count"] != report["attempt_count"]):
        raise ValueError("provider_review_checkpoint_export_binding_invalid")
    newest_id = max((attempt["audit_id"] for page in export["pages"] for attempt in page["attempts"]), default=None)
    oldest_id = min((attempt["audit_id"] for page in export["pages"] for attempt in page["attempts"]), default=None)
    if checked["newest_attempt_audit_id"] != newest_id or checked["oldest_attempt_audit_id"] != oldest_id:
        raise ValueError("provider_review_checkpoint_attempt_range_invalid")
    history_continuity = False
    if previous_checkpoint is not None:
        if previous_signature is None or previous_export_path is None:
            raise ValueError("provider_review_checkpoint_predecessor_inputs_incomplete")
        prior = _validate_checkpoint(previous_checkpoint)
        prior_export, _ = _load_export(previous_export_path, tenant_id=tenant_id,
                                       bundle_sha256=bundle_sha256)
        _verify_signature_and_trust(prior, previous_signature, public_key_path,
                                    trust_manifest_path, trust_manifest_sha256)
        if prior["export_sha256"] != prior_export["artifact_sha256"]:
            raise ValueError("provider_review_checkpoint_predecessor_export_mismatch")
        _check_successor(prior, prior_export, checked, export)
        history_continuity = True
    elif checked["sequence"] != 1 or checked["previous_checkpoint_sha256"] is not None:
        raise ValueError("provider_review_checkpoint_predecessor_required")
    return {
        "valid": True,
        "checkpoint_sha256": checked["checkpoint_sha256"],
        "checkpoint_sequence": checked["sequence"],
        "custodian_id": trust["owner"],
        "key_id": _key_id(public),
        "export_sha256": checked["export_sha256"],
        "page_count": checked["page_count"],
        "attempt_count": checked["attempt_count"],
        "signature_verified": True,
        "custodian_identity_authenticated": False,
        "trust_manifest_origin_authenticated": False,
        "history_continuity_checked": history_continuity,
        "independently_custodied": False,
        "anti_rollback_protection": False,
        "evidence_use_authorized": False,
        "held_out_execution_authorized": False,
        "production_access_granted": False,
    }


def _write_once(path: Path, value: dict) -> None:
    from scripts.safe_artifact import atomic_create_artifact
    raw = (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    atomic_create_artifact(path, raw, mode=0o600)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    create = commands.add_parser("create", help="create and sign an immutable complete-history checkpoint")
    create.add_argument("export", type=Path)
    create.add_argument("--tenant-id", required=True)
    create.add_argument("--bundle-sha256", required=True)
    create.add_argument("--custodian-id", required=True)
    create.add_argument("--private-key", required=True, type=Path)
    create.add_argument("--trust-manifest", required=True, type=Path)
    create.add_argument("--trust-manifest-sha256", required=True)
    create.add_argument("--checkpoint-output", required=True, type=Path)
    create.add_argument("--signature-output", required=True, type=Path)
    create.add_argument("--previous-checkpoint", type=Path)
    create.add_argument("--previous-signature", type=Path)
    create.add_argument("--previous-export", type=Path)
    verify = commands.add_parser("verify", help="verify a signed complete-history checkpoint")
    verify.add_argument("export", type=Path)
    verify.add_argument("checkpoint", type=Path)
    verify.add_argument("signature", type=Path)
    verify.add_argument("--tenant-id", required=True)
    verify.add_argument("--bundle-sha256", required=True)
    verify.add_argument("--public-key", required=True, type=Path)
    verify.add_argument("--trust-manifest", required=True, type=Path)
    verify.add_argument("--trust-manifest-sha256", required=True)
    verify.add_argument("--previous-checkpoint", type=Path)
    verify.add_argument("--previous-signature", type=Path)
    verify.add_argument("--previous-export", type=Path)
    args = parser.parse_args()
    try:
        if args.command == "create":
            previous = _load_object(args.previous_checkpoint) if args.previous_checkpoint else None
            previous_signature = _load_object(args.previous_signature) if args.previous_signature else None
            checkpoint, signature = create_checkpoint(
                args.export, tenant_id=args.tenant_id, bundle_sha256=args.bundle_sha256,
                custodian_id=args.custodian_id, private_key_path=args.private_key,
                trust_manifest_path=args.trust_manifest,
                trust_manifest_sha256=args.trust_manifest_sha256,
                previous_checkpoint=previous, previous_signature=previous_signature,
                previous_export_path=args.previous_export,
            )
            _write_once(args.checkpoint_output, checkpoint)
            _write_once(args.signature_output, signature)
            result = {"created": True, "checkpoint_sha256": checkpoint["checkpoint_sha256"],
                      "sequence": checkpoint["sequence"], "signature_verified": True,
                      "custodian_identity_authenticated": False,
                      "trust_manifest_origin_authenticated": False,
                      "independently_custodied": False, "anti_rollback_protection": False}
        else:
            result = verify_checkpoint(
                args.export, _load_object(args.checkpoint), _load_object(args.signature),
                tenant_id=args.tenant_id, bundle_sha256=args.bundle_sha256,
                public_key_path=args.public_key, trust_manifest_path=args.trust_manifest,
                trust_manifest_sha256=args.trust_manifest_sha256,
                previous_checkpoint=_load_object(args.previous_checkpoint) if args.previous_checkpoint else None,
                previous_signature=_load_object(args.previous_signature) if args.previous_signature else None,
                previous_export_path=args.previous_export,
            )
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
