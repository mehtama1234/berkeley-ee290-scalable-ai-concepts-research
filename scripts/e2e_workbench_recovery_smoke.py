#!/usr/bin/env python3
"""Exercise the documented Workbench backup, verify, and isolated restore CLI."""
from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.backend.decision_records import DecisionRecordStore
from app.backend.private_evidence import PrivateEvidenceStore
from app.backend.production_gates import (
    PRODUCTION_GATES, TRIAL_REVIEW_GATES, ProductionGateAttestation,
    RestoreAcceptanceAttestation, TrialReviewAttestation,
)
from scripts.verify_restore_acceptance_packet import verify_checkpoint_anchor, verify_packet
from scripts.audit_checkpoint import verify_checkpoint


def _run(*args: str) -> dict:
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts/workbench_state_backup.py"), *args],
        cwd=ROOT, check=True, capture_output=True, text=True,
    )
    return json.loads(result.stdout)


def _files(root: Path) -> dict[str, bytes]:
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in sorted(root.rglob("*")) if path.is_file()
    }


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="aetherstack-recovery-smoke-") as temp_name:
        temp = Path(temp_name)
        state = temp / "source"
        database = state / "decision.sqlite3"
        private_root = state / "private-evidence"
        orchestrator_root = state / "orchestrator"
        registrations_root = state / "registrations"
        output = temp / "verified-backup.tar"
        checkpoint = temp / "audit-checkpoint.json"
        key_file = temp / "audit.key"
        identity_export = temp / "identity-export.synthetic.json"
        restore_map = temp / "tenant-map.json"
        destination = temp / "isolated-restore"

        store = DecisionRecordStore(database, ROOT)
        store.record_private_evidence_action(
            actor_sub="smoke-operator", tenant_id="smoke-tenant",
            action="private_evidence.import", record_id="synthetic-record",
        )
        for gate_id in PRODUCTION_GATES:
            reference = f"synthetic:recovery-smoke:{gate_id}"
            store.record_production_gate_attestation(
                gate_id,
                ProductionGateAttestation(
                    status="satisfied", rationale="Synthetic backup/restore coverage only.",
                    review_scope="synthetic local fixture", expires_at="2099-12-31T23:59:59Z",
                    evidence_reference=reference,
                    evidence_sha256=hashlib.sha256(reference.encode()).hexdigest(),
                ),
                tenant_id="smoke-tenant", actor_sub="smoke-operator",
            )
        for gate_id, definition in TRIAL_REVIEW_GATES.items():
            store.record_trial_review_attestation(
                gate_id,
                TrialReviewAttestation(status="open", rationale="Synthetic recovery fixture; review remains open."),
                tenant_id="smoke-tenant", actor_sub="synthetic-trial-reviewer",
                authorization_role=definition["required_role"],
            )
        prior_restore_id = str(uuid4())
        store.record_restore_acceptance(
            prior_restore_id, "archive_custody",
            RestoreAcceptanceAttestation(
                status="accepted", rationale="Synthetic earlier restore review only.",
                review_scope="synthetic recovery drill", evidence_reference="synthetic:prior-archive-check",
                evidence_sha256=hashlib.sha256(b"synthetic prior archive check").hexdigest(),
            ),
            tenant_id="smoke-tenant", actor_sub="synthetic-recovery-custodian",
            authorization_role="aetherstack:gate:recovery",
        )
        payload = (ROOT / "data/exports/federated-evidence/signaldesk-inference-aware-test-time-scaling.json").read_bytes()
        object_digest = hashlib.sha256(payload).hexdigest()
        PrivateEvidenceStore(private_root, ROOT).import_record("smoke-tenant", payload, object_digest)

        orchestrator_root.mkdir(parents=True)
        queue = orchestrator_root / "rlvr_curriculum_queue.jsonl"
        queue.write_text('{"task_sha256":"synthetic-queue-task"}\n', encoding="utf-8")
        (orchestrator_root / "flywheel_failure_traces.jsonl").write_text(
            '{"trace_sha256":"synthetic-local-trace"}\n', encoding="utf-8",
        )
        tenant_state = orchestrator_root / "tenants" / ("a" * 64)
        tenant_state.mkdir(parents=True)
        (tenant_state / queue.name).write_text(
            '{"task_sha256":"synthetic-tenant-task"}\n', encoding="utf-8",
        )
        (tenant_state / "flywheel_failure_traces.jsonl").write_text(
            '{"trace_sha256":"synthetic-tenant-trace"}\n', encoding="utf-8",
        )
        registrations_root.mkdir()

        key_file.write_bytes(secrets.token_bytes(32))
        os.chmod(key_file, 0o600)
        checkpoint_result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/audit_checkpoint.py"), "create",
             "--database", str(database), "--key-file", str(key_file), "--checkpoint", str(checkpoint)],
            cwd=ROOT, check=True, capture_output=True, text=True,
        )
        checkpoint_info = json.loads(checkpoint_result.stdout)

        source_private = _files(private_root)
        source_orchestrator = _files(orchestrator_root)
        backup = _run(
            "backup", "--database", str(database), "--private-evidence-root", str(private_root),
            "--trial-registrations-root", str(registrations_root),
            "--curriculum-queue", str(queue), "--audit-checkpoint", str(checkpoint),
            "--audit-key-file", str(key_file), "--output", str(output),
        )
        verified = _run(
            "verify", "--archive", str(output), "--audit-key-file", str(key_file),
            "--expected-sha256", backup["sha256"],
        )
        restored = _run(
            "restore", "--archive", str(output), "--audit-key-file", str(key_file),
            "--destination", str(destination),
        )
        identity_export.write_text('{"tenant_id":"smoke-tenant"}\n', encoding="utf-8")
        restore_map.write_text(json.dumps({
            "schema": "aetherstack.private-tenant-restore-map/1",
            "identity_source": {
                "reference": "synthetic:recovery-smoke/identity-export",
                "sha256": hashlib.sha256(identity_export.read_bytes()).hexdigest(),
            },
            "review": {
                "role": "aetherstack:gate:identity",
                "reviewer_reference": "synthetic:recovery-smoke/identity-owner",
                "reviewed_at": "2026-12-06T12:00:00Z",
            },
            "tenants": [{"tenant_id": "smoke-tenant"}],
        }), encoding="utf-8")
        os.chmod(restore_map, 0o600)
        mapping_result = subprocess.run(
            [sys.executable, str(ROOT / "scripts/check_private_tenant_restore_map.py"),
             "--private-evidence-root", str(destination / "private-evidence"),
             "--mapping", str(restore_map)],
            cwd=ROOT, check=True, capture_output=True, text=True,
        )
        mapping_report = json.loads(mapping_result.stdout)
        if (mapping_report.get("status") != "namespace_mapping_matches"
                or mapping_report.get("production_access_granted") is not False
                or mapping_report.get("held_out_execution_authorized") is not False):
            raise RuntimeError("synthetic tenant-restore mapping check did not stay mechanics-only")

        restored_store = DecisionRecordStore(destination / "decision.sqlite3", ROOT)
        audit = restored_store.verify_audit_chain()
        if audit != backup["audit_chain"] or not audit["valid"]:
            raise RuntimeError("restored audit chain did not match the verified backup")
        restored_acceptance = restored_store.restore_acceptance_status(
            prior_restore_id, tenant_id="smoke-tenant",
        )
        if (len(restored_acceptance["events"]) != 1
                or restored_acceptance["stages"]["archive_custody"]["status"] != "accepted"
                or restored_acceptance["production_access_granted"] is not False
                or restored_acceptance["held_out_execution_authorized"] is not False
                or restored_acceptance["recovery_semantics"]["live_cutover_authorized"] is not False):
            raise RuntimeError("append-only restore acceptance did not survive recovery or changed authorization")
        recovery_packet = restored_store.restore_acceptance_packet(
            prior_restore_id, tenant_id="smoke-tenant",
        )
        packet_check = verify_packet(recovery_packet)
        verify_checkpoint_anchor(
            recovery_packet,
            verify_checkpoint(destination / "decision.sqlite3", checkpoint, key_file),
        )
        if packet_check["restore_event_count"] != 1 or packet_check["live_cutover_authorized"] is not False:
            raise RuntimeError("restored acceptance packet did not pass offline consistency verification")
        restored_gate_reviews = restored_store.production_gate_statuses(tenant_id="smoke-tenant")
        if set(restored_gate_reviews) != set(PRODUCTION_GATES) or any(
            item["status"] != "satisfied" or item["recorded_status"] != "satisfied"
            or item["actor_sub"] != "smoke-operator"
            for item in restored_gate_reviews.values()
        ):
            raise RuntimeError("advisory production-gate reviews did not survive restore")
        restored_trial_reviews = restored_store.trial_review_statuses(tenant_id="smoke-tenant")
        if set(restored_trial_reviews) != set(TRIAL_REVIEW_GATES) or any(
            item["status"] != "open" or item["recorded_status"] != "open"
            or item["actor_sub"] != "synthetic-trial-reviewer"
            or item["authorization_role"] != TRIAL_REVIEW_GATES[gate_id]["required_role"]
            for gate_id, item in restored_trial_reviews.items()
        ):
            raise RuntimeError("advisory trial review records did not survive restore")
        if _files(destination / "private-evidence") != source_private:
            raise RuntimeError("restored private evidence bytes differ from the source")
        restored_private = PrivateEvidenceStore(destination / "private-evidence", ROOT)
        if restored_private.get_record("smoke-tenant", object_digest) != payload:
            raise RuntimeError("restored evidence is not visible in its owning tenant namespace")
        if restored_private.get_record("other-smoke-tenant", object_digest) is not None:
            raise RuntimeError("restored evidence became visible to a different tenant")
        if _files(destination / "orchestrator-state") != source_orchestrator:
            raise RuntimeError("restored orchestrator state bytes differ from the source")
        if verified["sha256"] != backup["sha256"] or restored["audit_chain"] != audit:
            raise RuntimeError("verify or restore summary disagrees with the created backup")
        if checkpoint_info["audit_event_count"] != audit["event_count"]:
            raise RuntimeError("detached checkpoint does not cover the restored audit history")
        if backup["orchestrator_state_file_count"] != 4 or backup["private_evidence_file_count"] != 2:
            raise RuntimeError("the smoke bundle did not include all seeded local state")

        from app.backend import main
        from app.backend.auth import Identity
        from types import SimpleNamespace

        main.DECISION_DB_PATH = destination / "decision.sqlite3"
        main.DECISION_SOURCE_ROOT = ROOT
        restored_gate_response = main.list_production_gates(SimpleNamespace(
            state=SimpleNamespace(identity=Identity(
                subject="smoke-operator", tenant_id="smoke-tenant", issuer="https://identity.example.test",
                audience="aetherstack-workbench", token_lifetime_seconds=300,
                roles=frozenset({"aetherstack:read"}),
            )),
            app=SimpleNamespace(state=SimpleNamespace(
                auth_config=SimpleNamespace(mode="oidc_api"),
            )),
        ))
        if restored_gate_response["production_access_granted"] is not False or any(
            gate["status"] != "satisfied" or gate["evidence_bytes_verified"] is not False
            or gate["can_record"] is not False
            for gate in restored_gate_response["gates"]
        ):
            raise RuntimeError("restored gate reviews changed runtime authorization or evidence verification")
        restored_trial_response = main.list_trial_reviews(SimpleNamespace(
            state=SimpleNamespace(identity=Identity(
                subject="smoke-operator", tenant_id="smoke-tenant", issuer="https://identity.example.test",
                audience="aetherstack-workbench", token_lifetime_seconds=300,
                roles=frozenset({"aetherstack:read"}),
            )),
            app=SimpleNamespace(state=SimpleNamespace(
                auth_config=SimpleNamespace(mode="oidc_api"),
            )),
        ))
        if restored_trial_response["data_rights_verified"] is not False or any(
            review["status"] != "open" or review["can_record"] is not False
            for review in restored_trial_response["reviews"]
        ) or restored_trial_response["held_out_execution_authorized"] is not False:
            raise RuntimeError("restored advisory trial reviews changed data-rights or held-out authorization")
        from app.backend import decision_records

        class AfterReviewExpiry(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(2100, 1, 1, tzinfo=timezone.utc if tz else None)

        decision_records.datetime = AfterReviewExpiry
        expired_gate_response = main.list_production_gates(SimpleNamespace(
            state=SimpleNamespace(identity=Identity(
                subject="smoke-operator", tenant_id="smoke-tenant", issuer="https://identity.example.test",
                audience="aetherstack-workbench", token_lifetime_seconds=300,
                roles=frozenset({"aetherstack:read"}),
            )),
            app=SimpleNamespace(state=SimpleNamespace(
                auth_config=SimpleNamespace(mode="oidc_api"),
            )),
        ))
        if expired_gate_response["production_access_granted"] is not False or any(
            gate["status"] != "expired" or gate["recorded_status"] != "satisfied"
            for gate in expired_gate_response["gates"]
        ):
            raise RuntimeError("restored gate review expiry changed the advisory-only boundary")

        print(json.dumps({
            "status": "passed",
            "synthetic_only": True,
            "recovery_scope": "isolated_restore_mechanics_only",
            "archive_sha256": backup["sha256"],
            "audit_event_count": audit["event_count"],
            "private_evidence_files_verified": backup["private_evidence_file_count"],
            "orchestrator_state_files_verified": backup["orchestrator_state_file_count"],
            "detached_checkpoint_verified": verified["audit_checkpoint_included"],
            "trial_registration_root_validated": True,
            "tenant_restore_mapping_mechanics_checked": True,
            "restore_acceptance_events_verified": len(restored_acceptance["events"]),
            "restore_destination_was_isolated": True,
            "production_gate_reviews_verified": len(restored_gate_reviews),
            "trial_review_records_verified": len(restored_trial_reviews),
            "data_rights_verified": restored_trial_response["data_rights_verified"],
            "held_out_execution_authorized": restored_trial_response["held_out_execution_authorized"],
            "production_access_granted": restored_gate_response["production_access_granted"],
            "live_cutover_authorized": False,
            "deployment_triggered": False,
            "production_readiness": False,
            "gate_reviews_expired_after_restore": all(
                gate["status"] == "expired" for gate in expired_gate_response["gates"]
            ),
            "gate_evidence_bytes_verified": all(
                gate["evidence_bytes_verified"] for gate in restored_gate_response["gates"]
            ),
        }, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
