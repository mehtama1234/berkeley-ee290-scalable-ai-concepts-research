"""Append and reconcile verified deployment identity acknowledgements in hash-chain order."""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
from pathlib import Path
import stat
from datetime import datetime, timezone

from scripts.decision_review_approval_registry import MAX_REGISTRY_BYTES, canonical_digest, validate_registry
from scripts.decision_review_registry_checkpoint import read_file

EVENT = "deployment_identity_configuration_acknowledgement_imported"


def _environment_history(records: list[dict], environment_id: str) -> tuple[list[dict], list[dict]]:
    selected = [item for item in records if item.get("event") == EVENT
                and item.get("subject", {}).get("environment_id") == environment_id]
    by_receipt = {}
    for item in selected:
        receipt_sha = item.get("receipt_sha256")
        if not isinstance(receipt_sha, str) or receipt_sha in by_receipt:
            raise ValueError("deployment_acknowledgement_receipt_digest_invalid_or_duplicate")
        by_receipt[receipt_sha] = item
    superseded = set()
    for item in selected:
        subject = item["subject"]
        prior = subject.get("supersedes_receipt_sha256")
        if prior is None:
            continue
        target = by_receipt.get(prior)
        if target is None or target["sequence"] >= item["sequence"]:
            raise ValueError("deployment_acknowledgement_supersession_target_invalid")
        if prior in superseded:
            raise ValueError("deployment_acknowledgement_supersession_fork_detected")
        if target.get("subject", {}).get("issuer") != subject.get("issuer"):
            raise ValueError("deployment_acknowledgement_supersession_issuer_mismatch")
        superseded.add(prior)
    heads = [item for item in selected if item["receipt_sha256"] not in superseded]
    if len(heads) > 1:
        raise ValueError("deployment_acknowledgement_registry_has_multiple_heads")
    if selected and sum(item["subject"].get("supersedes_receipt_sha256") is None for item in selected) != 1:
        raise ValueError("deployment_acknowledgement_registry_root_count_invalid")
    return selected, heads


def append_acknowledgement(index_path: Path, verified: dict) -> dict:
    if (verified.get("valid_receipt") is not True
            or verified.get("receipt_type") != "deployment_identity_configuration_acknowledgement"
            or verified.get("authorization_changed") is not False
            or verified.get("production_access_granted") is not False
            or verified.get("acknowledgement_current") is not True):
        raise ValueError("only_current_verified_platform_acknowledgements_may_be_indexed")
    index_path = Path(index_path).absolute()
    cursor = Path(index_path.anchor)
    for part in index_path.parts[1:]:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("deployment_acknowledgement_index_symlink_rejected")
    parent_stat = index_path.parent.stat()
    if (not stat.S_ISDIR(parent_stat.st_mode) or stat.S_IMODE(parent_stat.st_mode) & 0o022
            or parent_stat.st_uid not in {0, os.geteuid()}):
        raise ValueError("deployment_acknowledgement_index_parent_permissions_invalid")
    fd = os.open(index_path, os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or stat.S_IMODE(info.st_mode) & 0o077:
            raise ValueError("deployment_acknowledgement_index_file_invalid")
        os.lseek(fd, 0, os.SEEK_SET)
        chunks, total = [], 0
        while True:
            data = os.read(fd, min(65536, MAX_REGISTRY_BYTES + 1 - total))
            if not data:
                break
            chunks.append(data)
            total += len(data)
            if total > MAX_REGISTRY_BYTES:
                raise ValueError("deployment_acknowledgement_index_too_large")
        records = validate_registry(b"".join(chunks))
        if any(item.get("receipt_sha256") == verified["receipt_sha256"] for item in records):
            raise ValueError("deployment_acknowledgement_already_indexed")
        if any(item.get("receipt_id") == verified["receipt_id"] for item in records if item.get("event") == EVENT):
            raise ValueError("deployment_acknowledgement_receipt_id_already_indexed")
        environment_records, heads = _environment_history(records, verified["environment_id"])
        superseded = {item.get("subject", {}).get("supersedes_receipt_sha256") for item in environment_records
                      if item.get("subject", {}).get("supersedes_receipt_sha256")}
        prior = verified.get("supersedes_receipt_sha256")
        if not environment_records and prior is not None:
            raise ValueError("deployment_acknowledgement_supersession_target_missing")
        if environment_records and (len(heads) != 1 or prior != heads[0].get("receipt_sha256")):
            raise ValueError("deployment_acknowledgement_must_supersede_current_environment_head")
        if prior is not None:
            target = next((item for item in environment_records if item.get("receipt_sha256") == prior), None)
            if target is None:
                raise ValueError("deployment_acknowledgement_supersession_target_not_in_environment")
            if target.get("subject", {}).get("issuer") != verified["issuer"]:
                raise ValueError("deployment_acknowledgement_supersession_issuer_mismatch")
            if prior in superseded:
                raise ValueError("deployment_acknowledgement_target_already_superseded")
        subject = {
            "environment_id": verified["environment_id"], "reviewer_id": verified["reviewer_id"],
            "issuer": verified["issuer"], "jwks_url": verified["jwks_url"],
            "audience": verified["audience"],
            "deployment_trust_manifest_sha256": verified["deployment_trust_manifest_sha256"],
            "runtime_identity_acceptance_receipt_sha256": verified["runtime_identity_acceptance_receipt_sha256"],
            "expires_at": verified["expires_at"],
            "supersedes_receipt_sha256": prior,
            "authorization_changed": False, "production_access_granted": False,
        }
        unsigned = {
            "sequence": len(records) + 1, "event": EVENT,
            "receipt_type": verified["receipt_type"], "receipt_id": verified["receipt_id"],
            "receipt_sha256": verified["receipt_sha256"], "subject": subject,
            "trust_manifest_sha256": verified["trust_manifest_sha256"],
            "recorded_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "previous_entry_sha256": records[-1]["entry_sha256"] if records else None,
            "authorization_changed": False, "production_access_granted": False,
        }
        record = {**unsigned, "entry_sha256": canonical_digest(unsigned)}
        encoded = (json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()
        if total + len(encoded) > MAX_REGISTRY_BYTES:
            raise ValueError("deployment_acknowledgement_index_capacity_exceeded")
        remaining = memoryview(encoded)
        while remaining:
            remaining = remaining[os.write(fd, remaining):]
        os.fsync(fd)
        return record
    finally:
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def reconcile_acknowledgement(index_path: Path, *, environment_id: str,
                              receipt_sha256: str | None = None,
                              now: datetime | None = None) -> dict:
    raw = read_file(index_path, MAX_REGISTRY_BYTES) if Path(index_path).exists() else b""
    records = validate_registry(raw)
    selected, heads = _environment_history(records, environment_id)
    indexed = next((item for item in selected if item.get("receipt_sha256") == receipt_sha256), None) if receipt_sha256 else None
    head = heads[0] if heads else None
    if receipt_sha256 and indexed is None:
        status = "not_indexed"
    elif indexed is not None and head is not None and indexed["receipt_sha256"] != head["receipt_sha256"]:
        status = "superseded"
    elif head is not None:
        expires = datetime.fromisoformat(head["subject"]["expires_at"].replace("Z", "+00:00"))
        status = "indexed_current" if (now or datetime.now(timezone.utc)) < expires else "indexed_expired"
    else:
        status = "not_indexed"
    return {
        "status": status,
        "registry_sha256": hashlib.sha256(raw).hexdigest(),
        "entry_count": len(selected),
        "latest_sequence": head["sequence"] if head else None,
        "latest_receipt_sha256": head["receipt_sha256"] if head else None,
        "selected_receipt_sha256": receipt_sha256,
        "selected_sequence": indexed["sequence"] if indexed else None,
        "hash_chain_verified": True,
        "registry_checkpoint_verified": False,
        "authorization_changed": False,
        "production_access_granted": False,
    }
