#!/usr/bin/env python3
"""Check a secret-free external audit sink selection packet; does not enable a sink."""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from jsonschema import Draft202012Validator

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from scripts.decision_review_registry_checkpoint import MAX_BYTES, read_file
from services.common.strict_json import decode_unique_json

SCHEMA_PATH = ROOT / "vision/schemas/external-audit-sink-intake-v1.schema.json"
TEMPLATE_PATH = ROOT / "vision/templates/external-audit-sink-intake-v1.json"
UNSET = {"", "UNSET", "UNSELECTED", "TBD", "unselected"}
SHA256 = re.compile(r"^[0-9a-f]{64}$")
ALLOWED_CREDENTIAL_PREFIXES = ("secret://", "workload-identity://", "kms://", "cert://")


def _time(value, path, blockers):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if parsed.utcoffset() is None:
            raise ValueError
        parsed = parsed.astimezone(timezone.utc)
    except (AttributeError, TypeError, ValueError):
        blockers.append(path + ":timezone_timestamp_required")
        return None
    if parsed > datetime.now(timezone.utc):
        blockers.append(path + ":future_timestamp")
    return parsed


def _unset_paths(value, path=""):
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            found.extend(_unset_paths(item, path + "/" + key))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found.extend(_unset_paths(item, path + "/" + str(index)))
    elif isinstance(value, str) and value in UNSET:
        found.append(path + ":unset")
    return found


def evaluate_intake(raw: bytes) -> dict:
    blockers = []
    try:
        value = decode_unique_json(raw.decode("utf-8"))
    except Exception:
        return _report(["intake:strict_json_invalid"])
    if not isinstance(value, dict):
        return _report(["intake:root_must_be_object"])
    schema = decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    for error in Draft202012Validator(schema).iter_errors(value):
        pointer = "/" + "/".join(str(part) for part in error.absolute_path)
        blockers.append("schema:" + (pointer or "/") + ":" + error.validator)
    blockers.extend(_unset_paths(value))
    if value.get("status") != "operator_reviewed":
        blockers.append("review:operator_review_required")

    sink = value.get("sink", {}) if isinstance(value.get("sink"), dict) else {}
    endpoint = sink.get("service_endpoint")
    if isinstance(endpoint, str) and endpoint not in UNSET:
        try:
            parsed = urlsplit(endpoint)
            if (parsed.scheme.lower() != "https" or not parsed.hostname or parsed.username is not None
                    or parsed.password is not None or parsed.query or parsed.fragment):
                blockers.append("sink:service_endpoint_must_be_https_without_credentials_query_or_fragment")
            elif parsed.hostname.endswith(".example"):
                blockers.append("sink:placeholder_endpoint")
            _ = parsed.port
        except ValueError:
            blockers.append("sink:service_endpoint_invalid")

    authentication = value.get("authentication", {}) if isinstance(value.get("authentication"), dict) else {}
    credential = authentication.get("credential_reference")
    if isinstance(credential, str) and credential not in UNSET and not credential.startswith(ALLOWED_CREDENTIAL_PREFIXES):
        blockers.append("authentication:credential_must_be_a_managed_identity_or_secret_reference")
    write = value.get("write_contract", {}) if isinstance(value.get("write_contract"), dict) else {}
    if write.get("overwrite_policy") not in {"create_only", "conditional_write"}:
        blockers.append("write_contract:overwrite_policy_must_prevent_unconditional_replacement")
    idempotency_window = write.get("idempotency_window_seconds")
    if isinstance(idempotency_window, int) and idempotency_window <= 0:
        blockers.append("write_contract:idempotency_window_must_be_positive")
    if write.get("checksum_algorithm") != "SHA-256":
        blockers.append("write_contract:sha256_integrity_required")

    receipt = value.get("receipt_contract", {}) if isinstance(value.get("receipt_contract"), dict) else {}
    if receipt.get("signature_algorithm") != "Ed25519":
        blockers.append("receipt_contract:reviewed_ed25519_receipt_required")
    pin = receipt.get("signer_key_sha256")
    if isinstance(pin, str) and pin not in UNSET and not SHA256.fullmatch(pin):
        blockers.append("receipt_contract:signer_key_digest_invalid")

    retention = value.get("retention", {}) if isinstance(value.get("retention"), dict) else {}
    if isinstance(retention.get("minimum_days"), int) and retention["minimum_days"] <= 0:
        blockers.append("retention:minimum_days_must_be_positive")
    if retention.get("deletion_protection") not in {"governance_lock", "compliance_lock"}:
        blockers.append("retention:deletion_protection_review_required")

    recovery = value.get("recovery", {}) if isinstance(value.get("recovery"), dict) else {}
    for field in ("rpo_seconds", "rto_seconds"):
        if isinstance(recovery.get(field), int) and recovery[field] <= 0:
            blockers.append("recovery:" + field + "_must_be_positive")
    if (isinstance(idempotency_window, int) and isinstance(recovery.get("rto_seconds"), int)
            and idempotency_window > 0 and recovery["rto_seconds"] > idempotency_window):
        blockers.append("write_contract:idempotency_window_must_cover_recovery_rto")
    drilled = None
    if isinstance(recovery.get("last_drill_at"), str) and recovery["last_drill_at"] not in UNSET:
        drilled = _time(recovery["last_drill_at"], "recovery:last_drill_at", blockers)
    if drilled and datetime.now(timezone.utc) - drilled > timedelta(days=365):
        blockers.append("recovery:drill_older_than_one_year")

    owners = value.get("owners", {}) if isinstance(value.get("owners"), dict) else {}
    for separate in ("audit_custodian", "security_reviewer", "identity_owner", "recovery_owner"):
        if owners.get(separate) not in UNSET and owners.get(separate) == owners.get("service_owner"):
            blockers.append("owners:" + separate + "_must_be_distinct_from_service_owner")
    reviewers = value.get("review", {}).get("reviewer_ids", []) if isinstance(value.get("review"), dict) else []
    if isinstance(reviewers, list) and owners.get("service_owner") in reviewers:
        blockers.append("review:service_owner_cannot_be_sole_approver")
    if isinstance(reviewers, list):
        for role in ("audit_custodian", "security_reviewer"):
            if owners.get(role) not in UNSET and owners.get(role) not in reviewers:
                blockers.append("review:" + role + "_must_be_named_reviewer")
    review = value.get("review", {}) if isinstance(value.get("review"), dict) else {}
    if isinstance(review.get("selected_at"), str) and review["selected_at"] not in UNSET:
        _time(review["selected_at"], "review:selected_at", blockers)
    return _report(sorted(set(blockers)), value)


def _report(blockers, value=None):
    status = value.get("status") if isinstance(value, dict) else None
    return {"schema": "aetherstack.external-audit-sink-intake-preflight/1",
        "intake_id": value.get("intake_id") if isinstance(value, dict) else None,
        "intake_complete": not blockers,
        "blockers": blockers, "operator_review_claimed": status == "operator_reviewed",
        "sink_adapter_implemented": False, "sink_transport_identity_verified": False,
        "native_sink_semantics_verified": False, "external_durability_verified": False,
        "audit_retention_gate_satisfied": False, "production_access_granted": False,
        "deployment_triggered": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("intake", type=Path)
    args = parser.parse_args()
    try:
        report = evaluate_intake(read_file(args.intake, MAX_BYTES))
    except Exception as exc:
        print(json.dumps({"intake_complete": False,
            "error": str(exc), "external_durability_verified": False,
            "production_access_granted": False}, sort_keys=True))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0 if report["intake_complete"] else 3


if __name__ == "__main__":
    raise SystemExit(main())
