"""Append and reconcile signed recovery-registry pin provenance decisions."""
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

EVENT = "runtime_identity_acceptance_recovery_registry_pin_provenance_reviewed"


class _VerifiedPinProvenance(dict):
    """Capability object returned only by the detached signature verifier."""


def reconcile_registry(path: Path, *, now: datetime | None = None) -> dict:
    raw = read_file(path, MAX_REGISTRY_BYTES) if Path(path).exists() else b""
    records = validate_registry(raw)
    history = [item for item in records if item.get("event") == EVENT]
    ids, digests = set(), set()
    prior = None
    prior_reviewer = None
    for sequence, item in enumerate(history, 1):
        digest, receipt_id = item.get("receipt_sha256"), item.get("receipt_id")
        decision = item.get("review_decision")
        if (not isinstance(digest, str) or digest in digests or not isinstance(receipt_id, str) or receipt_id in ids
                or decision not in {"authorize", "revoke"} or not isinstance(item.get("reviewer_id"), str)):
            raise ValueError("recovery_pin_provenance_registry_duplicate_or_invalid_review")
        if item.get("review_sequence") != sequence or item.get("supersedes_receipt_sha256") != prior:
            raise ValueError("recovery_pin_provenance_registry_supersession_chain_invalid")
        if sequence > 1 and item["reviewer_id"] == prior_reviewer:
            raise ValueError("recovery_pin_provenance_successor_requires_distinct_reviewer")
        prior, prior_reviewer = digest, item["reviewer_id"]
        ids.add(receipt_id); digests.add(digest)
    head = history[-1] if history else None
    instant = now or datetime.now(timezone.utc)
    expiry = datetime.fromisoformat(head["expires_at"].replace("Z", "+00:00")) if head else None
    active = bool(head and expiry and expiry.tzinfo and instant < expiry)
    status = "not_reviewed" if not head else "revoked" if head["review_decision"] == "revoke" else "current" if active else "expired"
    return {"registry_sha256": hashlib.sha256(raw).hexdigest(), "entry_count": len(records),
            "review_count": len(history), "head_sequence": head["review_sequence"] if head else None,
            "head_receipt_sha256": head["receipt_sha256"] if head else None,
            "head_decision": head["review_decision"] if head else None,
            "head_reviewer_id": head["reviewer_id"] if head else None,
            "head_expires_at": head["expires_at"] if head else None,
            "head_status": status, "current_authorized": bool(head and status == "current"),
            "hash_chain_verified": True, "production_access_granted": False}


def append_review(path: Path, verification: dict) -> dict:
    if type(verification) is not _VerifiedPinProvenance:
        raise ValueError("recovery_pin_provenance_registry_requires_verified_report")
    path = Path(path).absolute()
    cursor = Path(path.anchor)
    for part in path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("recovery_pin_provenance_registry_symlink_rejected")
    parent = path.parent.stat()
    if not stat.S_ISDIR(parent.st_mode) or stat.S_IMODE(parent.st_mode) & 0o022 or parent.st_uid not in {0, os.geteuid()}:
        raise ValueError("recovery_pin_provenance_registry_parent_permissions_invalid")
    fd = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o077:
            raise ValueError("recovery_pin_provenance_registry_file_permissions_invalid")
        os.lseek(fd, 0, os.SEEK_SET)
        chunks, total = [], 0
        while True:
            part = os.read(fd, min(65536, MAX_REGISTRY_BYTES + 1 - total))
            if not part: break
            chunks.append(part); total += len(part)
            if total > MAX_REGISTRY_BYTES: raise ValueError("recovery_pin_provenance_registry_too_large")
        raw = b"".join(chunks); records = validate_registry(raw)
        history = [item for item in records if item.get("event") == EVENT]
        expected_sequence = len(history) + 1
        expected_prior = history[-1]["receipt_sha256"] if history else None
        if verification["review_sequence"] != expected_sequence or verification["supersedes_receipt_sha256"] != expected_prior:
            raise ValueError(f"recovery_pin_provenance_must_supersede_current_head_expected_{expected_sequence}_{expected_prior}_got_{verification['review_sequence']}_{verification['supersedes_receipt_sha256']}")
        if history and verification["reviewer_id"] == history[-1]["reviewer_id"]:
            raise ValueError("recovery_pin_provenance_successor_requires_distinct_reviewer")
        if any(item["receipt_id"] == verification["receipt_id"] or item["receipt_sha256"] == verification["receipt_sha256"] for item in history):
            raise ValueError("recovery_pin_provenance_receipt_already_indexed")
        unsigned = {"sequence": len(records)+1, "event": EVENT,
            "receipt_id": verification["receipt_id"], "receipt_sha256": verification["receipt_sha256"],
            "review_sequence": verification["review_sequence"],
            "supersedes_receipt_sha256": verification["supersedes_receipt_sha256"],
            "review_decision": verification["review_decision"], "reviewer_id": verification["reviewer_id"],
            "configuration_authority_owner": verification["configuration_authority_owner"],
            "configuration_authority_key_id": verification["configuration_authority_key_id"],
            "expires_at": verification["expires_at"], "recorded_at": datetime.now(timezone.utc).isoformat().replace("+00:00","Z"),
            "previous_entry_sha256": records[-1]["entry_sha256"] if records else None,
            "authorization_changed": False,"production_access_granted":False}
        record={**unsigned,"entry_sha256":canonical_digest(unsigned)}
        encoded=(json.dumps(record,sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\n").encode()
        if total+len(encoded)>MAX_REGISTRY_BYTES: raise ValueError("recovery_pin_provenance_registry_capacity_exceeded")
        view=memoryview(encoded)
        while view: view=view[os.write(fd,view):]
        os.fsync(fd)
        return record
    finally:
        fcntl.flock(fd,fcntl.LOCK_UN); os.close(fd)


def verify_provenance_checkpoint(*, registry_path: Path, checkpoint_path: Path,
                                 signature_path: Path, public_key_path: Path,
                                 trust_manifest_path: Path, trust_manifest_sha256: str,
                                 previous_checkpoint_path: Path | None = None,
                                 previous_signature_path: Path | None = None,
                                 previous_public_key_path: Path | None = None,
                                 previous_trust_manifest_path: Path | None = None,
                                 previous_trust_manifest_sha256: str | None = None) -> dict:
    from scripts.decision_review_registry_checkpoint import load_checkpoint, verify_checkpoint
    previous=(previous_checkpoint_path,previous_signature_path,previous_public_key_path,previous_trust_manifest_path)
    if any(previous) and not all(previous):
        raise ValueError("recovery_pin_provenance_checkpoint_predecessor_inputs_incomplete")
    signer=verify_checkpoint(checkpoint_path,signature_path,public_key_path,registry_path,
                             trust_manifest_path,trust_manifest_sha256)
    checkpoint=load_checkpoint(checkpoint_path)
    chain=reconcile_registry(registry_path)
    if checkpoint["registry_sha256"] != chain["registry_sha256"] or checkpoint["entry_count"] != chain["entry_count"]:
        raise ValueError("recovery_pin_provenance_checkpoint_does_not_cover_current_registry")
    succession="not_provided"; previous_sequence=None
    if all(previous):
        verify_checkpoint(previous_checkpoint_path,previous_signature_path,previous_public_key_path,
                          registry_path,previous_trust_manifest_path,
                          previous_trust_manifest_sha256 or trust_manifest_sha256)
        prior=load_checkpoint(previous_checkpoint_path)
        if checkpoint["sequence"] != prior["sequence"]+1 or checkpoint["previous_checkpoint_sha256"] != prior["checkpoint_sha256"]:
            raise ValueError("recovery_pin_provenance_checkpoint_successor_link_invalid")
        if checkpoint["entry_count"] <= prior["entry_count"]:
            raise ValueError("recovery_pin_provenance_checkpoint_no_registry_progress")
        succession="verified_successor"; previous_sequence=prior["sequence"]
    return {"status":"verified_current","checkpoint_sha256":checkpoint["checkpoint_sha256"],
            "checkpoint_sequence":checkpoint["sequence"],"checkpoint_owner_id":checkpoint["checkpoint_owner_id"],
            "checkpoint_signer_key_id":signer["checkpoint_signer_key_id"],
            "registry_sha256":chain["registry_sha256"],"registry_entry_count":chain["entry_count"],
            "head_sequence":chain["head_sequence"],"head_receipt_sha256":chain["head_receipt_sha256"],
            "head_decision":chain["head_decision"],"head_reviewer_id":chain["head_reviewer_id"],
            "head_expires_at":chain["head_expires_at"],"head_status":chain["head_status"],
            "current_authorized":chain["current_authorized"],"checkpoint_succession_status":succession,
            "previous_checkpoint_sequence":previous_sequence,"checkpoint_signature_verified":True,
            "authorization_changed":False,"production_access_granted":False}
