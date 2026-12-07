import hashlib
import json
import sqlite3

from fastapi.testclient import TestClient

from app.backend import main
from app.backend.auth import AuthConfig, Identity
from app.backend.decision_records import DecisionRecordStore
from scripts.verify_restore_acceptance_packet import verify_packet


def test_restore_acceptance_api_is_role_scoped_append_only_and_tenant_scoped(tmp_path, monkeypatch):
    identities = {
        "recovery-owner": Identity(
            subject="operator-recovery", tenant_id="tenant-a",
            roles=frozenset({"aetherstack:read", "aetherstack:write", "aetherstack:gate:recovery"}),
        ),
        "audit-owner": Identity(
            subject="operator-audit", tenant_id="tenant-a",
            roles=frozenset({"aetherstack:read", "aetherstack:write", "aetherstack:gate:audit"}),
        ),
        "identity-owner": Identity(
            subject="operator-identity", tenant_id="tenant-a",
            roles=frozenset({"aetherstack:read", "aetherstack:write", "aetherstack:gate:identity"}),
        ),
        "service-owner": Identity(
            subject="operator-service", tenant_id="tenant-a",
            roles=frozenset({"aetherstack:read", "aetherstack:write", "aetherstack:gate:deployment"}),
        ),
        "data-steward": Identity(
            subject="operator-steward", tenant_id="tenant-a",
            roles=frozenset({"aetherstack:read", "aetherstack:write", "aetherstack:trial:data-steward"}),
        ),
        "decision-owner": Identity(
            subject="operator-decision-owner", tenant_id="tenant-a",
            roles=frozenset({"aetherstack:read", "aetherstack:write", "aetherstack:trial:decision-owner"}),
        ),
        "reader-a": Identity(
            subject="reader-a", tenant_id="tenant-a", roles=frozenset({"aetherstack:read"}),
        ),
        "reader-b": Identity(
            subject="reader-b", tenant_id="tenant-b", roles=frozenset({"aetherstack:read"}),
        ),
        "admin-a": Identity(
            subject="admin-a", tenant_id="tenant-a",
            roles=frozenset({"aetherstack:read", "aetherstack:write", "aetherstack:admin"}),
        ),
    }

    class TokenVerifier:
        def verify(self, token):
            if token not in identities:
                from app.backend.auth import InvalidBearerToken
                raise InvalidBearerToken("unknown test token")
            return identities[token]

    database = tmp_path / "restore-acceptance.sqlite3"
    monkeypatch.setattr(main, "DECISION_DB_PATH", database)
    monkeypatch.setenv("AETHERSTACK_AUTH_MODE", "local")
    restore_id = "a63d8ff9-871d-4a78-a79e-5838c7904786"
    base = f"/api/v1/restore-acceptances/{restore_id}"
    evidence = {
        "status": "accepted", "rationale": "Synthetic restore evidence checked — café.",
        "review_scope": "isolated local restore fixture",
        "evidence_reference": "synthetic:restore-acceptance/archive-check",
        "evidence_sha256": "a" * 64,
    }

    with TestClient(main.app) as client:
        client.app.state.auth_config = AuthConfig(mode="oidc_api")
        client.app.state.token_verifier = TokenVerifier()

        assert client.get(base).status_code == 401
        initial = client.get(base, headers={"Authorization": "Bearer reader-a"})
        assert initial.status_code == 200
        assert initial.json()["owner_checklist_complete"] is False
        assert len(initial.json()["events"]) == 0

        unauthorized = client.post(
            f"{base}/archive_custody", json=evidence,
            headers={"Authorization": "Bearer admin-a"},
        )
        assert unauthorized.status_code == 403
        mismatch = client.post(
            f"{base}/tenant_identity_mapping", json=evidence,
            headers={"Authorization": "Bearer recovery-owner"},
        )
        assert mismatch.status_code == 403

        accepted = client.post(
            f"{base}/archive_custody", json=evidence,
            headers={"Authorization": "Bearer recovery-owner"},
        )
        assert accepted.status_code == 201, accepted.text
        assert accepted.json()["stages"]["archive_custody"]["status"] == "accepted"
        assert accepted.json()["owner_checklist_complete"] is False
        assert accepted.json()["production_access_granted"] is False
        assert accepted.json()["held_out_execution_authorized"] is False

        blocked = client.post(
            f"{base}/archive_custody", json={**evidence, "status": "blocked"},
            headers={"Authorization": "Bearer recovery-owner"},
        )
        assert blocked.status_code == 201
        assert blocked.json()["stages"]["archive_custody"]["status"] == "blocked"
        assert [event["status"] for event in blocked.json()["events"]] == ["accepted", "blocked"]

        assert client.post(
            f"{base}/audit_checkpoint_custody", json=evidence,
            headers={"Authorization": "Bearer audit-owner"},
        ).status_code == 201
        other_tenant = client.get(base, headers={"Authorization": "Bearer reader-b"})
        assert other_tenant.status_code == 200
        assert other_tenant.json()["events"] == []
        assert other_tenant.json()["stages"]["audit_checkpoint_custody"]["status"] == "open"

        stage_owners = {
            "archive_custody": "recovery-owner",
            "audit_checkpoint_custody": "audit-owner",
            "tenant_identity_mapping": "identity-owner",
            "isolated_service_restore": "service-owner",
            "data_rights_separation": "data-steward",
            "decision_owner_acceptance": "decision-owner",
        }
        complete = None
        for stage, token in stage_owners.items():
            response = client.post(
                f"{base}/{stage}", json=evidence,
                headers={"Authorization": f"Bearer {token}"},
            )
            assert response.status_code == 201, response.text
            complete = response.json()
        assert complete["owner_checklist_complete"] is True
        assert len(complete["events"]) == 9
        assert complete["production_access_granted"] is False
        assert complete["held_out_execution_authorized"] is False
        assert complete["recovery_semantics"]["live_cutover_authorized"] is False

        packet_response = client.get(f"{base}/packet", headers={"Authorization": "Bearer reader-a"})
        assert packet_response.status_code == 200
        assert packet_response.headers["content-disposition"].endswith(f"restore-acceptance-{restore_id}.json\"")
        packet = packet_response.json()
        verified = verify_packet(packet)
        assert verified["valid"] is True
        assert verified["restore_event_count"] == 9
        assert verified["owner_checklist_complete"] is True
        assert verified["live_cutover_authorized"] is False
        assert packet["recovery_semantics"] == {
            "checklist_completion_is_live_cutover_approval": False,
            "acceptance_events_performed_restore": False,
            "live_cutover_authorized": False,
        }
        promoted = json.loads(json.dumps(packet))
        promoted["recovery_semantics"]["live_cutover_authorized"] = True
        promoted["packet_sha256"] = hashlib.sha256(json.dumps(
            {key: value for key, value in promoted.items() if key != "packet_sha256"},
            sort_keys=True, separators=(",", ":"), ensure_ascii=False,
        ).encode("utf-8")).hexdigest()
        try:
            verify_packet(promoted)
        except ValueError as exc:
            assert "live cutover approval" in str(exc)
        else:
            raise AssertionError("promoted recovery approval interpretation was accepted")
        changed = {**packet, "owner_checklist_complete": False}
        try:
            verify_packet(changed)
        except ValueError as exc:
            assert "SHA-256 mismatch" in str(exc)
        else:
            raise AssertionError("packet mutation was not detected")

        other_tenant_packet = client.get(f"{base}/packet", headers={"Authorization": "Bearer reader-b"})
        assert other_tenant_packet.status_code == 200
        assert other_tenant_packet.json()["events"] == []
        assert verify_packet(other_tenant_packet.json())["restore_event_count"] == 0

        assert client.get(
            "/api/v1/production-gates", headers={"Authorization": "Bearer reader-a"},
        ).json()["production_access_granted"] is False
        assert client.get(
            "/api/v1/trial/reviews", headers={"Authorization": "Bearer reader-a"},
        ).json()["held_out_execution_authorized"] is False
        production_reviews = client.get(
            "/api/v1/production-gates", headers={"Authorization": "Bearer reader-a"},
        ).json()
        trial_reviews = client.get(
            "/api/v1/trial/reviews", headers={"Authorization": "Bearer reader-a"},
        ).json()
        assert all(gate["status"] == "open" for gate in production_reviews["gates"])
        assert all(review["status"] == "open" for review in trial_reviews["reviews"])
        assert trial_reviews["data_rights_verified"] is False
        assert DecisionRecordStore(database, main.DECISION_SOURCE_ROOT).verify_audit_chain()["valid"] is True
        with sqlite3.connect(database) as db:
            reads = db.execute("SELECT actor_sub, tenant_id, action, details_json FROM decision_record_audit WHERE action='production_gate.export_read'").fetchall()
        assert reads and all(row[0] == "reader-a" and row[1] == "tenant-a" for row in reads)
        assert all(json.loads(row[3]) == {"method": "GET", "resource": "tenant_production_gates"} for row in reads)

        assert client.get(
            "/api/v1/restore-acceptances/not-a-uuid", headers={"Authorization": "Bearer reader-a"},
        ).status_code == 422
        assert client.post(
            f"{base}/not-a-stage", json=evidence,
            headers={"Authorization": "Bearer recovery-owner"},
        ).status_code == 404
