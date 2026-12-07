from datetime import datetime, timezone

import pytest

from scripts import operator_key_revocation_head_anchor_registry as journal


def _head(sequence, receipt, previous):
    return {
        "valid_receipt": True,
        "succession_verified": True,
        "authorization_changed": False,
        "production_access_granted": False,
        "receipt_sha256": receipt,
        "registry_sha256": (str(sequence) * 64)[:64],
        "registry_sequence": sequence,
        "attestor_id": "synthetic witness",
        "attestor_key_id": "a" * 64,
        "previous_head_receipt_sha256": previous,
    }


def test_anchor_journal_appends_contiguous_heads_and_rejects_fork(tmp_path):
    path = tmp_path / "head-anchors.jsonl"
    now = datetime(2026, 12, 6, tzinfo=timezone.utc)
    first = _head(1, "1" * 64, None)
    entry1 = journal.append_head(path, first, now=now)
    assert entry1["sequence"] == 1

    second = _head(2, "2" * 64, first["receipt_sha256"])
    entry2 = journal.append_head(path, second, now=now)
    assert entry2["sequence"] == 2
    assert entry2["previous_entry_sha256"] == entry1["entry_sha256"]
    assert len(journal.validate_registry(path.read_bytes())) == 2

    fork = _head(2, "3" * 64, first["receipt_sha256"])
    with pytest.raises(ValueError, match="advance_exact_current_journal_head"):
        journal.append_head(path, fork, now=now)


def test_anchor_journal_detects_tampering(tmp_path):
    path = tmp_path / "head-anchors.jsonl"
    journal.append_head(path, _head(1, "1" * 64, None))
    raw = path.read_bytes().replace(b'"registry_sequence":1', b'"registry_sequence":2')
    with pytest.raises(ValueError):
        journal.validate_registry(raw)


def test_anchor_journal_verifies_only_matching_current_head(tmp_path, monkeypatch):
    path = tmp_path / "head-anchors.jsonl"
    head = _head(1, "1" * 64, None)
    journal.append_head(path, head)
    monkeypatch.setattr(journal, "_read_only_mount", lambda *_args: {"runtime_read_only": True})
    verified = journal.verify_registry_file(path, head)
    assert verified["matches_verified_head"] is True
    assert verified["mount"]["runtime_read_only"] is True
    assert verified["rollback_protection_independently_verified"] is False

    older = dict(head, receipt_sha256="f" * 64)
    with pytest.raises(ValueError, match="does_not_match_verified_head"):
        journal.verify_registry_file(path, older)
