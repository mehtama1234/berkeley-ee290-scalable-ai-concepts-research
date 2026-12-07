"""Shared checkpoint creation and verification for decision-review approval registries."""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
from pathlib import Path
import sys
from datetime import datetime, timezone
from jsonschema import Draft202012Validator
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.verify_trial_readiness_export import verify_trust_manifest  # noqa: E402
from scripts.publish_trial_readiness_trust_manifest import validate_and_canonicalize, _timestamp  # noqa: E402
from services.common.private_files import hash_file_no_follow  # noqa: E402
from services.common.strict_json import decode_unique_json  # noqa: E402
from scripts.decision_review_approval_registry import validate_registry  # noqa: E402

KIND = "decision_review_registry_checkpoint"
MAX_BYTES = 16 * 1024 * 1024
MAX_KEY_BYTES = 64 * 1024
MAX_TRUST_BYTES = 1024 * 1024


def canonical_digest(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def read_file(path: Path, limit: int) -> bytes:
    _, _, raw = hash_file_no_follow(path, max_bytes=limit, collect_bytes=True)
    if raw is None:
        raise ValueError("checkpoint_input_read_failed")
    return raw


def load_checkpoint(path: Path) -> dict:
    checkpoint = decode_unique_json(read_file(path, MAX_BYTES).decode("utf-8"))
    if not isinstance(checkpoint, dict):
        raise ValueError("checkpoint_must_be_object")
    schema = decode_unique_json((ROOT / "vision/schemas/decision-review-registry-checkpoint-v1.schema.json").read_text())
    Draft202012Validator(schema).validate(checkpoint)
    observed = canonical_digest({key: value for key, value in checkpoint.items() if key != "checkpoint_sha256"})
    if observed != checkpoint["checkpoint_sha256"]:
        raise ValueError("checkpoint_sha256_mismatch")
    return checkpoint


def verify_checkpoint(
    checkpoint_path: Path, signature_path: Path, public_key_path: Path, registry_path: Path,
    trust_manifest_path: Path, expected_trust_manifest_sha256: str,
) -> dict:
    checkpoint = load_checkpoint(checkpoint_path)
    if checkpoint["signer_trust_manifest_sha256"] != expected_trust_manifest_sha256:
        raise ValueError("checkpoint_trust_manifest_pin_mismatch")
    envelope = decode_unique_json(read_file(signature_path, MAX_BYTES).decode("utf-8"))
    sig_schema = decode_unique_json((ROOT / "vision/schemas/decision-review-registry-checkpoint-signature-v1.schema.json").read_text())
    Draft202012Validator(sig_schema).validate(envelope)
    if envelope["artifact_kind"] != KIND or envelope["artifact_sha256"] != checkpoint["checkpoint_sha256"]:
        raise ValueError("signature_does_not_bind_checkpoint")
    public = serialization.load_pem_public_key(read_file(public_key_path, MAX_KEY_BYTES))
    if not isinstance(public, Ed25519PublicKey):
        raise ValueError("checkpoint_signatures_require_ed25519")
    public_der = public.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(public_der).hexdigest()
    if envelope["key_id"] != key_id:
        raise ValueError("signature_key_id_mismatch")
    try:
        signature = base64.b64decode(envelope["signature_base64"], validate=True)
        message = f"aetherstack-decision-review-registry-checkpoint-signature-v1\0{KIND}\0{checkpoint['checkpoint_sha256']}".encode()
        public.verify(signature, message)
    except (binascii.Error, ValueError):
        raise ValueError("signature_base64_malformed") from None
    except InvalidSignature:
        raise ValueError("checkpoint_signature_invalid") from None

    trust = verify_trust_manifest(
        read_file(trust_manifest_path, MAX_TRUST_BYTES),
        expected_sha256=expected_trust_manifest_sha256,
        key_id=key_id,
        artifact_kind=KIND,
    )
    if trust["owner"] != checkpoint["checkpoint_owner_id"]:
        raise ValueError("pinned_signer_owner_does_not_match_checkpoint_owner")
    registry_raw = read_file(registry_path, MAX_BYTES)
    entries = validate_registry(registry_raw)
    count = checkpoint["entry_count"]
    if len(entries) < count:
        raise ValueError("registry_is_behind_checkpoint")
    lines = registry_raw.splitlines(keepends=True)
    prefix = b"".join(lines[:count])
    prefix_sha = hashlib.sha256(prefix).hexdigest()
    last = entries[count - 1]["entry_sha256"] if count else None
    if prefix_sha != checkpoint["registry_sha256"] or last != checkpoint["last_entry_sha256"]:
        raise ValueError("registry_prefix_does_not_match_checkpoint")
    return {
        "valid_checkpoint": True,
        "checkpoint_sha256": checkpoint["checkpoint_sha256"],
        "checkpoint_sequence": checkpoint["sequence"],
        "entry_count": count,
        "last_entry_sha256": last,
        "checkpoint_owner_id": checkpoint["checkpoint_owner_id"],
        "checkpoint_signer_key_id": key_id,
        "trust_manifest_sha256": expected_trust_manifest_sha256,
        "registry_has_later_entries": len(entries) > count,
        "authorization_changed": False,
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "production_access_granted": False,
    }


def create_checkpoint(
    registry_path: Path, owner_id: str, *, trust_manifest_path: Path,
    trust_manifest_sha256: str, previous: tuple | None = None,
) -> dict:
    raw = read_file(registry_path, MAX_BYTES)
    entries = validate_registry(raw)
    owner = owner_id.strip()
    if not owner or len(owner) > 200:
        raise ValueError("checkpoint_owner_id_invalid")
    trust_bytes = read_file(trust_manifest_path, MAX_TRUST_BYTES)
    if hashlib.sha256(trust_bytes).hexdigest() != trust_manifest_sha256:
        raise ValueError("checkpoint_trust_manifest_pin_mismatch")
    policy = decode_unique_json(validate_and_canonicalize(trust_bytes).decode("utf-8"))
    now = datetime.now(timezone.utc)
    eligible_owner = any(
        item["owner"] == owner and KIND in item["allowed_artifacts"] and not item["revoked"]
        and _timestamp(item["valid_from"], "checkpoint_key_valid_from") <= now
        and now < _timestamp(item["valid_until"], "checkpoint_key_valid_until")
        for item in policy["keys"]
    )
    if not eligible_owner:
        raise ValueError("checkpoint_owner_has_no_current_signer_in_pinned_manifest")
    previous_digest = None
    sequence = 1
    if previous is not None:
        prior_checkpoint_path, prior_signature_path, prior_key_path, trust_path, trust_pin = previous
        prior = verify_checkpoint(prior_checkpoint_path, prior_signature_path, prior_key_path,
                                  registry_path, trust_path, trust_pin)
        checkpoint = load_checkpoint(prior_checkpoint_path)
        previous_digest = checkpoint["checkpoint_sha256"]
        sequence = checkpoint["sequence"] + 1
    value = {
        "schema": "aetherstack.decision-review-registry-checkpoint/1",
        "sequence": sequence,
        "checkpoint_owner_id": owner,
        "signer_trust_manifest_sha256": trust_manifest_sha256,
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "registry_sha256": hashlib.sha256(raw).hexdigest(),
        "entry_count": len(entries),
        "last_entry_sha256": entries[-1]["entry_sha256"] if entries else None,
        "previous_checkpoint_sha256": previous_digest,
        "authorization_changed": False,
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "production_access_granted": False,
    }
    value["checkpoint_sha256"] = canonical_digest(value)
    schema = decode_unique_json((ROOT / "vision/schemas/decision-review-registry-checkpoint-v1.schema.json").read_text())
    Draft202012Validator(schema).validate(value)
    return value


def sign_checkpoint(checkpoint_path: Path, private_key_path: Path) -> dict:
    checkpoint = load_checkpoint(checkpoint_path)
    key = serialization.load_pem_private_key(read_file(private_key_path, MAX_KEY_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("checkpoint_signatures_require_ed25519")
    public_der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    key_id = hashlib.sha256(public_der).hexdigest()
    message = f"aetherstack-decision-review-registry-checkpoint-signature-v1\0{KIND}\0{checkpoint['checkpoint_sha256']}".encode()
    envelope = {
        "schema": "aetherstack.decision-review-registry-checkpoint-signature/1",
        "algorithm": "Ed25519", "artifact_kind": KIND,
        "artifact_sha256": checkpoint["checkpoint_sha256"], "key_id": key_id,
        "signature_base64": base64.b64encode(key.sign(message)).decode(),
    }
    schema = decode_unique_json((ROOT / "vision/schemas/decision-review-registry-checkpoint-signature-v1.schema.json").read_text())
    Draft202012Validator(schema).validate(envelope)
    return envelope
