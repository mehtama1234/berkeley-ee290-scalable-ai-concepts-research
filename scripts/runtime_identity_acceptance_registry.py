"""Append-only registry for renewed signed runtime-identity acceptance receipts."""
from __future__ import annotations

from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat

from scripts.decision_review_approval_registry import MAX_REGISTRY_BYTES, canonical_digest, validate_registry
from scripts.decision_review_registry_checkpoint import read_file

EVENT = "runtime_identity_acceptance_reviewed"


def reconcile_registry(path: Path, *, environment_id: str | None = None) -> dict:
    raw = read_file(path, MAX_REGISTRY_BYTES) if Path(path).exists() else b""
    records = validate_registry(raw)
    selected = [item for item in records if item.get("event") == EVENT
                and (environment_id is None or item.get("environment_id") == environment_id)]
    seen_digests, seen_ids = set(), set()
    previous = None
    for sequence, item in enumerate(selected, 1):
        digest, receipt_id = item.get("receipt_sha256"), item.get("acceptance_id")
        if (not isinstance(digest, str) or digest in seen_digests
                or not isinstance(receipt_id, str) or receipt_id in seen_ids):
            raise ValueError("runtime_identity_acceptance_registry_duplicate_or_invalid_receipt")
        if item.get("supersession_sequence") != sequence or item.get("supersedes_receipt_sha256") != previous:
            raise ValueError("runtime_identity_acceptance_registry_supersession_chain_invalid")
        previous = digest
        seen_digests.add(digest)
        seen_ids.add(receipt_id)
    head = selected[-1] if selected else None
    return {"registry_sha256": hashlib.sha256(raw).hexdigest(), "entry_count": len(records),
            "acceptance_count": len(selected), "head_sequence": head["supersession_sequence"] if head else None,
            "head_receipt_sha256": head["receipt_sha256"] if head else None,
            "head_entry_sha256": head["entry_sha256"] if head else None,
            "reviewer_ids": sorted({item["reviewer_id"] for item in selected if isinstance(item.get("reviewer_id"), str)}),
            "hash_chain_verified": True, "authorization_changed": False,
            "production_access_granted": False}


def append_acceptance(path: Path, report: dict) -> dict:
    if (report.get("status") != "verified_operator_acceptance"
            or report.get("signature_verified") is not True
            or report.get("operator_acceptance_verified") is not True
            or report.get("production_access_granted") is not False
            or report.get("authorization_changed") is not False):
        raise ValueError("only_current_signed_non_authorizing_acceptance_receipts_may_be_indexed")
    path = Path(path).absolute()
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("runtime_identity_acceptance_registry_symlink_rejected")
    parent = path.parent.stat()
    if not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode) & 0o022 or parent.st_uid not in {0, os.geteuid()}:
        raise ValueError("runtime_identity_acceptance_registry_parent_permissions_invalid")
    fd = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o077:
            raise ValueError("runtime_identity_acceptance_registry_file_permissions_invalid")
        os.lseek(fd, 0, os.SEEK_SET)
        chunks, total = [], 0
        while True:
            chunk = os.read(fd, min(65536, MAX_REGISTRY_BYTES + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > MAX_REGISTRY_BYTES:
                raise ValueError("runtime_identity_acceptance_registry_too_large")
        raw = b"".join(chunks)
        records = validate_registry(raw)
        history = [item for item in records if item.get("event") == EVENT
                   and item.get("environment_id") == report["environment_id"]]
        receipt_sha = report["receipt_sha256"]
        if any(item.get("receipt_sha256") == receipt_sha for item in history):
            raise ValueError("runtime_identity_acceptance_receipt_already_indexed")
        if any(item.get("acceptance_id") == report["acceptance_id"] for item in history):
            raise ValueError("runtime_identity_acceptance_id_already_indexed")
        expected_sequence = len(history) + 1
        expected_previous = history[-1]["receipt_sha256"] if history else None
        if report["sequence"] != expected_sequence or report["supersedes_receipt_sha256"] != expected_previous:
            raise ValueError("runtime_identity_acceptance_must_supersede_current_head")
        unsigned = {"sequence": len(records) + 1, "event": EVENT,
                    "environment_id": report["environment_id"],
                    "acceptance_id": report["acceptance_id"], "receipt_sha256": receipt_sha,
                    "supersession_sequence": report["sequence"],
                    "supersedes_receipt_sha256": report["supersedes_receipt_sha256"],
                    "reviewer_id": report["reviewer_id"], "issuer": report["issuer"],
                    "jwks_url": report["jwks_url"], "audience": report["audience"],
                    "discovery_sha256": report["discovery_sha256"], "jwks_sha256": report["jwks_sha256"],
                    "expires_at": report["review_expires_at"],
                    "recorded_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                    "previous_entry_sha256": records[-1]["entry_sha256"] if records else None,
                    "authorization_changed": False, "production_access_granted": False}
        record = {**unsigned, "entry_sha256": canonical_digest(unsigned)}
        encoded = (json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()
        if total + len(encoded) > MAX_REGISTRY_BYTES:
            raise ValueError("runtime_identity_acceptance_registry_capacity_exceeded")
        remaining = memoryview(encoded)
        while remaining:
            remaining = remaining[os.write(fd, remaining):]
        os.fsync(fd)
        return record
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def verify_current_receipt(path: Path, report: dict) -> dict:
    chain = reconcile_registry(path, environment_id=report["environment_id"])
    if (chain["head_sequence"] != report["sequence"]
            or chain["head_receipt_sha256"] != report["receipt_sha256"]):
        raise ValueError("runtime_identity_acceptance_is_not_registry_head")
    return chain


def acknowledgement_head_status(path: Path, *, environment_id: str, receipt_sha256: str) -> dict:
    """Compare a verified deployment acknowledgment's acceptance pin with its indexed head."""
    chain = reconcile_registry(path, environment_id=environment_id)
    matches = bool(chain["head_receipt_sha256"] and chain["head_receipt_sha256"] == receipt_sha256)
    return {
        "status": "current" if matches else "stale",
        "registry_sha256": chain["registry_sha256"],
        "registry_sequence": chain["head_sequence"],
        "head_receipt_sha256": chain["head_receipt_sha256"],
        "matches_current_head": matches,
    }
