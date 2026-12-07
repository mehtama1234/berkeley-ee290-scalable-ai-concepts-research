#!/usr/bin/env python3
"""Verify provider-review history exports and their downloaded cursor-page chain.

The verifier checks canonical export digests, embedded local audit-event hashes,
attempt digests, tenant/bundle binding, and cursor-linked pagination. The API's
local audit-chain status is still a claim by that API: these unkeyed hashes do not
authenticate an issuer, independently anchor custody, prevent complete-history
replacement/rollback, or authorize evidence use, held-out execution, or production.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services.common.strict_json import decode_unique_json


def canonical_json(value: object, *, ensure_ascii: bool = False) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=ensure_ascii)


def _digest(value: object, *, ensure_ascii: bool = False) -> str:
    return hashlib.sha256(canonical_json(value, ensure_ascii=ensure_ascii).encode("utf-8")).hexdigest()


def _verify_page(page: object, *, expected_tenant_id: str, expected_bundle_sha256: str) -> dict:
    if not isinstance(page, dict):
        raise ValueError("history page must be an object")
    if (page.get("tenant_id") != expected_tenant_id
            or page.get("bundle_sha256") != expected_bundle_sha256):
        raise ValueError("history page tenant or bundle does not match expected binding")
    if page.get("audit_chain_integrity") != "verified":
        raise ValueError("API did not report a verified local audit chain")
    if any(page.get(gate) is not False for gate in (
        "evidence_use_authorized", "held_out_execution_authorized", "production_access_granted",
    )):
        raise ValueError("history page contains an unsupported authorization claim")
    attempts = page.get("attempts")
    if not isinstance(attempts, list) or page.get("attempt_count_returned") != len(attempts):
        raise ValueError("history page attempt count is inconsistent")
    previous_id = None
    for attempt in attempts:
        if not isinstance(attempt, dict):
            raise ValueError("history page contains a malformed attempt")
        event = attempt.get("audit_event")
        if not isinstance(event, dict):
            raise ValueError("history attempt is missing its local audit event")
        event_core = {key: item for key, item in event.items() if key != "event_hash"}
        event_hash = event.get("event_hash")
        if not isinstance(event_hash, str) or _digest(event_core, ensure_ascii=True) != event_hash:
            raise ValueError("local audit event hash mismatch")
        if (attempt.get("audit_event_sha256") != event_hash
                or attempt.get("audit_id") != event.get("audit_id")
                or attempt.get("occurred_at") != event.get("occurred_at")
                or attempt.get("actor_sub") != event.get("actor_sub")
                or event.get("tenant_id") != expected_tenant_id
                or event.get("action") != "provider_review.bundle_reconciliation"
                or event.get("record_id") != expected_bundle_sha256
                or not isinstance(event.get("previous_hash"), str)
                or not re.fullmatch(r"[0-9a-f]{64}", event["previous_hash"])):
            raise ValueError("local audit event binding mismatch")
        details = event.get("details")
        if not isinstance(details, dict):
            raise ValueError("local audit event details are malformed")
        detail_core = {key: item for key, item in details.items() if key != "attempt_sha256"}
        if _digest(detail_core, ensure_ascii=True) != details.get("attempt_sha256"):
            raise ValueError("provider-review attempt digest mismatch")
        for key, item in details.items():
            if attempt.get(key) != item:
                raise ValueError("attempt projection does not match its audit event")
        audit_id = event.get("audit_id")
        if type(audit_id) is not int or audit_id < 1 or (previous_id is not None and audit_id >= previous_id):
            raise ValueError("history page audit IDs are not in descending order")
        previous_id = audit_id
    total = page.get("attempt_count_total")
    if type(total) is not int or total < len(attempts):
        raise ValueError("history page total attempt count is inconsistent")
    before = page.get("before_audit_id")
    next_before = page.get("next_before_audit_id")
    older = page.get("has_older_attempts")
    if (before is not None and (type(before) is not int or before < 1)
            or type(older) is not bool
            or (before is not None and attempts and attempts[0]["audit_id"] >= before)
            or (older and (not attempts or next_before != attempts[-1]["audit_id"]))
            or (not older and next_before is not None)
            or page.get("history_truncated") is not (total > len(attempts))):
        raise ValueError("history page cursor or truncation metadata is inconsistent")
    return page


def verify_page_chain(pages: list, *, expected_tenant_id: str, expected_bundle_sha256: str) -> dict:
    if not pages:
        raise ValueError("export contains no history pages")
    unique: dict[str, dict] = {}
    for page in pages:
        checked = _verify_page(page, expected_tenant_id=expected_tenant_id,
                               expected_bundle_sha256=expected_bundle_sha256)
        unique[_digest(checked)] = checked
    remaining = list(unique.values())
    first = [page for page in remaining if page.get("before_audit_id") is None]
    if len(first) != 1:
        raise ValueError("downloaded pages do not contain exactly one first-page cursor")
    ordered = [first[0]]
    remaining.remove(first[0])
    while ordered[-1].get("has_older_attempts") is True:
        cursor = ordered[-1].get("next_before_audit_id")
        candidates = [page for page in remaining if page.get("before_audit_id") == cursor]
        if cursor is None:
            raise ValueError("history page says older attempts exist without a cursor")
        if not candidates:
            break
        if len(candidates) != 1:
            raise ValueError("downloaded pages have a missing or ambiguous cursor link")
        ordered.append(candidates[0])
        remaining.remove(candidates[0])
    if remaining:
        raise ValueError("downloaded pages do not form one cursor-linked prefix")
    totals = {page.get("attempt_count_total") for page in ordered}
    if len(totals) != 1:
        raise ValueError("history total changed between downloaded pages")
    all_attempts = [attempt for page in ordered for attempt in page["attempts"]]
    ids = [attempt["audit_id"] for attempt in all_attempts]
    if any(left <= right for left, right in zip(ids, ids[1:])):
        raise ValueError("downloaded pages overlap or are out of order")
    complete = (ordered[-1].get("has_older_attempts") is False
                and ordered[-1].get("next_before_audit_id") is None
                and len(ids) == next(iter(totals)))
    for newer, older in zip(all_attempts, all_attempts[1:]):
        if (newer.get("attempt_sequence") != older.get("attempt_sequence", 0) + 1
                or newer.get("supersedes_attempt_sha256") != older.get("attempt_sha256")):
            raise ValueError("provider-review attempt succession does not match its audit history")
    if complete and all_attempts:
        if (all_attempts[0].get("attempt_sequence") != next(iter(totals))
                or all_attempts[-1].get("attempt_sequence") != 1
                or all_attempts[-1].get("supersedes_attempt_sha256") is not None):
            raise ValueError("complete provider-review attempt history does not start at sequence one")
    return {
        "page_count": len(ordered),
        "attempt_count": len(all_attempts),
        "page_chain_complete": complete,
    }


def verify_export(value: object, *, expected_tenant_id: str, expected_bundle_sha256: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError("export must be a JSON object")
    digest = value.get("artifact_sha256")
    core = {key: item for key, item in value.items() if key != "artifact_sha256"}
    if not isinstance(digest, str) or _digest(core) != digest:
        raise ValueError("export artifact SHA-256 mismatch")
    pages = value.get("pages")
    if (value.get("schema") != "aetherstack.provider-review-history-export/2"
            or value.get("schema_version") != 2 or not isinstance(pages, list)):
        raise ValueError("unsupported provider-review history export")
    if value.get("tenant_id") != expected_tenant_id:
        raise ValueError("export tenant does not match expected tenant")
    chain = verify_page_chain(pages, expected_tenant_id=expected_tenant_id,
                              expected_bundle_sha256=expected_bundle_sha256)
    return {
        "valid": True,
        "artifact_sha256": digest,
        "tenant_id": expected_tenant_id,
        "bundle_sha256": expected_bundle_sha256,
        "attempt_count": chain["attempt_count"],
        "page_count": chain["page_count"],
        "page_chain_complete": chain["page_chain_complete"],
        "event_hashes_consistent": True,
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
    parser.add_argument("artifacts", type=Path, nargs="+", help="one or more downloaded history exports")
    parser.add_argument("--expected-tenant-id", required=True)
    parser.add_argument("--expected-bundle-sha256", required=True)
    args = parser.parse_args()
    try:
        exports = [decode_unique_json(path.read_text(encoding="utf-8")) for path in args.artifacts]
        results = [verify_export(value, expected_tenant_id=args.expected_tenant_id,
                                 expected_bundle_sha256=args.expected_bundle_sha256) for value in exports]
        pages = [page for value in exports for page in value["pages"]]
        chain = verify_page_chain(pages, expected_tenant_id=args.expected_tenant_id,
                                  expected_bundle_sha256=args.expected_bundle_sha256)
        result = {**results[-1], **chain,
                  "verified_export_count": len(results),
                  "export_sha256s": [item["artifact_sha256"] for item in results]}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        print(json.dumps({"valid": False, "error": str(exc)}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
