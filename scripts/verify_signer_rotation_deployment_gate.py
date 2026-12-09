#!/usr/bin/env python3
"""Check a tenant-scoped deployment gate export against its exact release handoff."""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.decision_review_approval_registry import canonical_digest
from scripts.safe_artifact import atomic_create_artifact
from services.common.private_files import hash_file_no_follow
from services.common.strict_json import decode_unique_json

MAX_INPUT_BYTES = 4 * 1024 * 1024
SHA256 = re.compile(r"^[0-9a-f]{64}$")
REQUIRED_ROLE = "aetherstack:gate:deployment"
MAX_GATE_EXPORT_AGE_SECONDS = 300


def _load(path: Path) -> tuple[bytes, object]:
    _, _, raw = hash_file_no_follow(Path(path), max_bytes=MAX_INPUT_BYTES, collect_bytes=True)
    if raw is None:
        raise ValueError("deployment_gate_input_read_failed")
    return raw, decode_unique_json(raw.decode("utf-8"))


def _timestamp(value: object, error: str) -> datetime:
    if not isinstance(value, str):
        raise ValueError(error)
    try:
        observed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(error) from None
    if observed.utcoffset() is None:
        raise ValueError(error)
    return observed.astimezone(timezone.utc)


def verify_gate_record(handoff_path: Path, gate_export_path: Path | None, tenant_id: str,
                       *, gate_export_raw: bytes | None = None,
                       now: datetime | None = None) -> dict:
    """Verify the Workbench gate export's scope, role, packet digest, and active expiry."""
    if not tenant_id or tenant_id != tenant_id.strip() or "\x00" in tenant_id:
        raise ValueError("tenant_id_must_be_exact_nonempty_identity")
    tenant_namespace = hashlib.sha256(tenant_id.encode("utf-8")).hexdigest()
    handoff_raw, handoff = _load(handoff_path)
    if gate_export_raw is not None:
        if len(gate_export_raw) > MAX_INPUT_BYTES:
            raise ValueError("deployment_gate_export_too_large")
        gate_raw = gate_export_raw
        export = decode_unique_json(gate_raw.decode("utf-8"))
    elif gate_export_path is not None:
        gate_raw, export = _load(gate_export_path)
    else:
        raise ValueError("deployment_gate_export_missing")
    if not isinstance(handoff, dict) or not isinstance(export, dict):
        raise ValueError("handoff_and_gate_export_must_be_json_objects")
    packet_sha = handoff.get("handoff_sha256")
    unsigned_handoff = {key: value for key, value in handoff.items() if key != "handoff_sha256"}
    if not isinstance(packet_sha, str) or not SHA256.fullmatch(packet_sha) or canonical_digest(unsigned_handoff) != packet_sha:
        raise ValueError("deployment_handoff_digest_invalid")
    evidence = handoff.get("evidence")
    acceptance = handoff.get("human_acceptance")
    if (handoff.get("schema") != "aetherstack.signer-rotation-deployment-handoff/1"
            or not isinstance(evidence, dict)
            or not isinstance(acceptance, dict)
            or acceptance.get("gate_id") != "deployment"
            or acceptance.get("required_role") != REQUIRED_ROLE
            or evidence.get("tenant_namespace") != tenant_namespace):
        raise ValueError("deployment_handoff_scope_invalid")
    if (acceptance.get("status") != "pending"
            or acceptance.get("workbench_gate_record_required") is not True
            or handoff.get("release_eligible") is not False
            or handoff.get("release_blockers") != ["platform_security_owner_deployment_acceptance_pending"]
            or any(handoff.get(key) is not False for key in (
                "policy_activation_observed", "production_access_granted",
                "authorization_changed", "production_readiness",
            ))):
        raise ValueError("deployment_handoff_authorization_invalid")
    if export.get("tenant_namespace") != tenant_namespace or export.get("production_access_granted") is not False:
        raise ValueError("deployment_gate_export_tenant_or_access_scope_invalid")
    gates = export.get("gates")
    if not isinstance(gates, list):
        raise ValueError("deployment_gate_export_missing_gates")
    matches = [item for item in gates if isinstance(item, dict) and item.get("id") == "deployment"]
    if len(matches) != 1:
        raise ValueError("deployment_gate_record_missing_or_duplicated")
    gate = matches[0]
    if gate.get("required_role") != REQUIRED_ROLE or gate.get("authorization_role") != REQUIRED_ROLE:
        raise ValueError("deployment_gate_role_mismatch")
    if gate.get("status") not in {"satisfied", "accepted_exception"} or gate.get("recorded_status") != gate.get("status"):
        raise ValueError("deployment_gate_not_currently_accepted")
    if gate.get("review_scope") != evidence.get("environment_scope"):
        raise ValueError("deployment_gate_environment_scope_mismatch")
    if not isinstance(gate.get("evidence_reference"), str) or not gate["evidence_reference"].strip():
        raise ValueError("deployment_gate_handoff_reference_missing")
    digest = gate.get("evidence_sha256")
    if not isinstance(digest, str) or digest.lower() != packet_sha:
        raise ValueError("deployment_gate_handoff_digest_mismatch")
    if not isinstance(gate.get("actor_sub"), str) or not gate["actor_sub"].strip():
        raise ValueError("deployment_gate_actor_missing")
    occurred_at = _timestamp(gate.get("occurred_at"), "deployment_gate_timestamp_invalid")
    expires_at = _timestamp(gate.get("expires_at"), "deployment_gate_expiry_invalid")
    instant = now or datetime.now(timezone.utc)
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError("verification_time_must_be_timezone_aware")
    instant = instant.astimezone(timezone.utc)
    generated_at = _timestamp(export.get("generated_at"), "deployment_gate_export_timestamp_invalid")
    export_age = (instant - generated_at).total_seconds()
    if export_age < -30 or export_age > MAX_GATE_EXPORT_AGE_SECONDS:
        raise ValueError("deployment_gate_export_stale_or_from_future")
    if expires_at <= instant:
        raise ValueError("deployment_gate_review_expired")
    if occurred_at > instant:
        raise ValueError("deployment_gate_timestamp_is_in_future")
    if not isinstance(gate.get("rationale"), str) or not gate["rationale"].strip():
        raise ValueError("deployment_gate_rationale_missing")

    return {
        "schema": "aetherstack.signer-rotation-deployment-gate-verification/1",
        "verified": True,
        "tenant_namespace": tenant_namespace,
        "handoff_sha256": packet_sha,
        "handoff_file_sha256": hashlib.sha256(handoff_raw).hexdigest(),
        "gate_export_file_sha256": hashlib.sha256(gate_raw).hexdigest(),
        "gate_export_generated_at": generated_at.isoformat().replace("+00:00", "Z"),
        "gate_export_age_seconds": max(0.0, export_age),
        "gate_id": "deployment",
        "gate_status": gate["status"],
        "gate_actor_sub": gate["actor_sub"],
        "authorization_role": REQUIRED_ROLE,
        "review_scope": gate["review_scope"],
        "evidence_reference": gate["evidence_reference"],
        "evidence_sha256": digest.lower(),
        "occurred_at": occurred_at.isoformat().replace("+00:00", "Z"),
        "expires_at": expires_at.isoformat().replace("+00:00", "Z"),
        "accepted_exception_present": gate["status"] == "accepted_exception",
        "workbench_gate_status_is_external_release_authorization": False,
        "external_release_controller_decision_required": True,
        "external_release_authorized": False,
        "deployment_triggered": False,
        "production_access_granted": False,
        "production_readiness": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--handoff", required=True, type=Path)
    parser.add_argument("--gate-export", required=True, type=Path,
                        help="Tenant-scoped GET /api/v1/production-gates response obtained over authenticated TLS")
    parser.add_argument("--tenant-id", required=True)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        report = verify_gate_record(args.handoff, args.gate_export, args.tenant_id)
        atomic_create_artifact(args.output, (json.dumps(report, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
    except Exception as exc:
        print(json.dumps({"verified": False, "error": str(exc),
                          "external_release_authorized": False,
                          "production_access_granted": False,
                          "production_readiness": False}, sort_keys=True))
        return 2
    print(json.dumps({"verified": True, "handoff_sha256": report["handoff_sha256"],
                      "gate_status": report["gate_status"],
                      "external_release_authorized": False,
                      "output": str(args.output)}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
