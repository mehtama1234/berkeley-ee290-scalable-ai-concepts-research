#!/usr/bin/env python3
"""Verify the content digest and tenant/bundle binding of a provider-review history export.

This checks the exported bytes and the API's reported local audit-chain result. It does
not authenticate the issuer, independently anchor custody, prevent rollback, or authorize
evidence use, held-out execution, or production access.
"""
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


def canonical_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def verify_export(value: object, *, expected_tenant_id: str, expected_bundle_sha256: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError("export must be a JSON object")
    digest = value.get("artifact_sha256")
    core = {key: item for key, item in value.items() if key != "artifact_sha256"}
    if not isinstance(digest, str) or hashlib.sha256(canonical_json(core).encode("utf-8")).hexdigest() != digest:
        raise ValueError("export artifact SHA-256 mismatch")
    history = value.get("history")
    if (value.get("schema") != "aetherstack.provider-review-history-export/1"
            or value.get("schema_version") != 1 or not isinstance(history, dict)):
        raise ValueError("unsupported provider-review history export")
    if (value.get("tenant_id") != expected_tenant_id or history.get("tenant_id") != expected_tenant_id):
        raise ValueError("export tenant does not match expected tenant")
    if history.get("bundle_sha256") != expected_bundle_sha256:
        raise ValueError("export bundle digest does not match expected bundle")
    if history.get("audit_chain_integrity") != "verified":
        raise ValueError("API did not report a verified local audit chain")
    if any(history.get(gate) is not False for gate in (
        "evidence_use_authorized", "held_out_execution_authorized", "production_access_granted",
    )):
        raise ValueError("export contains an unsupported authorization claim")
    attempts = history.get("attempts")
    if not isinstance(attempts, list) or history.get("attempt_count_returned") != len(attempts):
        raise ValueError("export attempt count is inconsistent")
    for attempt in attempts:
        if (not isinstance(attempt, dict) or not isinstance(attempt.get("audit_id"), int)
                or not isinstance(attempt.get("audit_event_sha256"), str)
                or len(attempt["audit_event_sha256"]) != 64
                or not isinstance(attempt.get("attempt_sha256"), str)
                or len(attempt["attempt_sha256"]) != 64):
            raise ValueError("export contains a malformed audit reference")
    return {
        "valid": True,
        "artifact_sha256": digest,
        "tenant_id": expected_tenant_id,
        "bundle_sha256": expected_bundle_sha256,
        "attempt_count": len(attempts),
        "local_audit_chain_reported_verified": True,
        "issuer_authenticated": False,
        "independently_anchored": False,
        "anti_rollback_protection": False,
        "evidence_use_authorized": False,
        "held_out_execution_authorized": False,
        "production_access_granted": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact", type=Path)
    parser.add_argument("--expected-tenant-id", required=True)
    parser.add_argument("--expected-bundle-sha256", required=True)
    args = parser.parse_args()
    try:
        value = decode_unique_json(args.artifact.read_text(encoding="utf-8"))
        result = verify_export(value, expected_tenant_id=args.expected_tenant_id,
                               expected_bundle_sha256=args.expected_bundle_sha256)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
