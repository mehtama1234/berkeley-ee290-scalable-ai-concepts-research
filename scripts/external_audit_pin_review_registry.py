#!/usr/bin/env python3
"""Append and reconcile verified pin-origin review receipts across policy rotations."""
from __future__ import annotations

from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat

from scripts.decision_review_approval_registry import MAX_REGISTRY_BYTES, canonical_digest
from scripts.decision_review_registry_checkpoint import read_file
from services.common.strict_json import decode_unique_json

EVENT = "external_audit_pin_origin_review"


def _validate_rotation_authorization(authorization: dict | None, *, previous: dict,
                                     verification: dict) -> dict:
    """Check a separately verified, short-lived old-policy approval of a policy change.

    Cryptographic verification is performed by the rotation-receipt verifier before
    this function is called. This function makes its exact registry/evidence scope
    mandatory at the append boundary.
    """
    if not isinstance(authorization, dict) or authorization.get("status") != "verified_policy_rotation_authorization":
        raise ValueError("external_audit_pin_policy_rotation_authorization_required")
    expected = {
        "previous_policy_sha256": previous["trust_manifest_sha256"],
        "next_policy_sha256": verification["trust_manifest_sha256"],
        "previous_reviewer_key_id": previous["reviewer_key_id"],
        "next_reviewer_key_id": verification["reviewer_key_id"],
        "previous_review_sha256": previous["review_sha256"],
        "next_review_sha256": verification["review_sha256"],
        "inventory_sha256": verification["inventory_sha256"],
        "inspection_manifest_sha256": verification["inspection_manifest_sha256"],
        "review_sequence": verification["review_sequence"],
    }
    if (authorization.get("signature_verified") is not True
            or authorization.get("authorizer_key_id") != previous["reviewer_key_id"]
            or any(authorization.get(key) != value for key, value in expected.items())):
        raise ValueError("external_audit_pin_policy_rotation_authorization_scope_mismatch")
    bundle_digest = verification.get("policy_rotation_bundle_sha256")
    bundle_reference = verification.get("policy_rotation_bundle_reference")
    if (not isinstance(bundle_digest, str) or len(bundle_digest) != 64
            or any(char not in "0123456789abcdef" for char in bundle_digest)
            or not isinstance(bundle_reference, str) or not bundle_reference.strip()):
        raise ValueError("external_audit_pin_policy_rotation_bundle_required")
    try:
        expires = datetime.fromisoformat(authorization["expires_at"].replace("Z", "+00:00"))
        issued = datetime.fromisoformat(authorization["issued_at"].replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError):
        raise ValueError("external_audit_pin_policy_rotation_authorization_window_invalid") from None
    now = datetime.now(timezone.utc)
    if issued.tzinfo is None or expires.tzinfo is None or issued > now or expires <= now or expires <= issued:
        raise ValueError("external_audit_pin_policy_rotation_authorization_window_invalid")
    return authorization


def validate_registry(raw: bytes) -> list[dict]:
    if len(raw) > MAX_REGISTRY_BYTES:
        raise ValueError("external_audit_pin_review_registry_too_large")
    if not raw:
        return []
    if not raw.endswith(b"\n"):
        raise ValueError("external_audit_pin_review_registry_final_record_incomplete")
    records, previous_entry, previous_review = [], None, None
    seen_hashes, seen_ids = set(), set()
    for sequence, line in enumerate(raw.splitlines(), 1):
        entry = decode_unique_json(line.decode("utf-8"))
        if not isinstance(entry, dict):
            raise ValueError("external_audit_pin_review_registry_entry_invalid")
        unsigned = {key: value for key, value in entry.items() if key != "entry_sha256"}
        digest = entry.get("entry_sha256")
        if (entry.get("sequence") != sequence or entry.get("event") != EVENT
                or entry.get("review_sequence") != sequence
                or entry.get("previous_entry_sha256") != previous_entry
                or entry.get("supersedes_review_sha256") != previous_review
                or digest != canonical_digest(unsigned)):
            raise ValueError("external_audit_pin_review_registry_chain_invalid")
        review_digest, review_id = entry.get("review_sha256"), entry.get("review_id")
        if (not isinstance(review_digest, str) or len(review_digest) != 64
                or review_digest in seen_hashes or not isinstance(review_id, str)
                or not review_id or review_id in seen_ids):
            raise ValueError("external_audit_pin_review_registry_duplicate_or_invalid_review")
        if entry.get("review_action") not in {"accept", "revoke"}:
            raise ValueError("external_audit_pin_review_registry_action_invalid")
        for field in ("reviewer_key_id", "trust_manifest_sha256", "inventory_sha256"):
            value = entry.get(field)
            if not isinstance(value, str) or len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
                raise ValueError("external_audit_pin_review_registry_binding_invalid")
        inspection_digest = entry.get("inspection_manifest_sha256")
        if (not isinstance(inspection_digest, str) or len(inspection_digest) != 64
                or any(char not in "0123456789abcdef" for char in inspection_digest)):
            raise ValueError("external_audit_pin_review_registry_inspection_binding_invalid")
        reviewed_pins = entry.get("reviewed_pins")
        if (not isinstance(reviewed_pins, dict)
                or set(reviewed_pins) != {"checkpoint_public_key", "provider_public_key",
                    "attestor_public_key", "custody_trust_manifest"}
                or entry.get("reviewed_pin_count") != 4
                or any(not isinstance(pin, str) or len(pin) != 64
                    or any(char not in "0123456789abcdef" for char in pin)
                    for pin in reviewed_pins.values())):
            raise ValueError("external_audit_pin_review_registry_pins_invalid")
        prior = records[-1] if records else None
        rotation_required = bool(prior and (
            prior["reviewer_key_id"] != entry["reviewer_key_id"]
            or prior["trust_manifest_sha256"] != entry["trust_manifest_sha256"]))
        authorization_digest = entry.get("policy_rotation_authorization_sha256")
        if rotation_required and (not isinstance(authorization_digest, str)
                or len(authorization_digest) != 64
                or any(char not in "0123456789abcdef" for char in authorization_digest)):
            raise ValueError("external_audit_pin_review_registry_rotation_authorization_missing")
        authorizer_id, authorizer_key_id = (entry.get("policy_rotation_authorizer_id"),
            entry.get("policy_rotation_authorizer_key_id"))
        if rotation_required and (not isinstance(authorizer_id, str) or not authorizer_id
                or not isinstance(authorizer_key_id, str) or len(authorizer_key_id) != 64
                or any(char not in "0123456789abcdef" for char in authorizer_key_id)
                or (prior and authorizer_key_id != prior["reviewer_key_id"])):
            raise ValueError("external_audit_pin_review_registry_rotation_authorizer_invalid")
        bundle_digest, bundle_reference = (entry.get("policy_rotation_bundle_sha256"),
            entry.get("policy_rotation_bundle_reference"))
        if rotation_required and (not isinstance(bundle_digest, str) or len(bundle_digest) != 64
                or any(char not in "0123456789abcdef" for char in bundle_digest)
                or not isinstance(bundle_reference, str) or not bundle_reference.strip()):
            raise ValueError("external_audit_pin_review_registry_rotation_bundle_invalid")
        if not rotation_required and authorization_digest is not None:
            raise ValueError("external_audit_pin_review_registry_unexpected_rotation_authorization")
        if not rotation_required and (authorizer_id is not None or authorizer_key_id is not None):
            raise ValueError("external_audit_pin_review_registry_unexpected_rotation_authorizer")
        if not rotation_required and (bundle_digest is not None or bundle_reference is not None):
            raise ValueError("external_audit_pin_review_registry_unexpected_rotation_bundle")
        seen_hashes.add(review_digest)
        seen_ids.add(review_id)
        previous_entry, previous_review = digest, review_digest
        records.append(entry)
    return records


def reconcile_registry(path: Path) -> dict:
    raw = read_file(path, MAX_REGISTRY_BYTES) if Path(path).exists() else b""
    records = validate_registry(raw)
    head = records[-1] if records else None
    return {
        "registry_sha256": hashlib.sha256(raw).hexdigest(),
        "review_count": len(records), "hash_chain_verified": True,
        "head_sequence": head["sequence"] if head else None,
        "head_review_sha256": head["review_sha256"] if head else None,
        "head_review_id": head["review_id"] if head else None,
        "head_review_action": head["review_action"] if head else None,
        "head_reviewer_id": head["reviewer_id"] if head else None,
        "head_reviewer_key_id": head["reviewer_key_id"] if head else None,
        "head_trust_manifest_sha256": head["trust_manifest_sha256"] if head else None,
        "head_inventory_sha256": head["inventory_sha256"] if head else None,
        "head_inspection_manifest_sha256": head["inspection_manifest_sha256"] if head else None,
        "head_reviewed_pins": head["reviewed_pins"] if head else None,
        "head_policy_rotation_authorization_sha256": head.get("policy_rotation_authorization_sha256") if head else None,
        "head_policy_rotation_authorizer_id": head.get("policy_rotation_authorizer_id") if head else None,
        "head_policy_rotation_authorizer_key_id": head.get("policy_rotation_authorizer_key_id") if head else None,
        "head_policy_rotation_bundle_reference": head.get("policy_rotation_bundle_reference") if head else None,
        "head_policy_rotation_bundle_sha256": head.get("policy_rotation_bundle_sha256") if head else None,
        "reviewer_key_rotation_count": sum(1 for old, new in zip(records, records[1:])
            if old["reviewer_key_id"] != new["reviewer_key_id"]),
        "reviewer_policy_rotation_count": sum(1 for old, new in zip(records, records[1:])
            if old["trust_manifest_sha256"] != new["trust_manifest_sha256"]),
        "authorization_changed": False, "production_access_granted": False,
    }


def append_verified_review(path: Path, verification: dict) -> dict:
    if (verification.get("status") != "verified_reviewer_receipt"
            or verification.get("review_action") not in {"accept", "revoke"}
            or verification.get("reviewer_receipt_verified") is not True
            or verification.get("pin_origin_independently_verified") is not False):
        raise ValueError("only_verified_non_authorizing_pin_origin_reviews_may_be_registered")
    path = Path(path).absolute()
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor /= part
        if cursor.is_symlink():
            raise ValueError("external_audit_pin_review_registry_symlink_rejected")
    parent = path.parent.stat()
    if (not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode) & 0o022
            or parent.st_uid not in {0, os.geteuid()}):
        raise ValueError("external_audit_pin_review_registry_parent_permissions_invalid")
    fd = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o077:
            raise ValueError("external_audit_pin_review_registry_file_permissions_invalid")
        os.lseek(fd, 0, os.SEEK_SET)
        chunks, total = [], 0
        while True:
            chunk = os.read(fd, min(65536, MAX_REGISTRY_BYTES + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > MAX_REGISTRY_BYTES:
                raise ValueError("external_audit_pin_review_registry_too_large")
        raw = b"".join(chunks)
        records = validate_registry(raw)
        last = records[-1] if records else None
        if (verification["review_sequence"] != len(records) + 1
                or verification["supersedes_review_sha256"] != (last["review_sha256"] if last else None)):
            raise ValueError("external_audit_pin_review_must_supersede_registry_head")
        rotation_authorization = None
        if last and (last["trust_manifest_sha256"] != verification["trust_manifest_sha256"]
                or last["reviewer_key_id"] != verification["reviewer_key_id"]):
            rotation_authorization = _validate_rotation_authorization(
                verification.get("policy_rotation_authorization"), previous=last,
                verification=verification)
        if any(record["review_sha256"] == verification["review_sha256"]
                or record["review_id"] == verification["review_id"] for record in records):
            raise ValueError("external_audit_pin_review_already_registered")
        unsigned = {
            "sequence": len(records) + 1, "event": EVENT,
            "review_id": verification["review_id"], "review_sha256": verification["review_sha256"],
            "review_sequence": verification["review_sequence"],
            "supersedes_review_sha256": verification["supersedes_review_sha256"],
            "review_action": verification["review_action"], "reviewer_id": verification["reviewer_id"],
            "reviewer_key_id": verification["reviewer_key_id"],
            "trust_manifest_sha256": verification["trust_manifest_sha256"],
            "inventory_sha256": verification["inventory_sha256"],
            "inspection_manifest_sha256": verification["inspection_manifest_sha256"],
            "reviewed_pin_count": verification["reviewed_pin_count"],
            "reviewed_pins": verification["reviewed_pins"],
            "policy_rotation_authorization_sha256": (
                rotation_authorization.get("authorization_sha256") if rotation_authorization else None),
            "policy_rotation_authorizer_id": rotation_authorization.get("authorizer_id") if rotation_authorization else None,
            "policy_rotation_authorizer_key_id": rotation_authorization.get("authorizer_key_id") if rotation_authorization else None,
            "policy_rotation_bundle_sha256": verification.get("policy_rotation_bundle_sha256"),
            "policy_rotation_bundle_reference": verification.get("policy_rotation_bundle_reference"),
            "recorded_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "previous_entry_sha256": last["entry_sha256"] if last else None,
            "authorization_changed": False, "production_access_granted": False,
        }
        record = {**unsigned, "entry_sha256": canonical_digest(unsigned)}
        encoded = (json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()
        if total + len(encoded) > MAX_REGISTRY_BYTES:
            raise ValueError("external_audit_pin_review_registry_capacity_exceeded")
        remaining = memoryview(encoded)
        while remaining:
            remaining = remaining[os.write(fd, remaining):]
        os.fsync(fd)
        return record
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
