#!/usr/bin/env python3
"""Verify that an operator-held detached checkpoint covers a tenant rights pin."""
from __future__ import annotations

import argparse
import json
import sqlite3
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.backend.decision_records import DecisionRecordStore
from scripts.audit_checkpoint import CheckpointError, _read_only_database, verify_checkpoint
from services.common.strict_json import decode_unique_json


def verify_source_evidence_rights_pin_checkpoint(
    database: Path, checkpoint: Path, key_file: Path, tenant_id: str,
) -> dict:
    """Verify checkpoint integrity and whether its prefix includes the current tenant pin."""
    tenant_id = DecisionRecordStore._validate_tenant_id(tenant_id)
    checkpoint_report = verify_checkpoint(database, checkpoint, key_file)
    with _read_only_database(database) as db:
        integrity = DecisionRecordStore._verify_audit_db(db)
        if integrity.get("valid") is not True:
            raise CheckpointError("decision audit chain is invalid")
        rows = db.execute(
            "SELECT audit_id, event_hash, details_json FROM decision_record_audit "
            "WHERE tenant_id = ? AND action = 'source_evidence.rights_trust_manifest_pin' "
            "ORDER BY audit_id",
            (tenant_id,),
        ).fetchall()
        latest = None
        for sequence, (audit_id, event_hash, details_json) in enumerate(rows, 1):
            details = decode_unique_json(details_json) if details_json else None
            if not isinstance(details, dict) or details.get("sequence") != sequence:
                raise CheckpointError("tenant rights-pin sequence is invalid")
            latest = (audit_id, event_hash, details)

    checkpoint_count = checkpoint_report["checkpointed_event_count"]
    if latest is None:
        pin_covered = False
        pin_status = "not_configured"
        pin_checkpoint_status = "not_applicable_no_pin"
        pin_sequence = 0
        pin_audit_id = None
        manifest_sha256 = None
        pin_action = None
    else:
        pin_audit_id, _event_hash, details = latest
        pin_covered = pin_audit_id <= checkpoint_count
        pin_status = "active" if details["action"] == "approve" else "revoked"
        pin_checkpoint_status = "verified_current" if pin_covered else "checkpoint_behind_current_pin"
        pin_sequence = details["sequence"]
        manifest_sha256 = details["manifest_sha256"]
        pin_action = details["action"]

    return {
        "schema": "aetherstack.source-evidence-rights-pin-checkpoint-report/1",
        "checkpoint_status": "verified" if checkpoint_report["valid"] else "invalid",
        "tenant_id": tenant_id,
        "tenant_pin_status": pin_status,
        "tenant_pin_checkpoint_status": pin_checkpoint_status,
        "tenant_pin_sequence": pin_sequence,
        "tenant_pin_action": pin_action,
        "tenant_pin_manifest_sha256": manifest_sha256,
        "tenant_pin_audit_event_id": pin_audit_id,
        "checkpointed_audit_event_count": checkpoint_count,
        "current_audit_event_count": checkpoint_report["current_event_count"],
        "checkpoint_covers_current_tenant_pin": pin_covered,
        "checkpoint_key_custody_independently_verified": False,
        "current_signer_validity_checked": False,
        "external_rollback_protection": (
            "not_verified" if latest is not None and not pin_covered
            else "not_independently_verified"
        ),
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
        "production_access_granted": False,
        "deployment_triggered": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--checkpoint", type=Path, required=True)
    parser.add_argument("--key-file", type=Path, required=True)
    parser.add_argument("--tenant-id", required=True)
    args = parser.parse_args(argv)
    try:
        report = verify_source_evidence_rights_pin_checkpoint(
            args.database, args.checkpoint, args.key_file, args.tenant_id,
        )
    except (CheckpointError, OSError, sqlite3.Error, ValueError) as exc:
        print(json.dumps({"ok": False, "error": str(exc), "external_rollback_protection": "not_verified",
                          "production_access_granted": False}, sort_keys=True))
        return 2
    print(json.dumps({"ok": True, **report}, sort_keys=True))
    return 0 if (report["checkpoint_covers_current_tenant_pin"] or report["tenant_pin_status"] == "not_configured") else 2


if __name__ == "__main__":
    raise SystemExit(main())
