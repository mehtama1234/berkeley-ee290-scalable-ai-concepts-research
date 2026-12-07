#!/usr/bin/env python3
"""Verify packet digest and the included restore acceptance audit event hashes."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.common.strict_json import decode_unique_json
from app.backend.production_gates import RESTORE_ACCEPTANCE_STAGES


def _canonical_digest(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _audit_event_digest(value: object) -> str:
    # Match DecisionRecordStore._append_audit's default ensure_ascii=True encoding.
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def verify_packet(packet: object) -> dict:
    if not isinstance(packet, dict) or packet.get("schema_version") != 1:
        raise ValueError("unsupported restore acceptance packet schema")
    if packet.get("packet_type") != "aetherstack.restore_acceptance":
        raise ValueError("unexpected restore acceptance packet type")
    expected_packet_hash = packet.get("packet_sha256")
    if not isinstance(expected_packet_hash, str) or len(expected_packet_hash) != 64:
        raise ValueError("packet SHA-256 is missing or malformed")
    without_hash = {key: value for key, value in packet.items() if key != "packet_sha256"}
    if _canonical_digest(without_hash) != expected_packet_hash:
        raise ValueError("packet SHA-256 mismatch")

    restore_id, tenant_id = packet.get("restore_id"), packet.get("tenant_id")
    events = packet.get("events")
    if not isinstance(restore_id, str) or not isinstance(tenant_id, str) or not isinstance(events, list):
        raise ValueError("packet identity or event list is malformed")
    previous_id = 0
    previous_hash_by_id: dict[int, str] = {}
    latest: dict[str, str] = {}
    for event in events:
        if not isinstance(event, dict):
            raise ValueError("event is malformed")
        audit_id, details, audit = event.get("audit_id"), event.get("details"), event.get("audit")
        if (not isinstance(audit_id, int) or audit_id <= previous_id or not isinstance(details, dict)
                or not isinstance(audit, dict)):
            raise ValueError("event sequence or audit proof is malformed")
        previous_id = audit_id
        if details.get("restore_id") != restore_id or not isinstance(details.get("stage"), str):
            raise ValueError("event is bound to a different restore instance")
        if event.get("restore_id") != restore_id or event.get("stage") != details.get("stage"):
            raise ValueError("event summary does not match its audit details")
        if event.get("tenant_id") != tenant_id or event.get("action") != "workbench_restore.acceptance":
            raise ValueError("event is outside the packet tenant/action scope")
        if event.get("record_id") != restore_id:
            raise ValueError("event record binding does not match the restore ID")
        if any(event.get(key) != details.get(key) for key in (
            "status", "rationale", "review_scope", "evidence_reference", "evidence_sha256",
            "authorization_role",
        )):
            raise ValueError("event summary does not match its original audit details")
        hash_input = {
            "audit_id": audit_id,
            "occurred_at": event.get("occurred_at"),
            "actor_sub": event.get("actor_sub"),
            "tenant_id": tenant_id,
            "action": "workbench_restore.acceptance",
            "record_id": restore_id,
            "previous_hash": audit.get("previous_hash"),
            "details": details,
        }
        computed = _audit_event_digest(hash_input)
        if computed != audit.get("event_hash"):
            raise ValueError(f"audit event hash mismatch at event {audit_id}")
        if audit_id - 1 in previous_hash_by_id and audit.get("previous_hash") != previous_hash_by_id[audit_id - 1]:
            raise ValueError(f"audit chain link mismatch at event {audit_id}")
        previous_hash_by_id[audit_id] = audit["event_hash"]
        latest[event["stage"]] = event["status"]

    stages = packet.get("stages")
    if not isinstance(stages, dict):
        raise ValueError("stage summary is malformed")
    if set(stages) != set(RESTORE_ACCEPTANCE_STAGES):
        raise ValueError("stage summary does not contain the required recovery stages")
    for stage, summary in stages.items():
        status = latest.get(stage, "open")
        if not isinstance(summary, dict) or summary.get("status") != status:
            raise ValueError(f"latest stage summary mismatch for {stage}")
    complete = bool(stages) and all(value.get("status") == "accepted" for value in stages.values())
    if packet.get("owner_checklist_complete") is not complete:
        raise ValueError("owner checklist summary mismatch")
    authorization = packet.get("authorization")
    if not isinstance(authorization, dict) or authorization.get("production_access_granted") is not False \
            or authorization.get("held_out_execution_authorized") is not False:
        raise ValueError("packet must keep production and held-out authorization false")
    recovery_semantics = packet.get("recovery_semantics")
    if not isinstance(recovery_semantics, dict) or any(recovery_semantics.get(key) is not False for key in (
        "checklist_completion_is_live_cutover_approval", "acceptance_events_performed_restore",
        "live_cutover_authorized",
    )):
        raise ValueError("restore acceptance must not be interpreted as live cutover approval")
    integrity = packet.get("audit_integrity_at_export")
    if not isinstance(integrity, dict) or integrity.get("verified") is not True:
        raise ValueError("packet lacks a successful server-side audit chain check")

    return {
        "valid": True,
        "packet_sha256": expected_packet_hash,
        "restore_event_count": len(events),
        "owner_checklist_complete": complete,
        "production_access_granted": False,
        "held_out_execution_authorized": False,
        "live_cutover_authorized": False,
        "issuer_authentication": "not provided by packet digest",
    }


def verify_checkpoint_anchor(packet: dict, checkpoint_result: dict) -> None:
    """Require a verified detached checkpoint to anchor this exact export chain tail."""
    packet_anchor = packet.get("audit_integrity_at_export")
    if (not isinstance(packet_anchor, dict) or checkpoint_result.get("valid") is not True
            or packet_anchor.get("global_event_count") != checkpoint_result.get("checkpointed_event_count")
            or packet_anchor.get("global_terminal_event_hash") != checkpoint_result.get("checkpointed_tail_hash")):
        raise ValueError("verified detached checkpoint does not anchor the packet's exact audit tail")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("packet", type=Path, help="JSON packet downloaded from the authenticated Workbench")
    parser.add_argument("--database", type=Path, help="restored or source decision database for checkpoint verification")
    parser.add_argument("--checkpoint", type=Path, help="detached audit checkpoint to verify against the database")
    parser.add_argument("--key-file", type=Path, help="owner-only HMAC key for the detached checkpoint")
    args = parser.parse_args()
    try:
        if any((args.database, args.checkpoint, args.key_file)) and not all((args.database, args.checkpoint, args.key_file)):
            raise ValueError("--database, --checkpoint, and --key-file must be supplied together")
        packet = decode_unique_json(args.packet.read_text(encoding="utf-8"))
        report = verify_packet(packet)
        if args.database:
            from scripts.audit_checkpoint import verify_checkpoint
            checkpoint_result = verify_checkpoint(args.database, args.checkpoint, args.key_file)
            verify_checkpoint_anchor(packet, checkpoint_result)
            report["detached_checkpoint_anchor"] = "verified"
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
