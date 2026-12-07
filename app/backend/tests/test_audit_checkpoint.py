import hashlib
import hmac
import json
import os
import sqlite3
from pathlib import Path

import pytest

from app.backend.decision_records import DecisionRecordStore
from scripts.audit_checkpoint import CheckpointError, create_checkpoint, verify_checkpoint


ROOT = Path(__file__).resolve().parents[3]


def _key_file(path: Path, content: bytes = b"a separate operator-held secret key, 32 bytes minimum") -> Path:
    path.write_bytes(content)
    os.chmod(path, 0o600)
    return path


def _rewrite_consistent_chain(database: Path) -> None:
    """Simulate a database owner rewriting all event rows and their unkeyed links."""
    with sqlite3.connect(database) as db:
        rows = db.execute(
            "SELECT audit_id, occurred_at, actor_sub, tenant_id, action, record_id, details_json "
            "FROM decision_record_audit ORDER BY audit_id"
        ).fetchall()
        previous = "0" * 64
        for audit_id, occurred_at, actor_sub, tenant_id, action, record_id, details_json in rows:
            if audit_id == 1:
                actor_sub = "database-owner-rewrite"
            event = {
                "audit_id": audit_id, "occurred_at": occurred_at, "actor_sub": actor_sub,
                "tenant_id": tenant_id, "action": action, "record_id": record_id,
                "previous_hash": previous,
            }
            if details_json is not None:
                event["details"] = json.loads(details_json)
            event_hash = hashlib.sha256(
                json.dumps(event, sort_keys=True, separators=(",", ":")).encode()
            ).hexdigest()
            db.execute(
                "UPDATE decision_record_audit SET actor_sub=?, previous_hash=?, event_hash=? WHERE audit_id=?",
                (actor_sub, previous, event_hash, audit_id),
            )
            previous = event_hash


def test_detached_checkpoint_detects_consistent_database_rewrite(tmp_path):
    database = tmp_path / "decisions.sqlite3"
    store = DecisionRecordStore(database, ROOT)
    store.record_private_evidence_action(
        actor_sub="operator", tenant_id="team-a", action="private_evidence.import", record_id="record-1"
    )
    key = _key_file(tmp_path / "audit.key")
    checkpoint = tmp_path / "checkpoints" / "checkpoint-1.json"
    checkpoint.parent.mkdir()

    created = create_checkpoint(database, checkpoint, key)
    assert created["audit_event_count"] == 1
    assert checkpoint.stat().st_mode & 0o777 == 0o600
    assert verify_checkpoint(database, checkpoint, key)["valid"] is True
    store.record_private_evidence_action(
        actor_sub="operator", tenant_id="team-a", action="private_evidence.list", record_id=None
    )
    later = verify_checkpoint(database, checkpoint, key)
    assert later["checkpointed_event_count"] == 1
    assert later["current_event_count"] == 2
    with pytest.raises(CheckpointError, match="never overwritten"):
        create_checkpoint(database, checkpoint, key)

    _rewrite_consistent_chain(database)
    assert store.verify_audit_chain()["valid"] is True
    with pytest.raises(CheckpointError, match="does not include the checkpointed audit tail"):
        verify_checkpoint(database, checkpoint, key)


def test_checkpoint_rejects_wrong_key_and_modified_checkpoint(tmp_path):
    database = tmp_path / "decisions.sqlite3"
    DecisionRecordStore(database, ROOT).record_private_evidence_action(
        actor_sub="operator", tenant_id="team-a", action="private_evidence.list", record_id=None
    )
    key = _key_file(tmp_path / "audit.key")
    other_key = _key_file(tmp_path / "other.key", b"another separate operator-held key, also at least 32 bytes")
    checkpoint = tmp_path / "checkpoint.json"
    create_checkpoint(database, checkpoint, key)

    with pytest.raises(CheckpointError, match="HMAC verification failed"):
        verify_checkpoint(database, checkpoint, other_key)
    checkpoint.write_text(checkpoint.read_text().replace('"audit_event_count":1', '"audit_event_count":2'))
    with pytest.raises(CheckpointError, match="HMAC verification failed"):
        verify_checkpoint(database, checkpoint, key)


def test_checkpoint_refuses_weak_or_group_readable_keys(tmp_path):
    database = tmp_path / "decisions.sqlite3"
    DecisionRecordStore(database, ROOT).verify_audit_chain()
    weak = _key_file(tmp_path / "weak.key", b"short")
    with pytest.raises(CheckpointError, match="at least 32 bytes"):
        create_checkpoint(database, tmp_path / "weak-checkpoint.json", weak)
    readable = _key_file(tmp_path / "readable.key")
    os.chmod(readable, 0o640)
    with pytest.raises(CheckpointError, match="owner-only"):
        create_checkpoint(database, tmp_path / "readable-checkpoint.json", readable)


def test_checkpoint_key_and_artifact_reject_symlinked_parent_directories(tmp_path):
    database = tmp_path / "decisions.sqlite3"
    DecisionRecordStore(database, ROOT).record_private_evidence_action(
        actor_sub="operator", tenant_id="team-a", action="private_evidence.list", record_id=None
    )
    real_directory = tmp_path / "real"
    real_directory.mkdir()
    key = _key_file(real_directory / "audit.key")
    checkpoint = real_directory / "checkpoint.json"
    create_checkpoint(database, checkpoint, key)
    alias = tmp_path / "alias"
    alias.symlink_to(real_directory, target_is_directory=True)

    with pytest.raises(CheckpointError, match="key file is unavailable"):
        create_checkpoint(database, tmp_path / "unused.json", alias / "audit.key")
    with pytest.raises(CheckpointError, match="cannot be opened without following links"):
        verify_checkpoint(database, alias / "checkpoint.json", key)
    with pytest.raises(CheckpointError, match="created safely"):
        create_checkpoint(database, alias / "new-checkpoint.json", key)


def test_checkpoint_chain_verification_uses_read_only_store_connection(tmp_path, monkeypatch):
    database = tmp_path / "decisions.sqlite3"
    store = DecisionRecordStore(database, ROOT)
    store.record_private_evidence_action(
        actor_sub="operator", tenant_id="team-a", action="private_evidence.list", record_id=None
    )
    key = _key_file(tmp_path / "audit.key")

    def forbid_initializing_connection(_self):
        pytest.fail("checkpoint verification must not initialize or mutate the decision database")

    monkeypatch.setattr(DecisionRecordStore, "_connect", forbid_initializing_connection)
    checkpoint = tmp_path / "checkpoint.json"
    create_checkpoint(database, checkpoint, key)
    assert verify_checkpoint(database, checkpoint, key)["valid"] is True


def _redirect_parent_during_sqlite_open(monkeypatch, parent: Path, moved: Path, replacement: Path):
    real_connect = sqlite3.connect
    redirected = False

    def redirect_then_connect(database, *args, **kwargs):
        nonlocal redirected
        if not redirected:
            parent.rename(moved)
            replacement.mkdir()
            parent.symlink_to(replacement, target_is_directory=True)
            redirected = True
        return real_connect(database, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", redirect_then_connect)
    return lambda: redirected


def test_decision_store_write_connection_pins_parent_directory(tmp_path, monkeypatch):
    parent = tmp_path / "database-dir"
    parent.mkdir()
    database = parent / "decisions.sqlite3"
    store = DecisionRecordStore(database, ROOT)
    moved = tmp_path / "original-database-dir"
    replacement = tmp_path / "replacement"
    was_redirected = _redirect_parent_during_sqlite_open(monkeypatch, parent, moved, replacement)

    with store._connect():
        pass

    assert was_redirected()
    assert (moved / database.name).is_file()
    assert not (replacement / database.name).exists()


def test_decision_store_read_only_preflight_pins_parent_directory(tmp_path, monkeypatch):
    parent = tmp_path / "database-dir"
    parent.mkdir()
    database = parent / "decisions.sqlite3"
    store = DecisionRecordStore(database, ROOT)
    store.verify_audit_chain()
    moved = tmp_path / "original-database-dir"
    replacement = tmp_path / "replacement"
    was_redirected = _redirect_parent_during_sqlite_open(monkeypatch, parent, moved, replacement)

    assert store.preflight_operator_outcome(
        "missing-record", tenant_id="team-a", details={}
    ) is None

    assert was_redirected()
    assert (moved / database.name).is_file()
    assert not (replacement / database.name).exists()


def test_checkpoint_read_only_connection_pins_database_parent(tmp_path, monkeypatch):
    parent = tmp_path / "database-dir"
    parent.mkdir()
    database = parent / "decisions.sqlite3"
    DecisionRecordStore(database, ROOT).record_private_evidence_action(
        actor_sub="operator", tenant_id="team-a", action="private_evidence.list", record_id=None
    )
    moved = tmp_path / "original-database-dir"
    replacement = tmp_path / "replacement"
    was_redirected = _redirect_parent_during_sqlite_open(monkeypatch, parent, moved, replacement)
    key = _key_file(tmp_path / "audit.key")

    checkpoint = create_checkpoint(database, tmp_path / "checkpoint.json", key)

    assert was_redirected()
    assert checkpoint["audit_event_count"] == 1
    assert (moved / database.name).is_file()
    assert not (replacement / database.name).exists()
