#!/usr/bin/env python3
"""Prepare and verify a three-party feedback-anchor custodian key transition.

The previous custodian approves, the successor proves possession, and a
separately pinned reviewer approves the exact transition. Verification is a
review artifact only; it does not activate a key or alter production gates.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_feedback_audit_anchor import DOMAIN as ANCHOR_DOMAIN, SCHEMA_ID as ANCHOR_SCHEMA, verify_anchor_signature
from scripts.decision_review_registry_checkpoint import canonical_digest, read_file, MAX_KEY_BYTES
from scripts.safe_artifact import atomic_create_artifact
from services.common.private_files import read_private_file_no_follow
from services.common.strict_json import decode_unique_json

SCHEMA_PATH = ROOT / "vision/schemas/feedback-anchor-key-transition-v1.schema.json"
DOMAIN = b"aetherstack-feedback-anchor-key-transition-v1\0"
ROLES = ("previous_custodian", "successor_custodian", "independent_reviewer")


def _schema():
    value = decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(value)
    return value


def _private_key(path: Path) -> Ed25519PrivateKey:
    if Path(path).resolve().is_relative_to(ROOT.resolve()):
        raise ValueError("feedback_transition_private_key_must_be_outside_repository")
    key = serialization.load_pem_private_key(read_private_file_no_follow(path, max_bytes=MAX_KEY_BYTES), password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("feedback_transition_requires_ed25519_keys")
    return key


def _public_key(path: Path, expected_sha256: str) -> tuple[Ed25519PublicKey, str]:
    raw = read_file(path, MAX_KEY_BYTES)
    if hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("feedback_transition_public_key_pin_mismatch")
    key = serialization.load_pem_public_key(raw)
    if not isinstance(key, Ed25519PublicKey):
        raise ValueError("feedback_transition_requires_ed25519_keys")
    der = key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return key, hashlib.sha256(der).hexdigest()


def _check_transition(value: object) -> dict:
    Draft202012Validator(_schema()).validate(value)
    core = {key: item for key, item in value.items() if key != "transition_sha256" and key != "signatures"}
    if canonical_digest(core) != value["transition_sha256"]:
        raise ValueError("feedback_transition_digest_mismatch")
    by_role = {item["role"]: item for item in value["signatures"]}
    if set(by_role) != set(ROLES) or len({item["key_id"] for item in by_role.values()}) != 3:
        raise ValueError("feedback_transition_signers_must_be_distinct")
    if (by_role["previous_custodian"]["key_id"] != value["previous_key_id"]
            or by_role["successor_custodian"]["key_id"] != value["successor_key_id"]):
        raise ValueError("feedback_transition_signer_roles_mismatch")
    return value


def create_transition(previous_anchor: dict, successor_custodian_id: str,
                      previous_private_key_path: Path, successor_private_key_path: Path,
                      reviewer_id: str, reviewer_private_key_path: Path, reason: str,
                      *, effective_at: str | None = None) -> dict:
    previous = previous_anchor
    previous_key = _private_key(previous_private_key_path)
    successor_key = _private_key(successor_private_key_path)
    reviewer_key = _private_key(reviewer_private_key_path)
    def key_id(key):
        der = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
        return hashlib.sha256(der).hexdigest()
    previous_id, successor_id, reviewer_key_id = map(key_id, (previous_key, successor_key, reviewer_key))
    if previous_anchor.get("schema") != ANCHOR_SCHEMA or previous_anchor.get("sequence", 0) < 1:
        raise ValueError("feedback_transition_previous_anchor_invalid")
    anchor_core = {k: v for k, v in previous_anchor.items() if k not in {"anchor_sha256", "signature"}}
    if canonical_digest(anchor_core) != previous_anchor.get("anchor_sha256"):
        raise ValueError("feedback_transition_previous_anchor_digest_mismatch")
    if previous_id != previous.get("signature", {}).get("key_id"):
        raise ValueError("feedback_transition_previous_private_key_mismatch")
    try:
        previous_key.public_key().verify(
            base64.b64decode(previous_anchor["signature"]["signature_base64"], validate=True),
            ANCHOR_DOMAIN + previous_anchor["anchor_sha256"].encode(),
        )
    except (InvalidSignature, KeyError, ValueError):
        raise ValueError("feedback_transition_previous_anchor_signature_invalid") from None
    if successor_id == previous_id or reviewer_key_id in {previous_id, successor_id}:
        raise ValueError("feedback_transition_signers_must_be_distinct")
    if not successor_custodian_id.strip() or not reviewer_id.strip() or not reason.strip():
        raise ValueError("feedback_transition_identity_and_reason_required")
    effective = effective_at or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    value = {
        "schema": "aetherstack.feedback-anchor-key-transition/1", "transition_id": str(uuid.uuid4()),
        "previous_anchor_sha256": previous["anchor_sha256"], "previous_sequence": previous["sequence"],
        "previous_custodian_id": previous["custodian_id"], "previous_key_id": previous_id,
        "successor_custodian_id": successor_custodian_id.strip(), "successor_key_id": successor_id,
        "sequence": previous["sequence"] + 1, "effective_at": effective,
        "reviewer_id": reviewer_id.strip(), "reason": reason.strip(),
        "anchor_activation_changed": False, "production_access_granted": False,
    }
    value["transition_sha256"] = canonical_digest(value)
    message = DOMAIN + value["transition_sha256"].encode()
    value["signatures"] = [
        {"role": role, "key_id": signer_id,
         "signature_base64": base64.b64encode(signer.sign(message)).decode("ascii")}
        for role, signer, signer_id in zip(ROLES, (previous_key, successor_key, reviewer_key),
                                          (previous_id, successor_id, reviewer_key_id))
    ]
    Draft202012Validator(_schema()).validate(value)
    return value


def verify_transition(value: object, previous_anchor: dict, *,
                      previous_public_key_path: Path, previous_public_key_sha256: str,
                      successor_public_key_path: Path, successor_public_key_sha256: str,
                      reviewer_public_key_path: Path, reviewer_public_key_sha256: str,
                      expected_transition_sha256: str, now: datetime | None = None) -> dict:
    transition = _check_transition(value)
    if transition["transition_sha256"] != expected_transition_sha256:
        raise ValueError("feedback_transition_expected_digest_mismatch")
    _, previous_anchor_key_id = verify_anchor_signature(
        previous_anchor, previous_public_key_path, previous_public_key_sha256,
        expected_anchor_sha256=transition["previous_anchor_sha256"],
    )
    if (transition["previous_sequence"] != previous_anchor["sequence"]
            or transition["previous_custodian_id"] != previous_anchor["custodian_id"]
            or transition["previous_key_id"] != previous_anchor_key_id
            or transition["sequence"] != previous_anchor["sequence"] + 1):
        raise ValueError("feedback_transition_previous_anchor_binding_mismatch")
    keys = {
        "previous_custodian": _public_key(previous_public_key_path, previous_public_key_sha256),
        "successor_custodian": _public_key(successor_public_key_path, successor_public_key_sha256),
        "independent_reviewer": _public_key(reviewer_public_key_path, reviewer_public_key_sha256),
    }
    message = DOMAIN + transition["transition_sha256"].encode()
    for role, (key, key_id) in keys.items():
        signature = next(item["signature_base64"] for item in transition["signatures"] if item["role"] == role)
        if key_id != next(item["key_id"] for item in transition["signatures"] if item["role"] == role):
            raise ValueError("feedback_transition_signer_key_mismatch")
        try:
            key.verify(base64.b64decode(signature, validate=True), message)
        except (InvalidSignature, ValueError):
            raise ValueError("feedback_transition_signature_invalid") from None
    effective = datetime.fromisoformat(transition["effective_at"].replace("Z", "+00:00"))
    if effective.tzinfo is None or effective.utcoffset() is None:
        raise ValueError("feedback_transition_effective_at_requires_timezone")
    active = effective.astimezone(timezone.utc) <= (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    return {
        "valid_transition": True, "transition_sha256": transition["transition_sha256"],
        "successor_key_id": transition["successor_key_id"], "reviewer_id_claim": transition["reviewer_id"],
        "effective": active, "anchor_key_activated": False, "reviewer_identity_independently_verified": False,
        "production_access_granted": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    prepare = sub.add_parser("prepare")
    prepare.add_argument("--previous-anchor", required=True, type=Path)
    prepare.add_argument("--previous-private-key", required=True, type=Path)
    prepare.add_argument("--successor-private-key", required=True, type=Path)
    prepare.add_argument("--reviewer-id", required=True)
    prepare.add_argument("--reviewer-private-key", required=True, type=Path)
    prepare.add_argument("--successor-custodian-id", required=True)
    prepare.add_argument("--reason", required=True)
    prepare.add_argument("--effective-at")
    prepare.add_argument("--output", required=True, type=Path)
    verify = sub.add_parser("verify")
    verify.add_argument("transition", type=Path)
    verify.add_argument("--previous-anchor", required=True, type=Path)
    verify.add_argument("--previous-public-key", required=True, type=Path)
    verify.add_argument("--previous-public-key-sha256", required=True)
    verify.add_argument("--successor-public-key", required=True, type=Path)
    verify.add_argument("--successor-public-key-sha256", required=True)
    verify.add_argument("--reviewer-public-key", required=True, type=Path)
    verify.add_argument("--reviewer-public-key-sha256", required=True)
    verify.add_argument("--expected-transition-sha256", required=True)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            previous = _load_object(args.previous_anchor)
            transition = create_transition(previous, args.successor_custodian_id,
                args.previous_private_key, args.successor_private_key, args.reviewer_id,
                args.reviewer_private_key, args.reason, effective_at=args.effective_at)
            raw = (json.dumps(transition, sort_keys=True, separators=(",", ":")) + "\n").encode()
            atomic_create_artifact(args.output, raw, mode=0o600)
            result = {"created": True, "transition_sha256": transition["transition_sha256"],
                      "sequence": transition["sequence"], "anchor_key_activated": False,
                      "output": str(args.output)}
        else:
            result = verify_transition(_load_object(args.transition), _load_object(args.previous_anchor),
                previous_public_key_path=args.previous_public_key,
                previous_public_key_sha256=args.previous_public_key_sha256,
                successor_public_key_path=args.successor_public_key,
                successor_public_key_sha256=args.successor_public_key_sha256,
                reviewer_public_key_path=args.reviewer_public_key,
                reviewer_public_key_sha256=args.reviewer_public_key_sha256,
                expected_transition_sha256=args.expected_transition_sha256)
        print(json.dumps({"ok": True, **result, "production_access_granted": False}, sort_keys=True))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc), "anchor_key_activated": False,
                          "production_access_granted": False}, sort_keys=True))
        return 2


def _load_object(path: Path) -> dict:
    value = decode_unique_json(read_file(path, 2 * 1024 * 1024).decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError("feedback_transition_input_must_be_object")
    return value


if __name__ == "__main__":
    raise SystemExit(main())
