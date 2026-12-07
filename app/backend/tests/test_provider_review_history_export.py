import copy
import hashlib

import pytest

from scripts.provider_review_history_export import canonical_json, verify_export, verify_page_chain


TENANT = "tenant-alpha"
BUNDLE = "b" * 64


def _sha(value, *, ascii=True):
    return hashlib.sha256(canonical_json(value, ensure_ascii=ascii).encode("utf-8")).hexdigest()


def _attempt(audit_id):
    details = {
        "attempt_sequence": audit_id,
        "attempt_sha256": "",
        "outcome": "rejected",
        "reason_code": "synthetic_review_rejected",
        "report_sha256": None,
        "preregistration_id": "prereg-1",
        "preregistration_sha256": "p" * 64,
        "policy_sequence": 1,
        "policy_sha256": "q" * 64,
        "supersedes_attempt_sha256": _attempt(audit_id - 1)["attempt_sha256"] if audit_id > 1 else None,
        "authorization_role": "aetherstack:trial:provider-review-package-reviewer",
        "authorization_changed": False,
        "production_access_granted": False,
        "held_out_execution_authorized": False,
        "data_rights_verified": False,
    }
    details["attempt_sha256"] = _sha({key: value for key, value in details.items()
                                      if key != "attempt_sha256"})
    event = {
        "audit_id": audit_id,
        "occurred_at": f"2026-12-07T00:00:0{audit_id}+00:00",
        "actor_sub": "reviewer-a",
        "tenant_id": TENANT,
        "action": "provider_review.bundle_reconciliation",
        "record_id": BUNDLE,
        "previous_hash": str(audit_id - 1).zfill(64),
        "details": details,
    }
    event["event_hash"] = _sha(event)
    return {
        "audit_id": audit_id,
        "occurred_at": event["occurred_at"],
        "actor_sub": event["actor_sub"],
        "audit_event_sha256": event["event_hash"],
        "audit_event": event,
        **details,
        "is_latest_attempt": audit_id == 3,
        "preregistration_current": True,
        "policy_current": True,
        "current_basis_matched": True,
        "status": "current" if audit_id == 3 else "stale",
    }


def _page(attempt_ids, *, before=None, next_before=None, older=False, total=3):
    attempts = [_attempt(audit_id) for audit_id in attempt_ids]
    return {
        "schema": "aetherstack.provider-review-bundle-reconciliation-history/1",
        "tenant_id": TENANT,
        "bundle_sha256": BUNDLE,
        "audit_chain_integrity": "verified",
        "current_policy_sequence": 1,
        "current_policy_sha256": "q" * 64,
        "attempts": attempts,
        "attempt_count_total": total,
        "attempt_count_returned": len(attempts),
        "history_truncated": len(attempts) < total,
        "before_audit_id": before,
        "next_before_audit_id": next_before,
        "has_older_attempts": older,
        "evidence_use_authorized": False,
        "held_out_execution_authorized": False,
        "production_access_granted": False,
    }


def _export(pages):
    core = {
        "schema": "aetherstack.provider-review-history-export/2",
        "schema_version": 2,
        "tenant_id": TENANT,
        "pages": pages,
    }
    return {**core, "artifact_sha256": _sha(core, ascii=False)}


def test_verifies_event_proofs_and_complete_cursor_page_chain():
    pages = [
        _page([3, 2], next_before=2, older=True),
        _page([1], before=2),
    ]
    export = _export(pages)
    result = verify_export(export, expected_tenant_id=TENANT, expected_bundle_sha256=BUNDLE)
    assert result["valid"] is True
    assert result["page_chain_complete"] is True
    assert result["attempt_count"] == 3
    assert verify_page_chain([pages[0], pages[0], pages[1]],
                             expected_tenant_id=TENANT,
                             expected_bundle_sha256=BUNDLE)["page_count"] == 2


def test_partial_page_is_valid_but_does_not_claim_complete_history():
    result = verify_export(_export([_page([3, 2], next_before=2, older=True)]),
                           expected_tenant_id=TENANT, expected_bundle_sha256=BUNDLE)
    assert result["page_chain_complete"] is False


def test_rejects_tampered_local_event_even_with_recomputed_export_digest():
    export = _export([_page([3, 2, 1])])
    tampered = copy.deepcopy(export)
    tampered["pages"][0]["attempts"][0]["audit_event"]["actor_sub"] = "other"
    tampered["artifact_sha256"] = _sha({key: value for key, value in tampered.items()
                                        if key != "artifact_sha256"}, ascii=False)
    with pytest.raises(ValueError, match="local audit event hash mismatch"):
        verify_export(tampered, expected_tenant_id=TENANT, expected_bundle_sha256=BUNDLE)


def test_rejects_missing_or_misordered_page_cursor():
    pages = [_page([3, 2], next_before=2, older=True), _page([1], before=3)]
    with pytest.raises(ValueError, match="cursor-linked prefix"):
        verify_page_chain(pages, expected_tenant_id=TENANT, expected_bundle_sha256=BUNDLE)
