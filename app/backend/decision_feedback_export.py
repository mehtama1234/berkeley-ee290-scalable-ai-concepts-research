"""Canonical tenant-bound envelope for saved decision feedback reports."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[2]
REPORT_SCHEMA = ROOT / "vision/schemas/decision-feedback-report-v1.schema.json"
EXPORT_SCHEMA = ROOT / "vision/schemas/decision-feedback-export-v1.schema.json"
AUDIT_PROOF_SCHEMA = ROOT / "vision/schemas/decision-feedback-audit-proof-v1.schema.json"


def canonical_digest(value: object) -> str:
    return hashlib.sha256(canonical_json(value).encode("utf-8")).hexdigest()


def canonical_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _export_digest_core(envelope: dict) -> dict:
    """Commit to the report digest plus exact canonical report text and proof reference."""
    return {key: envelope[key] for key in (
        "schema", "schema_version", "tenant_id", "report_sha256",
        "report_canonical_json", "audit_event",
    )}


def _validate(value: object, schema_path: Path, label: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    errors = sorted(Draft202012Validator(schema).iter_errors(value), key=lambda error: list(error.path))
    if errors:
        first = errors[0]
        raise ValueError(f"{label} schema violation at {list(first.path)}: {first.message}")
    return value


def _audit_event_digest(event: dict) -> str:
    return hashlib.sha256(json.dumps(
        {key: value for key, value in event.items() if key != "event_hash"},
        sort_keys=True, separators=(",", ":"),
    ).encode("utf-8")).hexdigest()


def _check_audit_event(event: object, *, tenant_id: str, report_sha256: str) -> bool:
    if event is None:
        return False
    if not isinstance(event, dict):
        raise ValueError("feedback export audit_event must be an object or null")
    if (event.get("tenant_id") != tenant_id
            or event.get("action") != "decision_record.feedback_report.export"
            or event.get("record_id") is not None
            or event.get("details") != {
                "report_sha256": report_sha256, "report_schema_version": 1,
            }
            or not isinstance(event.get("audit_id"), int)
            or event.get("audit_id", 0) < 1
            or not isinstance(event.get("actor_sub"), str)
            or not isinstance(event.get("occurred_at"), str)
            or not isinstance(event.get("previous_hash"), str)
            or len(event["previous_hash"]) != 64
            or not isinstance(event.get("event_hash"), str)
            or len(event["event_hash"]) != 64):
        raise ValueError("feedback export audit_event is not bound to this tenant and report digest")
    if _audit_event_digest(event) != event["event_hash"]:
        raise ValueError("feedback export audit_event hash mismatch")
    return True


def verify_audit_proof(proof: object, *, artifact: dict, expected_tenant_id: str) -> dict:
    checked = _validate(proof, AUDIT_PROOF_SCHEMA, "feedback audit proof")
    if checked["tenant_id"] != expected_tenant_id or checked["tenant_id"] != artifact["tenant_id"]:
        raise ValueError("feedback audit proof tenant does not match expected tenant")
    if checked["report_sha256"] != artifact["report_sha256"]:
        raise ValueError("feedback audit proof report digest does not match export")
    if artifact.get("audit_event") is None or checked["audit_event"] != artifact["audit_event"]:
        raise ValueError("feedback audit proof event does not match export event")
    event = checked["audit_event"]
    if _audit_event_digest(event) != event["event_hash"]:
        raise ValueError("feedback audit proof event hash mismatch")
    predecessor = checked["predecessor"]
    if (event["details"].get("report_sha256") != checked["report_sha256"]
            or event["tenant_id"] != checked["tenant_id"]
            or predecessor["audit_id"] != event["audit_id"] - 1
            or predecessor["event_hash"] != event["previous_hash"]):
        raise ValueError("feedback audit proof predecessor or report binding mismatch")
    head = checked["current_chain_head"]
    if (checked["audit_chain_event_count"] < head["audit_id"]
            or head["audit_id"] < event["audit_id"]
            or (head["audit_id"] == event["audit_id"] and head["event_hash"] != event["event_hash"])):
        raise ValueError("feedback audit proof current chain head is inconsistent")
    unsigned = {key: value for key, value in checked.items() if key != "proof_sha256"}
    if canonical_digest(unsigned) != checked["proof_sha256"]:
        raise ValueError("feedback audit proof SHA-256 mismatch")
    return {
        "proof_consistent": True,
        "local_chain_verified_at_proof_creation": checked["local_chain_verified"],
        "issuer_authenticated": False,
        "independently_anchored": False,
        "anti_rollback_protection": False,
    }


def create_export(tenant_id: str, report: object, *, audit_event: object = None) -> dict:
    if not isinstance(tenant_id, str) or not tenant_id:
        raise ValueError("tenant_id must be non-empty")
    checked_report = _validate(report, REPORT_SCHEMA, "feedback report")
    report_canonical_json = canonical_json(checked_report)
    report_sha256 = hashlib.sha256(report_canonical_json.encode("utf-8")).hexdigest()
    _check_audit_event(audit_event, tenant_id=tenant_id, report_sha256=report_sha256)
    core = {
        "schema": "aetherstack.decision-feedback-export/1",
        "schema_version": 1,
        "tenant_id": tenant_id,
        "report": checked_report,
        "report_canonical_json": report_canonical_json,
        "report_sha256": report_sha256,
        "audit_event": audit_event,
    }
    return {**core, "artifact_sha256": canonical_digest(_export_digest_core(core))}


def verify_export(artifact: object, *, expected_tenant_id: str,
                  current_report: object | None = None,
                  audit_proof: object | None = None) -> dict:
    checked = _validate(artifact, EXPORT_SCHEMA, "feedback export")
    if checked["tenant_id"] != expected_tenant_id:
        raise ValueError("feedback export tenant does not match expected tenant")
    _validate(checked["report"], REPORT_SCHEMA, "feedback report")
    if canonical_json(checked["report"]) != checked["report_canonical_json"]:
        raise ValueError("feedback report canonical JSON does not match embedded report")
    if hashlib.sha256(checked["report_canonical_json"].encode("utf-8")).hexdigest() != checked["report_sha256"]:
        raise ValueError("feedback report SHA-256 mismatch")
    if canonical_digest(_export_digest_core(checked)) != checked["artifact_sha256"]:
        raise ValueError("feedback export artifact SHA-256 mismatch")
    audit_event_digest_matches = _check_audit_event(
        checked["audit_event"], tenant_id=checked["tenant_id"], report_sha256=checked["report_sha256"],
    )
    freshness = "not_checked"
    if current_report is not None:
        if not isinstance(current_report, dict) or current_report.get("schema") != "aetherstack.decision-feedback-export/1":
            raise ValueError("current feedback report must be a tenant-bound feedback export")
        verify_export(current_report, expected_tenant_id=expected_tenant_id)
        current_report = current_report["report"]
        _validate(current_report, REPORT_SCHEMA, "current feedback report")
        freshness = "current" if canonical_digest(current_report) == checked["report_sha256"] else "stale"
    result = {
        "valid": True,
        "artifact_sha256": checked["artifact_sha256"],
        "report_sha256": checked["report_sha256"],
        "tenant_id": checked["tenant_id"],
        "freshness": freshness,
        "audit_event_digest_matches": audit_event_digest_matches,
        "audit_chain_membership_verified": False,
        "issuer_authenticated": False,
        "data_rights_verified": False,
        "held_out_execution_authorized": False,
    }
    if audit_proof is not None:
        result["audit_proof"] = verify_audit_proof(
            audit_proof, artifact=checked, expected_tenant_id=expected_tenant_id,
        )
    return result
