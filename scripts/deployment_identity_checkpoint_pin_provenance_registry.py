"""Append and reconcile deployment-owner pin-provenance attestations."""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import stat
from datetime import datetime, timezone

from scripts.decision_review_approval_registry import MAX_REGISTRY_BYTES, canonical_digest, validate_registry
from scripts.decision_review_registry_checkpoint import read_file

EVENT = "deployment_identity_checkpoint_pin_provenance_reviewed"


def _read_registry(path: Path) -> bytes:
    return read_file(path, MAX_REGISTRY_BYTES) if Path(path).exists() else b""


def reconcile_registry(path: Path) -> dict:
    raw = _read_registry(path)
    records = validate_registry(raw)
    selected = [item for item in records if item.get("event") == EVENT]
    seen_digests, seen_ids = set(), set()
    previous = None
    previous_configuration_manifest = None
    for sequence, item in enumerate(selected, 1):
        digest = item.get("attestation_sha256")
        attestation_id = item.get("attestation_id")
        if not isinstance(digest, str) or digest in seen_digests or not isinstance(attestation_id, str) or attestation_id in seen_ids:
            raise ValueError("pin_provenance_registry_duplicate_or_invalid_attestation")
        if item.get("attestation_sequence") != sequence or item.get("supersedes_attestation_sha256") != previous:
            raise ValueError("pin_provenance_registry_supersession_chain_invalid")
        if (item.get("configuration_authority_signature_verified") is not True
                or not isinstance(item.get("configuration_authority_owner"), str)
                or not re.fullmatch(r"[0-9a-f]{64}", str(item.get("configuration_authority_key_id", "")))
                or not re.fullmatch(r"[0-9a-f]{64}", str(item.get("configuration_authority_trust_manifest_sha256", "")))):
            raise ValueError("pin_provenance_registry_configuration_authority_evidence_missing")
        # A policy digest change is an explicit transition in the append-only sequence.
        seen_digests.add(digest)
        seen_ids.add(attestation_id)
        previous = digest
        previous_configuration_manifest = item["configuration_authority_trust_manifest_sha256"]
    head = selected[-1] if selected else None
    return {
        "registry_sha256": hashlib.sha256(raw).hexdigest(), "registry_entry_count": len(records),
        "attestation_count": len(selected), "head_sequence": head["attestation_sequence"] if head else None,
        "head_attestation_sha256": head["attestation_sha256"] if head else None,
        "head_entry_sha256": head["entry_sha256"] if head else None,
        "head_configuration_authority_key_id": head["configuration_authority_key_id"] if head else None,
        "head_configuration_trust_manifest_sha256": head["configuration_authority_trust_manifest_sha256"] if head else None,
        "configuration_policy_rotation_count": sum(
            1 for previous, current in zip(selected, selected[1:])
            if previous.get("configuration_authority_trust_manifest_sha256") != current.get("configuration_authority_trust_manifest_sha256")
        ),
        "hash_chain_verified": True,
    }


def append_attestation(path: Path, verification: dict) -> dict:
    if (verification.get("valid_attestation_signature") is not True
            or verification.get("configuration_authority_signature_verified") is not True
            or verification.get("authorization_changed") is not False
            or verification.get("production_access_granted") is not False):
        raise ValueError("only_verified_non_authorizing_pin_provenance_attestations_may_be_indexed")
    path = Path(path).absolute()
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("pin_provenance_registry_symlink_rejected")
    parent = path.parent.stat()
    if not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode) & 0o022 or parent.st_uid not in {0, os.geteuid()}:
        raise ValueError("pin_provenance_registry_parent_permissions_invalid")
    fd = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o077:
            raise ValueError("pin_provenance_registry_file_permissions_invalid")
        os.lseek(fd, 0, os.SEEK_SET)
        chunks, total = [], 0
        while True:
            part = os.read(fd, min(65536, MAX_REGISTRY_BYTES + 1 - total))
            if not part:
                break
            chunks.append(part)
            total += len(part)
            if total > MAX_REGISTRY_BYTES:
                raise ValueError("pin_provenance_registry_too_large")
        raw = b"".join(chunks)
        records = validate_registry(raw)
        history = [item for item in records if item.get("event") == EVENT]
        digest = verification["attestation_sha256"]
        if any(item.get("attestation_sha256") == digest for item in history):
            raise ValueError("pin_provenance_attestation_already_indexed")
        if any(item.get("attestation_id") == verification["attestation_id"] for item in history):
            raise ValueError("pin_provenance_attestation_id_already_indexed")
        expected_sequence = len(history) + 1
        expected_prior = history[-1]["attestation_sha256"] if history else None
        if (verification["attestation_sequence"] != expected_sequence
                or verification["supersedes_attestation_sha256"] != expected_prior):
            raise ValueError("pin_provenance_attestation_must_supersede_current_head")
        unsigned = {
            "sequence": len(records) + 1, "event": EVENT,
            "attestation_id": verification["attestation_id"], "attestation_sha256": digest,
            "attestation_sequence": verification["attestation_sequence"],
            "supersedes_attestation_sha256": verification["supersedes_attestation_sha256"],
            "configuration_authority_signature_verified": True,
            "configuration_authority_key_id": verification["configuration_authority_key_id"],
            "configuration_authority_trust_manifest_sha256": verification["configuration_authority_trust_manifest_sha256"],
            "configuration_authority_owner": verification["configuration_authority_owner"],
            "reviewer_id": verification["reviewer_id"], "pin_file_sha256": verification["pin_file_sha256"],
            "anchor_sequence": verification["anchor_sequence"],
            "anchor_receipt_sha256": verification["anchor_receipt_sha256"],
            "expires_at": verification["expires_at"],
            "recorded_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "previous_entry_sha256": records[-1]["entry_sha256"] if records else None,
            "authorization_changed": False, "production_access_granted": False,
        }
        record = {**unsigned, "entry_sha256": canonical_digest(unsigned)}
        encoded = (json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()
        if total + len(encoded) > MAX_REGISTRY_BYTES:
            raise ValueError("pin_provenance_registry_capacity_exceeded")
        view = memoryview(encoded)
        while view:
            view = view[os.write(fd, view):]
        os.fsync(fd)
        return record
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
