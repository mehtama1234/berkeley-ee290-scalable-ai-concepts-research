"""Append and reconcile signed recovery reviews for acceptance-registry runtime pins."""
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

EVENT = "runtime_identity_acceptance_pin_recovery_reviewed"


class _VerifiedRecoveryReview(dict):
    """In-process capability returned only by the signed receipt verifier."""



def reconcile_registry(path: Path, *, environment_id: str, now: datetime | None = None) -> dict:
    raw = read_file(path, MAX_REGISTRY_BYTES) if Path(path).exists() else b""
    records = validate_registry(raw)
    selected = [item for item in records if item.get("event") == EVENT
                and item.get("environment_id") == environment_id]
    seen_digests, seen_ids = set(), set()
    previous = None
    previous_reviewer = None
    head = None
    for sequence, item in enumerate(selected, 1):
        digest, receipt_id = item.get("receipt_sha256"), item.get("receipt_id")
        decision = item.get("review_decision")
        if (not isinstance(digest, str) or digest in seen_digests
                or not isinstance(receipt_id, str) or receipt_id in seen_ids
                or decision not in {"authorize", "revoke"}
                or not isinstance(item.get("reviewer_id"), str) or not item["reviewer_id"].strip()):
            raise ValueError("pin_recovery_registry_duplicate_or_invalid_receipt")
        if item.get("review_sequence") != sequence or item.get("supersedes_receipt_sha256") != previous:
            raise ValueError("pin_recovery_registry_supersession_chain_invalid")
        if sequence > 1 and item.get("reviewer_id") == previous_reviewer:
            raise ValueError("pin_recovery_successor_requires_distinct_reviewer")
        if decision == "revoke" and sequence == 1:
            raise ValueError("pin_recovery_first_review_cannot_revoke_missing_predecessor")
        previous = digest
        previous_reviewer = item.get("reviewer_id")
        seen_digests.add(digest)
        seen_ids.add(receipt_id)
        head = item
    instant = now or datetime.now(timezone.utc)
    head_expiry = datetime.fromisoformat(head["expires_at"].replace("Z", "+00:00")) if head else None
    live = bool(head and head_expiry and head_expiry.tzinfo and instant < head_expiry)
    status = "not_reviewed" if head is None else (
        "revoked" if head["review_decision"] == "revoke" else "current" if live else "expired"
    )
    return {
        "registry_sha256": hashlib.sha256(raw).hexdigest(),
        "entry_count": len(records), "review_count": len(selected),
        "head_sequence": head["review_sequence"] if head else None,
        "head_receipt_sha256": head["receipt_sha256"] if head else None,
        "head_reviewer_id": head["reviewer_id"] if head else None,
        "head_expires_at": head["expires_at"] if head else None,
        "head_decision": head["review_decision"] if head else None,
        "head_status": status,
        "current_recovery_authorized": bool(head and live and head["review_decision"] == "authorize"),
        "hash_chain_verified": True, "authorization_changed": False,
        "production_access_granted": False,
    }


def append_review(path: Path, report: dict) -> dict:
    if type(report) is not _VerifiedRecoveryReview:
        raise ValueError("pin_recovery_registry_requires_verified_receipt_report")
    return _append_review_record(path, report)


def _append_review_record(path: Path, report: dict) -> dict:
    if (report.get("status") not in {"verified_pin_recovery_review", "verified_pin_recovery_revocation"}
            or report.get("signature_verified") is not True
            or report.get("distinct_reviewer_verified") is not True
            or report.get("authorization_changed") is not False
            or report.get("production_access_granted") is not False):
        raise ValueError("only_verified_non_authorizing_pin_recovery_reviews_may_be_indexed")
    expected_status = ("verified_pin_recovery_review" if report.get("review_decision") == "authorize"
                       else "verified_pin_recovery_revocation")
    if report.get("status") != expected_status:
        raise ValueError("pin_recovery_review_decision_status_mismatch")
    path = Path(path).absolute()
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("pin_recovery_registry_symlink_rejected")
    parent = path.parent.stat()
    if (not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode) & 0o022
            or parent.st_uid not in {0, os.geteuid()}):
        raise ValueError("pin_recovery_registry_parent_permissions_invalid")
    fd = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o077:
            raise ValueError("pin_recovery_registry_file_permissions_invalid")
        os.lseek(fd, 0, os.SEEK_SET)
        chunks, total = [], 0
        while True:
            chunk = os.read(fd, min(65536, MAX_REGISTRY_BYTES + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > MAX_REGISTRY_BYTES:
                raise ValueError("pin_recovery_registry_too_large")
        raw = b"".join(chunks)
        records = validate_registry(raw)
        history = [item for item in records if item.get("event") == EVENT
                   and item.get("environment_id") == report["environment_id"]]
        if any(item.get("receipt_sha256") == report["receipt_sha256"] for item in history):
            raise ValueError("pin_recovery_receipt_already_indexed")
        if any(item.get("receipt_id") == report["receipt_id"] for item in history):
            raise ValueError("pin_recovery_receipt_id_already_indexed")
        sequence = len(history) + 1
        predecessor = history[-1]["receipt_sha256"] if history else None
        if report["sequence"] != sequence or report["supersedes_receipt_sha256"] != predecessor:
            raise ValueError("pin_recovery_review_must_supersede_current_environment_head")
        if history and report["reviewer_id"] == history[-1]["reviewer_id"]:
            raise ValueError("pin_recovery_successor_requires_distinct_reviewer")
        if report["review_decision"] == "revoke" and not history:
            raise ValueError("pin_recovery_first_review_cannot_revoke_missing_predecessor")
        unsigned = {
            "sequence": len(records) + 1, "event": EVENT,
            "environment_id": report["environment_id"], "receipt_id": report["receipt_id"],
            "receipt_sha256": report["receipt_sha256"], "review_sequence": report["sequence"],
            "supersedes_receipt_sha256": report["supersedes_receipt_sha256"],
            "reviewer_id": report["reviewer_id"], "review_decision": report["review_decision"],
            "recovery_reason": report["recovery_reason"],
            "previous_pin_sha256": report["previous_pin_sha256"],
            "registry_sha256": report["registry_sha256"],
            "checkpoint_sha256": report["checkpoint_sha256"],
            "checkpoint_sequence": report["checkpoint_sequence"],
            "acceptance_sequence": report["acceptance_sequence"],
            "acceptance_receipt_sha256": report["acceptance_receipt_sha256"],
            "expires_at": report["expires_at"],
            "recorded_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "previous_entry_sha256": records[-1]["entry_sha256"] if records else None,
            "authorization_changed": False, "production_access_granted": False,
        }
        record = {**unsigned, "entry_sha256": canonical_digest(unsigned)}
        encoded = (json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()
        if total + len(encoded) > MAX_REGISTRY_BYTES:
            raise ValueError("pin_recovery_registry_capacity_exceeded")
        remaining = memoryview(encoded)
        while remaining:
            remaining = remaining[os.write(fd, remaining):]
        os.fsync(fd)
        return record
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)
