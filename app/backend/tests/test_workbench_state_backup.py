import hashlib
import io
import json
import sqlite3
import tarfile
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.backend.decision_records import DecisionRecordCreate, DecisionRecordStore
from app.backend.private_evidence import PrivateEvidenceStore
from app.backend.production_gates import (
    PRODUCTION_GATES, TRIAL_REVIEW_GATES, ProductionGateAttestation, TrialReviewAttestation,
)
from scripts.check_matched_trial_readiness import REQUIRED_FIELDS, freeze_protocol
from app.backend.trial_registration import canonical_preregistration_bytes
from scripts.audit_checkpoint import create_checkpoint
from scripts import workbench_state_backup as backup_module
from scripts.workbench_state_backup import (
    BackupError, _verify_database, create_backup, restore_backup, verify_backup,
)


ROOT = Path(__file__).resolve().parents[3]


def _seed_state(tmp_path: Path) -> tuple[Path, Path, bytes]:
    database = tmp_path / "source" / "decision.sqlite3"
    private_root = tmp_path / "source" / "private-evidence"
    raw = (ROOT / "data/exports/federated-evidence/signaldesk-inference-aware-test-time-scaling.json").read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    PrivateEvidenceStore(private_root, ROOT).import_record("tenant-1", raw, digest)
    store = DecisionRecordStore(database, ROOT)
    store.record_private_evidence_action(
        actor_sub="operator-1", tenant_id="tenant-1", action="private_evidence.import", record_id=digest
    )
    return database, private_root, raw


def test_backup_database_verification_pins_parent_directory(tmp_path, monkeypatch):
    database, _, _ = _seed_state(tmp_path)
    parent = database.parent
    moved = tmp_path / "original-database-dir"
    replacement = tmp_path / "replacement"
    real_connect = sqlite3.connect
    redirected = False

    def redirect_then_connect(database_uri, *args, **kwargs):
        nonlocal redirected
        if not redirected:
            parent.rename(moved)
            replacement.mkdir()
            parent.symlink_to(replacement, target_is_directory=True)
            redirected = True
        return real_connect(database_uri, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", redirect_then_connect)

    result = _verify_database(database)

    assert redirected
    assert result["valid"] is True
    assert (moved / database.name).is_file()
    assert not (replacement / database.name).exists()


def test_backup_snapshot_connection_pins_database_parent(tmp_path, monkeypatch):
    database = tmp_path / "source-database" / "decision.sqlite3"
    private_root = tmp_path / "private-evidence"
    private_root.mkdir()
    DecisionRecordStore(database, ROOT).record_private_evidence_action(
        actor_sub="operator", tenant_id="team-a", action="private_evidence.list", record_id=None
    )
    parent = database.parent
    moved = tmp_path / "original-database-dir"
    replacement = tmp_path / "replacement"
    real_connect = sqlite3.connect
    redirected = False

    def redirect_then_connect(database_path, *args, **kwargs):
        nonlocal redirected
        path = str(database_path)
        if not redirected and path.startswith("/proc/self/fd/") and "?mode=ro" not in path:
            parent.rename(moved)
            replacement.mkdir()
            parent.symlink_to(replacement, target_is_directory=True)
            redirected = True
        return real_connect(database_path, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", redirect_then_connect)

    result = create_backup(database, private_root, tmp_path / "backup.tar")

    assert redirected
    assert result["audit_chain"]["valid"] is True
    assert (moved / database.name).is_file()
    assert not (replacement / database.name).exists()


def test_backup_hash_rejects_symlinked_parent(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    source = real / "state.json"
    source.write_text("private", encoding="utf-8")
    alias = tmp_path / "alias"
    alias.symlink_to(real, target_is_directory=True)

    with pytest.raises(BackupError, match="stable regular file"):
        backup_module._sha256_file(alias / source.name)


def test_backup_archive_stream_uses_open_inode_and_checks_inventory_hash(tmp_path, monkeypatch):
    source = tmp_path / "state.json"
    moved = tmp_path / "opened-state.json"
    outside = tmp_path / "outside.json"
    original = b"inventory-approved-private-state"
    source.write_bytes(original)
    outside.write_bytes(b"substituted-outside-state")
    expected = hashlib.sha256(original).hexdigest()
    real_open = backup_module.open_private_file_no_follow

    @contextmanager
    def replace_name_after_open(path, *, max_bytes):
        with real_open(path, max_bytes=max_bytes) as stream:
            Path(path).rename(moved)
            Path(path).symlink_to(outside)
            yield stream

    monkeypatch.setattr(backup_module, "open_private_file_no_follow", replace_name_after_open)
    output = io.BytesIO()
    with pytest.raises(BackupError, match="cannot be archived safely"):
        with tarfile.open(fileobj=output, mode="w") as archive:
            backup_module._add_verified_file(archive, source, "private/state.json", expected)
    assert outside.read_bytes() == b"substituted-outside-state"

    monkeypatch.setattr(backup_module, "open_private_file_no_follow", real_open)
    source.unlink()
    source.write_bytes(b"changed-after-inventory")
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w") as archive:
        with pytest.raises(BackupError, match="changed after inventory hashing"):
            backup_module._add_verified_file(archive, source, "private/state.json", expected)


@pytest.mark.parametrize("operation", ["verify", "restore"])
def test_backup_reader_rejects_archive_path_swap_after_open(tmp_path, monkeypatch, operation):
    database, private_root, _ = _seed_state(tmp_path)
    archive_path = tmp_path / "backup.tar"
    create_backup(database, private_root, archive_path)
    moved = tmp_path / "opened-backup.tar"
    outside = tmp_path / "outside.tar"
    outside.write_bytes(b"not the archive")
    destination = tmp_path / "restored"
    real_open = backup_module.open_private_file_no_follow
    swapped = False

    @contextmanager
    def swap_after_open(path, *, max_bytes):
        nonlocal swapped
        with real_open(path, max_bytes=max_bytes) as stream:
            if not swapped:
                Path(path).rename(moved)
                Path(path).symlink_to(outside)
                swapped = True
            yield stream

    monkeypatch.setattr(backup_module, "open_private_file_no_follow", swap_after_open)
    with pytest.raises(BackupError, match="cannot be staged"):
        if operation == "verify":
            verify_backup(archive_path)
        else:
            restore_backup(archive_path, destination)

    assert swapped
    assert moved.is_file()
    assert outside.read_bytes() == b"not the archive"
    assert not destination.exists()


def test_orchestrator_backup_discovery_rejects_namespace_swap(tmp_path, monkeypatch):
    root = tmp_path / "state"
    tenants = root / "tenants"
    namespace = tenants / "tenant-private"
    namespace.mkdir(parents=True)
    queue = root / "queue.jsonl"
    queue.write_text("{}\n", encoding="utf-8")
    (namespace / queue.name).write_text("{}\n", encoding="utf-8")
    moved = tenants / "tenant-saved"
    replacement = tmp_path / "replacement-tenant"
    replacement.mkdir()
    real_list = backup_module.list_directory_no_follow
    swapped = False

    def swap_after_listing(path, *, max_entries):
        nonlocal swapped
        entries = real_list(path, max_entries=max_entries)
        if Path(path) == tenants and not swapped:
            namespace.rename(moved)
            namespace.symlink_to(replacement, target_is_directory=True)
            swapped = True
        return entries

    monkeypatch.setattr(backup_module, "list_directory_no_follow", swap_after_listing)
    with pytest.raises(BackupError, match="cannot be listed safely"):
        backup_module._orchestrator_state(queue)

    assert swapped
    assert not (replacement / queue.name).exists()


def test_private_evidence_backup_discovery_rejects_subdirectory_swap(tmp_path, monkeypatch):
    root = tmp_path / "private-evidence"
    namespace = root / hashlib.sha256(b"tenant-1").hexdigest()
    namespace.mkdir(parents=True)
    (namespace / "receipt.json").write_text("{}", encoding="utf-8")
    moved = root / "tenant-saved"
    replacement = tmp_path / "replacement-evidence"
    replacement.mkdir()
    real_list = backup_module.list_directory_no_follow
    swapped = False

    def swap_after_listing(path, *, max_entries):
        nonlocal swapped
        entries = real_list(path, max_entries=max_entries)
        if Path(path) == root and not swapped:
            namespace.rename(moved)
            namespace.symlink_to(replacement, target_is_directory=True)
            swapped = True
        return entries

    monkeypatch.setattr(backup_module, "list_directory_no_follow", swap_after_listing)
    with pytest.raises(BackupError, match="cannot be traversed safely"):
        backup_module._verify_private_tree(root)

    assert swapped


def test_restore_orchestrator_tree_discovery_rejects_namespace_swap(tmp_path, monkeypatch):
    database, private_root, _ = _seed_state(tmp_path)
    state_root = tmp_path / "orchestrator"
    queue = state_root / "queue.jsonl"
    tenant_namespace = state_root / "tenants" / "tenant-opaque"
    tenant_namespace.mkdir(parents=True)
    queue.parent.mkdir(parents=True, exist_ok=True)
    queue.write_text("{}\n", encoding="utf-8")
    (tenant_namespace / queue.name).write_text("{}\n", encoding="utf-8")
    archive = tmp_path / "orchestrator-backup.tar"
    create_backup(database, private_root, archive, curriculum_queue=queue)
    destination = tmp_path / "restored"
    real_list = backup_module.list_directory_no_follow
    swapped = False
    moved = None
    replacement = tmp_path / "replacement-restored-tenant"
    replacement.mkdir()

    def swap_after_listing(path, *, max_entries):
        nonlocal swapped, moved
        entries = real_list(path, max_entries=max_entries)
        if Path(path).name == "orchestrator-state" and not swapped:
            tenants_path = Path(path) / "tenants"
            namespaces = real_list(tenants_path, max_entries=10_000)
            namespace = tenants_path / namespaces[0][0]
            moved = namespace.with_name(namespace.name + "-saved")
            namespace.rename(moved)
            namespace.symlink_to(replacement, target_is_directory=True)
            swapped = True
        return entries

    monkeypatch.setattr(backup_module, "list_directory_no_follow", swap_after_listing)
    with pytest.raises(BackupError, match="unsafe entry"):
        restore_backup(archive, destination)

    assert swapped
    assert not destination.exists()


def _freeze_protocol_fixture(tmp_path: Path, registration_root: Path, tenant_id: str) -> dict:
    payload = {
        "schema_version": 2, "workload": "synthetic backup cohort",
        "acceptance_rule": "synthetic acceptance", "deadline_rule": "synthetic deadline",
        "reversal_condition": "retain incumbent if unclear", "eligible_task_count": 2,
        "minimum_reduction_pct": 10, "minimum_acceptance_rate_pct": 50,
        "minimum_deadline_rate_pct": 50, "acceptance_noninferiority_margin_pct": 0,
        "deadline_noninferiority_margin_pct": 0, "bootstrap_seed": 290,
        "planned_matched_block_count": 2,
        "predicted_policy": "defer", "prediction_rationale": "synthetic backup fixture",
        "initial_operator_choice": "defer",
    }
    preregistration_path = tmp_path / "workbench-preregistration.json"
    preregistration_path.write_text(json.dumps(payload), encoding="utf-8")
    digest = hashlib.sha256(canonical_preregistration_bytes(payload)).hexdigest()
    protocol = tmp_path / "completed-protocol.md"
    mirrored = {
        "Workload and task population": payload["workload"],
        "Eligible task count": str(payload["eligible_task_count"]),
        "Acceptance rule": payload["acceptance_rule"],
        "Deadline rule": payload["deadline_rule"],
        "Reversal condition": payload["reversal_condition"],
        "Minimum worthwhile cost improvement": f'{payload["minimum_reduction_pct"]}%',
        "Acceptance non-inferiority margin": f'{payload["acceptance_noninferiority_margin_pct"]}%',
        "Deadline non-inferiority margin": f'{payload["deadline_noninferiority_margin_pct"]}%',
        "Bootstrap method and seed": f'paired block bootstrap, 10000 resamples, seed={payload["bootstrap_seed"]}',
    }
    protocol.write_text(
        "| Field | Required value |\n|---|---|\n"
        + "".join(
            f"| {name} | {'[computed by freezer]' if name in {'Workbench preregistration SHA-256', 'Planned independent matched-block count', 'Three-arm configuration manifest SHA-256'} else mirrored.get(name, f'synthetic value {index}')} |\n"
            for index, name in enumerate(REQUIRED_FIELDS)
        ),
        encoding="utf-8",
    )
    return freeze_protocol(
        protocol, registration_root, tenant_id=tenant_id,
        workbench_preregistration_json=preregistration_path,
    )


def test_backup_restore_verifies_audit_and_private_bytes(tmp_path):
    database, private_root, raw = _seed_state(tmp_path)
    archive = tmp_path / "backup.tar"
    destination = tmp_path / "restored"

    result = create_backup(database, private_root, archive)
    verified = verify_backup(archive, expected_sha256=result["sha256"])
    restored = restore_backup(archive, destination)

    assert result["audit_chain"] == {"valid": True, "event_count": 1, "invalid_event_id": None}
    assert restored["audit_chain"] == result["audit_chain"]
    assert verified["audit_chain"] == result["audit_chain"]
    assert verified["private_evidence_file_count"] == 2
    with pytest.raises(BackupError, match="does not match"):
        verify_backup(archive, expected_sha256="0" * 64)
    assert restored["private_evidence_file_count"] == 2
    assert DecisionRecordStore(destination / "decision.sqlite3", ROOT).verify_audit_chain() == result["audit_chain"]
    object_path = next(
        path for path in (destination / "private-evidence").rglob("sha256-*.json")
        if ".receipt." not in path.name and ".deleted." not in path.name
    )
    assert object_path.read_bytes() == raw
    digest = object_path.name.removeprefix("sha256-").removesuffix(".json")
    restored_evidence = PrivateEvidenceStore(destination / "private-evidence", ROOT)
    assert restored_evidence.get_record("tenant-1", digest) == raw
    assert restored_evidence.get_record("tenant-2", digest) is None
    assert restored_evidence.list_records("tenant-2") == []
    assert archive.stat().st_mode & 0o777 == 0o600
    assert object_path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(BackupError, match="already exists"):
        restore_backup(archive, destination)


def test_backup_manifest_rejects_duplicate_json_properties(tmp_path):
    database, private_root, _raw = _seed_state(tmp_path)
    original = tmp_path / "original.tar"
    ambiguous = tmp_path / "ambiguous.tar"
    create_backup(database, private_root, original)

    with tarfile.open(original, "r:") as source, tarfile.open(ambiguous, "w:") as target:
        for member in source.getmembers():
            content = source.extractfile(member).read()
            if member.name == "manifest.json":
                content = b'{"schema":"invalid",' + content[1:]
            info = tarfile.TarInfo(member.name)
            info.size = len(content)
            info.mode = 0o600
            target.addfile(info, io.BytesIO(content))

    with pytest.raises(BackupError, match="manifest is invalid JSON"):
        verify_backup(ambiguous)


def test_backup_refuses_database_with_tampered_decision_state(tmp_path):
    database, private_root, _raw = _seed_state(tmp_path)
    store = DecisionRecordStore(database, ROOT)
    outcomes = {
        "total_spend_usd": 10.0, "submitted": 2, "accepted": 1,
        "on_time": 1, "accepted_on_time": 1, "human_interventions": 0,
    }
    record = store.create(
        DecisionRecordCreate(
            evidence_status="measured", workload="backup integrity cohort",
            acceptance_rule="automated checks and review", deadline_rule="fixed deadline",
            reversal_condition="retain incumbent if a gate fails", eligible_task_count=2,
            policies={"incumbent": outcomes, "servingPlanner": outcomes, "aetherstack": outcomes},
        ), tenant_id="tenant-backup", actor_sub="operator",
    )
    with sqlite3.connect(database) as db:
        payload = json.loads(db.execute(
            "SELECT payload_json FROM decision_records WHERE id = ?", (record["id"],)
        ).fetchone()[0])
        payload["workload"] = "rewritten after creation"
        db.execute(
            "UPDATE decision_records SET payload_json = ? WHERE id = ?",
            (json.dumps(payload, sort_keys=True), record["id"]),
        )

    with pytest.raises(BackupError, match="decision audit chain is invalid"):
        create_backup(database, private_root, tmp_path / "tampered.tar")


def test_backup_and_restore_carry_detached_audit_checkpoint(tmp_path):
    database, private_root, _raw = _seed_state(tmp_path)
    key_file = tmp_path / "audit.key"
    key_file.write_bytes(b"detached audit checkpoint secret key of at least 32 bytes")
    key_file.chmod(0o600)
    checkpoint = tmp_path / "audit-checkpoint.json"
    create_checkpoint(database, checkpoint, key_file)
    archive = tmp_path / "checkpointed-backup.tar"
    destination = tmp_path / "checkpointed-restore"

    created = create_backup(
        database, private_root, archive,
        audit_checkpoint=checkpoint, audit_key_file=key_file,
    )
    assert created["audit_checkpoint_included"] is True
    with pytest.raises(BackupError, match="--audit-key-file is required"):
        verify_backup(archive)
    verified = verify_backup(archive, audit_key_file=key_file)
    assert verified["audit_checkpoint_included"] is True
    with pytest.raises(BackupError, match="--audit-key-file is required"):
        restore_backup(archive, destination)
    restored = restore_backup(archive, destination, audit_key_file=key_file)
    assert restored["audit_checkpoint_included"] is True


def test_restore_accepts_legacy_v2_bundle_without_trial_registrations(tmp_path, monkeypatch):
    database, private_root, _ = _seed_state(tmp_path)
    current = tmp_path / "current.tar"
    legacy = tmp_path / "legacy-v2.tar"
    restored = tmp_path / "legacy-v2-restored"
    create_backup(database, private_root, current)

    with tarfile.open(current, "r:") as source, tarfile.open(legacy, "w:") as output:
        for member in source.getmembers():
            content = source.extractfile(member).read()
            if member.name == "manifest.json":
                manifest = json.loads(content)
                manifest["schema"] = "aetherstack.workbench-state-backup/2"
                content = (json.dumps(manifest, sort_keys=True) + "\n").encode()
            info = tarfile.TarInfo(member.name)
            info.size = len(content)
            info.mode = 0o600
            output.addfile(info, io.BytesIO(content))

    verified = verify_backup(legacy)
    result = restore_backup(legacy, restored)
    assert verified["schema"] == "aetherstack.workbench-state-backup/2"
    assert result["audit_chain"] == {"valid": True, "event_count": 1, "invalid_event_id": None}
    assert result["trial_registration_file_count"] == 0

    # Older backups have no production-gate attestations. Their absence must
    # continue to mean open review gates, never inferred production approval.
    monkeypatch.setattr("app.backend.main.DECISION_DB_PATH", restored / "decision.sqlite3")
    monkeypatch.setattr("app.backend.main.DECISION_SOURCE_ROOT", ROOT)
    request = SimpleNamespace(
        state=SimpleNamespace(identity=SimpleNamespace(subject="recovery-reader", tenant_id="tenant-1", roles=frozenset({"aetherstack:read"}), issuer="https://identity.example", audience="aetherstack-workbench", token_lifetime_seconds=300)),
        app=SimpleNamespace(state=SimpleNamespace(auth_config=SimpleNamespace(mode="oidc_api"))),
    )
    from app.backend import main

    gate_response = main.list_production_gates(request)
    assert gate_response["production_access_granted"] is False
    assert all(gate["status"] == "open" for gate in gate_response["gates"])
    assert all(gate["evidence_bytes_verified"] is False for gate in gate_response["gates"])


def test_backup_restore_preserves_decision_and_operator_feedback(tmp_path):
    database, private_root, _ = _seed_state(tmp_path)
    store = DecisionRecordStore(database, ROOT, private_root)
    outcomes = {
        "total_spend_usd": 10.0,
        "submitted": 2,
        "accepted": 1,
        "on_time": 1,
        "accepted_on_time": 1,
        "human_interventions": 0,
    }
    record = store.create(
        DecisionRecordCreate(
            evidence_status="measured", workload="backup recovery cohort",
            acceptance_rule="automated checks and review", deadline_rule="fixed deadline",
            reversal_condition="retain incumbent on a failed gate", eligible_task_count=2,
            policies={"incumbent": outcomes, "servingPlanner": outcomes, "aetherstack": outcomes},
        ),
        tenant_id="tenant-1", actor_sub="operator-1",
    )
    store.append_operator_event(
        record["id"], tenant_id="tenant-1", actor_sub="operator-1",
        action="decision_record.operator_decision",
        details={"choice": "adopt_aetherstack", "rationale": "Use the measured qualifying policy."},
    )
    store.append_operator_event(
        record["id"], tenant_id="tenant-1", actor_sub="operator-1",
        action="decision_record.outcome",
        details={"status": "implemented", "result": "confirmed", "summary": "Observed outcome recorded."},
    )
    archive = tmp_path / "records-backup.tar"
    destination = tmp_path / "records-restored"

    backup = create_backup(database, private_root, archive)
    restore_backup(archive, destination)
    restored_store = DecisionRecordStore(destination / "decision.sqlite3", ROOT, destination / "private-evidence")

    assert restored_store.verify_audit_chain() == backup["audit_chain"]
    restored = restored_store.get(record["id"], tenant_id="tenant-1", actor_sub="operator-1")
    assert restored["workload"] == "backup recovery cohort"
    assert [entry["action"] for entry in restored["operator_feedback"]] == [
        "decision_record.operator_decision", "decision_record.outcome",
    ]
    assert restored["operator_feedback"][0]["details"]["choice"] == "adopt_aetherstack"


def test_backup_restore_preserves_advisory_production_gate_reviews(tmp_path, monkeypatch):
    database, private_root, _ = _seed_state(tmp_path)
    tenant_id = "tenant-1"
    source_store = DecisionRecordStore(database, ROOT)
    for gate_id in PRODUCTION_GATES:
        reference = f"synthetic:recovery-smoke:{gate_id}"
        source_store.record_production_gate_attestation(
            gate_id,
            ProductionGateAttestation(
                status="satisfied", rationale="Synthetic backup/restore coverage only.",
                review_scope="synthetic local fixture", expires_at="2099-12-31T23:59:59Z",
                evidence_reference=reference,
                evidence_sha256=hashlib.sha256(reference.encode()).hexdigest(),
            ),
            tenant_id=tenant_id, actor_sub="synthetic-operator",
        )
    for gate_id, definition in TRIAL_REVIEW_GATES.items():
        source_store.record_trial_review_attestation(
            gate_id,
            TrialReviewAttestation(status="open", rationale="Synthetic trial review remains open."),
            tenant_id=tenant_id, actor_sub="synthetic-trial-reviewer",
            authorization_role=definition["required_role"],
        )

    archive = tmp_path / "advisory-gates-backup.tar"
    destination = tmp_path / "advisory-gates-restored"
    backup = create_backup(database, private_root, archive)
    restore_backup(archive, destination)
    restored_store = DecisionRecordStore(destination / "decision.sqlite3", ROOT)
    assert restored_store.verify_audit_chain() == backup["audit_chain"]
    statuses = restored_store.production_gate_statuses(tenant_id=tenant_id)
    assert set(statuses) == set(PRODUCTION_GATES)
    assert all(item["status"] == item["recorded_status"] == "satisfied" for item in statuses.values())
    assert all(item["actor_sub"] == "synthetic-operator" for item in statuses.values())
    restored_trial_reviews = restored_store.trial_review_statuses(tenant_id=tenant_id)
    assert set(restored_trial_reviews) == set(TRIAL_REVIEW_GATES)
    assert all(item["status"] == item["recorded_status"] == "open"
               for item in restored_trial_reviews.values())
    assert all(item["actor_sub"] == "synthetic-trial-reviewer"
               and item["authorization_role"] == TRIAL_REVIEW_GATES[gate_id]["required_role"]
               for gate_id, item in restored_trial_reviews.items())

    from app.backend import main
    monkeypatch.setattr(main, "DECISION_DB_PATH", destination / "decision.sqlite3")
    monkeypatch.setattr(main, "DECISION_SOURCE_ROOT", ROOT)
    request = SimpleNamespace(
        state=SimpleNamespace(identity=SimpleNamespace(subject="recovery-reader", tenant_id=tenant_id, roles=frozenset({"aetherstack:read"}), issuer="https://identity.example", audience="aetherstack-workbench", token_lifetime_seconds=300)),
        app=SimpleNamespace(state=SimpleNamespace(auth_config=SimpleNamespace(mode="oidc_api"))),
    )
    gate_response = main.list_production_gates(request)
    assert gate_response["production_access_granted"] is False
    assert all(gate["status"] == "satisfied" for gate in gate_response["gates"])
    assert all(gate["evidence_bytes_verified"] is False for gate in gate_response["gates"])
    assert all(gate["can_record"] is False for gate in gate_response["gates"])
    trial_response = main.list_trial_reviews(request)
    assert trial_response["data_rights_verified"] is False
    assert trial_response["held_out_execution_authorized"] is False
    assert all(review["status"] == "open" and review["can_record"] is False
               for review in trial_response["reviews"])
    assert main.DecisionRecordStore(
        destination / "decision.sqlite3", ROOT,
    ).production_gate_statuses(tenant_id="tenant-2")["identity"]["status"] == "open"

    class AfterReviewExpiry(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2100, 1, 1, tzinfo=timezone.utc if tz else None)

    monkeypatch.setattr("app.backend.decision_records.datetime", AfterReviewExpiry)
    expired_response = main.list_production_gates(request)
    assert expired_response["production_access_granted"] is False
    assert all(gate["status"] == "expired" and gate["recorded_status"] == "satisfied"
               for gate in expired_response["gates"])


def test_backup_restore_preserves_frozen_trial_registration(tmp_path):
    database, private_root, _ = _seed_state(tmp_path)
    registration_root = tmp_path / "source" / "registrations"
    frozen = _freeze_protocol_fixture(tmp_path, registration_root, "tenant-1")
    registration_dir = Path(frozen["registration_dir"])
    archive = tmp_path / "registration-backup.tar"
    destination = tmp_path / "registration-restored"

    result = create_backup(database, private_root, archive, trial_registrations_root=registration_root)
    verified = verify_backup(archive)
    restored = restore_backup(archive, destination)

    restored_registration = destination / "trial-registrations" / registration_dir.relative_to(registration_root)
    assert result["trial_registration_file_count"] == 3
    assert verified["trial_registration_file_count"] == 3
    assert restored["trial_registration_file_count"] == 3
    manifest = json.loads((restored_registration / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["protocol_sha256"] == frozen["protocol_sha256"]
    assert manifest["data_rights_verified"] is False
    assert manifest["execution_authorized"] is False


def test_backup_rejects_tampered_frozen_trial_registration(tmp_path):
    database, private_root, _ = _seed_state(tmp_path)
    registration_root = tmp_path / "source" / "registrations"
    frozen = _freeze_protocol_fixture(tmp_path, registration_root, "tenant-1")
    Path(frozen["registration_dir"], "protocol.md").write_text("tampered", encoding="utf-8")

    with pytest.raises(BackupError, match="does not verify|do not match their content address"):
        create_backup(
            database, private_root, tmp_path / "rejected-backup.tar",
            trial_registrations_root=registration_root,
        )


def test_backup_rejects_missing_explicit_trial_registration_root(tmp_path):
    database, private_root, _ = _seed_state(tmp_path)

    with pytest.raises(BackupError, match="root does not exist"):
        create_backup(
            database, private_root, tmp_path / "missing-registration-backup.tar",
            trial_registrations_root=tmp_path / "registrations-missing",
        )


def test_restore_rejects_tampered_archive_without_creating_destination(tmp_path):
    database, private_root, _ = _seed_state(tmp_path)
    archive = tmp_path / "backup.tar"
    tampered = tmp_path / "tampered.tar"
    destination = tmp_path / "should-not-exist"
    create_backup(database, private_root, archive)

    with tarfile.open(archive, "r:") as source, tarfile.open(tampered, "w:") as output:
        for member in source.getmembers():
            data = source.extractfile(member).read()
            if member.name.startswith("private-evidence/") and member.name.endswith(".json") and ".receipt." not in member.name and ".deleted." not in member.name:
                data = bytes([data[0] ^ 1]) + data[1:]
            info = tarfile.TarInfo(member.name)
            info.size = len(data)
            info.mode = 0o600
            output.addfile(info, io.BytesIO(data))

    with pytest.raises(BackupError, match="hash does not match"):
        restore_backup(tampered, destination)
    with pytest.raises(BackupError, match="hash does not match"):
        verify_backup(tampered)
    assert not destination.exists()


def test_verify_and_restore_reject_cross_tenant_private_namespace(tmp_path):
    database, private_root, _raw = _seed_state(tmp_path)
    archive = tmp_path / "backup.tar"
    forged = tmp_path / "forged-namespace.tar"
    destination = tmp_path / "forged-restore"
    create_backup(database, private_root, archive)

    with tarfile.open(archive, "r:") as source:
        manifest = json.loads(source.extractfile("manifest.json").read())
        member_bytes = {}
        renamed = {}
        for member in source.getmembers():
            new_name = member.name
            if member.name.startswith("private-evidence/"):
                _prefix, _tenant, filename = member.name.split("/", 2)
                new_name = f"private-evidence/tenant-forged/{filename}"
            renamed[member.name] = new_name
            member_bytes[member.name] = source.extractfile(member).read()

    for entry in manifest["files"]:
        entry["path"] = renamed[entry["path"]]
    manifest_bytes = (json.dumps(manifest, sort_keys=True) + "\n").encode()
    with tarfile.open(forged, "w:") as output:
        for old_name, data in member_bytes.items():
            info = tarfile.TarInfo(renamed[old_name])
            if old_name == "manifest.json":
                data = manifest_bytes
            info.size = len(data)
            info.mode = 0o600
            output.addfile(info, io.BytesIO(data))

    with pytest.raises(BackupError, match="invalid tenant namespace"):
        verify_backup(forged)
    with pytest.raises(BackupError, match="invalid tenant namespace"):
        restore_backup(forged, destination)
    assert not destination.exists()


def test_backup_rejects_broken_audit_chain_and_symlinked_evidence(tmp_path):
    database, private_root, _ = _seed_state(tmp_path)
    import sqlite3

    with sqlite3.connect(database) as db:
        db.execute("UPDATE decision_record_audit SET details_json = ?", ('{"tampered":true}',))
    with pytest.raises(BackupError, match="audit chain is invalid"):
        create_backup(database, private_root, tmp_path / "broken-audit.tar")

    database, private_root, _ = _seed_state(tmp_path / "symlink-case")
    outside = tmp_path / "outside.json"
    outside.write_text("private", encoding="utf-8")
    (private_root / "linked.json").symlink_to(outside)
    with pytest.raises(BackupError, match="unsafe entry"):
        create_backup(database, private_root, tmp_path / "unsafe.tar")


def test_backup_rejects_mismatched_private_receipt_and_namespace(tmp_path):
    database, private_root, _raw = _seed_state(tmp_path)
    receipt = next(private_root.rglob("*.receipt.json"))
    content = json.loads(receipt.read_text(encoding="utf-8"))
    content["record_id"] = "different-record"
    receipt.write_text(json.dumps(content), encoding="utf-8")
    with pytest.raises(BackupError, match="receipt does not match"):
        create_backup(database, private_root, tmp_path / "mismatched-receipt.tar")

    receipt.unlink()
    namespace = receipt.parent
    namespace.rename(namespace.with_name("tenant-" + namespace.name))
    with pytest.raises(BackupError, match="invalid tenant namespace"):
        create_backup(database, private_root, tmp_path / "mismatched-namespace.tar")


def test_private_evidence_deletion_tombstone_survives_recovery(tmp_path):
    database, private_root, raw = _seed_state(tmp_path)
    source_store = PrivateEvidenceStore(private_root, ROOT)
    digest = hashlib.sha256(raw).hexdigest()
    assert source_store.delete_record("tenant-1", digest)

    archive = tmp_path / "deleted-evidence-backup.tar"
    destination = tmp_path / "deleted-evidence-restored"
    create_backup(database, private_root, archive)
    verify_backup(archive)
    restore_backup(archive, destination)

    restored_store = PrivateEvidenceStore(destination / "private-evidence", ROOT)
    assert restored_store.get_record("tenant-1", digest) is None
    with pytest.raises(ValueError, match="permanently tombstoned"):
        restored_store.import_record("tenant-1", raw, digest)


def test_backup_refuses_missing_private_evidence_mount(tmp_path):
    database, private_root, _raw = _seed_state(tmp_path)
    private_root.rename(private_root.with_name("private-evidence-unmounted"))
    output = tmp_path / "missing-mount-backup.tar"

    with pytest.raises(BackupError, match="root does not exist"):
        create_backup(database, private_root, output)
    assert not output.exists()


def test_backup_and_restore_destinations_cannot_be_inside_repository(tmp_path):
    database, private_root, _ = _seed_state(tmp_path)

    with pytest.raises(BackupError, match="outside the repository"):
        create_backup(database, private_root, ROOT / "private-backup-should-not-exist.tar")

    archive = tmp_path / "backup.tar"
    create_backup(database, private_root, archive)
    with pytest.raises(BackupError, match="outside the repository"):
        restore_backup(archive, ROOT / "private-restore-should-not-exist")


def test_optional_orchestrator_queue_traces_and_tenant_files_round_trip(tmp_path):
    database, private_root, _ = _seed_state(tmp_path)
    queue = tmp_path / "source" / "orchestrator" / "rlvr_curriculum_queue.jsonl"
    state_root = queue.parent
    state_root.mkdir(parents=True)
    queue.write_text('{"task_sha256":"queue-task"}\n', encoding="utf-8")
    (state_root / "flywheel_failure_traces.jsonl").write_text(
        '{"trace_sha256":"local-trace"}\n', encoding="utf-8"
    )
    tenant_state = state_root / "tenants" / ("a" * 64)
    tenant_state.mkdir(parents=True)
    (tenant_state / queue.name).write_text('{"task_sha256":"tenant-task"}\n', encoding="utf-8")
    (tenant_state / "flywheel_failure_traces.jsonl").write_text(
        '{"trace_sha256":"tenant-trace"}\n', encoding="utf-8"
    )
    archive = tmp_path / "orchestrator-backup.tar"
    destination = tmp_path / "orchestrator-restored"

    backup = create_backup(database, private_root, archive, curriculum_queue=queue)
    result = restore_backup(archive, destination)

    restored = destination / "orchestrator-state"
    assert backup["orchestrator_state_file_count"] == 4
    assert result["orchestrator_state_file_count"] == 4
    assert (restored / queue.name).read_text(encoding="utf-8") == queue.read_text(encoding="utf-8")
    assert (restored / "flywheel_failure_traces.jsonl").read_text(encoding="utf-8") == (
        state_root / "flywheel_failure_traces.jsonl"
    ).read_text(encoding="utf-8")
    assert (restored / "tenants" / ("a" * 64) / queue.name).read_text(encoding="utf-8") == (
        tenant_state / queue.name
    ).read_text(encoding="utf-8")
    assert (restored / "tenants" / ("a" * 64) / "flywheel_failure_traces.jsonl").exists()
