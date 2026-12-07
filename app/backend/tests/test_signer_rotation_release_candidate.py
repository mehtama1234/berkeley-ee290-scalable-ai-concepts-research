import hashlib
import io
import json
import os
from datetime import datetime, timezone

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.backend.tests.test_signer_rotation_deployment_gate import _packet_and_paths
from scripts.evaluate_signer_rotation_release_candidate import (
    REQUIRED_GATES,
    _api_endpoint,
    evaluate_candidate,
    fetch_gate_export,
    main,
    sign_candidate_evaluation,
)
from scripts.signer_rotation_controller import verify_candidate_against_live_workbench

NOW = datetime.now(timezone.utc)


def _all_gates(packet):
    statuses = []
    for gate_id, role in REQUIRED_GATES.items():
        if gate_id == "deployment":
            statuses.append({
                "id": "deployment", "required_role": role, "authorization_role": role,
                "status": "satisfied", "recorded_status": "satisfied",
                "review_scope": packet["evidence"]["environment_scope"],
                "expires_at": "2099-01-01T00:00:00Z",
                "occurred_at": NOW.isoformat().replace("+00:00", "Z"),
                "evidence_reference": "/approved/release/deployment-handoff.json",
                "evidence_sha256": packet["handoff_sha256"],
                "actor_sub": "deployment-owner", "rationale": "Reviewed exact deployment handoff.",
            })
        else:
            statuses.append({
                "id": gate_id, "required_role": role, "authorization_role": role,
                "status": "satisfied", "recorded_status": "satisfied",
                "review_scope": packet["evidence"]["environment_scope"],
                "expires_at": "2099-01-01T00:00:00Z",
                "occurred_at": NOW.isoformat().replace("+00:00", "Z"),
                "evidence_reference": f"/approved/gates/{gate_id}.json",
                "evidence_sha256": hashlib.sha256(gate_id.encode()).hexdigest(),
                "actor_sub": f"{gate_id}-owner", "rationale": f"Reviewed {gate_id} evidence.",
            })
    return {
        "generated_at": NOW.isoformat().replace("+00:00", "Z"),
        "tenant_namespace": hashlib.sha256(b"tenant-a").hexdigest(),
        "production_access_granted": False,
        "gates": statuses,
    }


def test_release_candidate_allows_only_complete_matching_gates_and_never_authorizes_deploy(tmp_path):
    packet, handoff_path, _ = _packet_and_paths(tmp_path)
    export = _all_gates(packet)
    report = evaluate_candidate(handoff_path, json.dumps(export).encode(), "tenant-a",
                                api_endpoint="https://workbench.example/api/v1/production-gates",
                                api_origin="https://workbench.example", now=NOW)
    assert report["candidate_decision"] == "allow"
    assert report["blockers"] == []
    assert len(report["verified_gate_summaries"]) == 5
    assert report["external_release_authorized"] is False
    assert report["deployment_triggered"] is False
    assert report["production_readiness"] is False


@pytest.mark.parametrize("mutation,blocker", [
    (lambda export: export["gates"].remove(next(g for g in export["gates"] if g["id"] == "identity")), "identity:missing"),
    (lambda export: next(g for g in export["gates"] if g["id"] == "recovery").update(status="open", recorded_status="open"), "recovery:not_currently_accepted"),
    (lambda export: next(g for g in export["gates"] if g["id"] == "audit_retention").update(authorization_role="aetherstack:admin"), "audit_retention:role_unverified"),
    (lambda export: next(g for g in export["gates"] if g["id"] == "tenant_isolation").update(review_scope="other environment"), "tenant_isolation:environment_scope_mismatch"),
])
def test_release_candidate_denies_missing_or_unmatched_gate_evidence(tmp_path, mutation, blocker):
    packet, handoff_path, _ = _packet_and_paths(tmp_path)
    export = _all_gates(packet)
    mutation(export)
    report = evaluate_candidate(handoff_path, json.dumps(export).encode(), "tenant-a",
                                api_endpoint="https://workbench.example/api/v1/production-gates",
                                api_origin="https://workbench.example", now=NOW)
    assert report["candidate_decision"] == "deny"
    assert blocker in report["blockers"]
    assert report["external_release_authorized"] is False


def test_release_candidate_records_accepted_exceptions_for_controller_policy(tmp_path):
    packet, handoff_path, _ = _packet_and_paths(tmp_path)
    export = _all_gates(packet)
    isolation = next(g for g in export["gates"] if g["id"] == "tenant_isolation")
    isolation.update(status="accepted_exception", recorded_status="accepted_exception")
    report = evaluate_candidate(handoff_path, json.dumps(export).encode(), "tenant-a",
                                api_endpoint="https://workbench.example/api/v1/production-gates",
                                api_origin="https://workbench.example", now=NOW)
    assert report["candidate_decision"] == "allow"
    assert report["accepted_exceptions"] == ["tenant_isolation"]
    assert report["external_release_authorized"] is False


def test_api_url_requires_https_and_constructs_scoped_endpoint():
    assert _api_endpoint("https://workbench.example/") == (
        "https://workbench.example/api/v1/production-gates", "https://workbench.example",
    )
    with pytest.raises(ValueError, match="must_be_https"):
        _api_endpoint("http://workbench.example")


def test_live_fetch_sends_bearer_without_redirecting_or_exposing_it(tmp_path):
    payload = json.dumps({"ok": True}).encode()

    class FakeResponse(io.BytesIO):
        headers = {"Content-Type": "application/json"}
        def geturl(self):
            return "https://workbench.example/api/v1/production-gates"
        def getcode(self):
            return 200

    class FakeOpener:
        def __init__(self):
            self.request = None
        def open(self, request, timeout):
            self.request = request
            assert timeout == 10
            return FakeResponse(payload)

    fake = FakeOpener()
    raw, endpoint, origin = fetch_gate_export(
        "https://workbench.example", "short-lived-token",
        opener_factory=lambda *_handlers: fake,
    )
    assert raw == payload
    assert endpoint == "https://workbench.example/api/v1/production-gates"
    assert origin == "https://workbench.example"
    assert fake.request.get_header("Authorization") == "Bearer short-lived-token"


def test_live_fetch_rejects_response_origin_change(tmp_path):
    class FakeResponse(io.BytesIO):
        headers = {"Content-Type": "application/json"}
        def geturl(self):
            return "https://other.example/api/v1/production-gates"
        def getcode(self):
            return 200

    class FakeOpener:
        def open(self, request, timeout):
            return FakeResponse(b"{}")

    with pytest.raises(ValueError, match="origin_mismatch"):
        fetch_gate_export("https://workbench.example", "short-lived-token",
                          opener_factory=lambda *_handlers: FakeOpener())


def test_cli_fetches_current_gate_state_and_writes_private_nondeploying_report(tmp_path, monkeypatch):
    import scripts.evaluate_signer_rotation_release_candidate as adapter
    packet, handoff_path, _ = _packet_and_paths(tmp_path)
    raw = json.dumps(_all_gates(packet)).encode()
    monkeypatch.setenv("AETHERSTACK_RELEASE_CONTROLLER_BEARER_TOKEN", "short-lived-token")
    monkeypatch.setattr(adapter, "fetch_gate_export", lambda url, token: (
        raw, "https://workbench.example/api/v1/production-gates", "https://workbench.example",
    ))
    output = tmp_path / "candidate-decision.json"
    key=Ed25519PrivateKey.generate(); signing_key=tmp_path/"evaluator-private.pem"
    signing_key.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())); os.chmod(signing_key,0o600)
    monkeypatch.setattr(__import__("sys"), "argv", ["evaluate_signer_rotation_release_candidate.py",
        "--handoff", str(handoff_path), "--api-url", "https://workbench.example",
        "--tenant-id", "tenant-a", "--signing-key", str(signing_key), "--output", str(output)])
    assert main() == 0
    report = json.loads(output.read_text())
    assert report["candidate_decision"] == "allow"
    assert report["external_release_authorized"] is False
    assert report["deployment_triggered"] is False
    assert report["evaluation_signature"]["algorithm"]=="Ed25519"
    assert "short-lived-token" not in output.read_text()


def test_cli_emits_auditable_deny_when_a_required_gate_is_open(tmp_path, monkeypatch):
    import scripts.evaluate_signer_rotation_release_candidate as adapter
    packet, handoff_path, _ = _packet_and_paths(tmp_path)
    export = _all_gates(packet)
    next(g for g in export["gates"] if g["id"] == "recovery").update(status="open", recorded_status="open")
    raw = json.dumps(export).encode()
    monkeypatch.setenv("AETHERSTACK_RELEASE_CONTROLLER_BEARER_TOKEN", "short-lived-token")
    monkeypatch.setattr(adapter, "fetch_gate_export", lambda _url, _token: (
        raw, "https://workbench.example/api/v1/production-gates", "https://workbench.example",
    ))
    output = tmp_path / "deny-decision.json"
    key=Ed25519PrivateKey.generate(); signing_key=tmp_path/"evaluator-private.pem"
    signing_key.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())); os.chmod(signing_key,0o600)
    monkeypatch.setattr(__import__("sys"), "argv", ["evaluate_signer_rotation_release_candidate.py",
        "--handoff", str(handoff_path), "--api-url", "https://workbench.example",
        "--tenant-id", "tenant-a", "--signing-key", str(signing_key), "--output", str(output)])
    assert main() == 3
    report = json.loads(output.read_text())
    assert report["candidate_decision"] == "deny"
    assert "recovery:not_currently_accepted" in report["blockers"]
    assert len(report["gate_export_sha256"]) == 64
    assert report["external_release_authorized"] is False


def test_candidate_evaluation_signature_binds_report_bytes(tmp_path):
    key=Ed25519PrivateKey.generate(); private=tmp_path/"evaluator-private.pem"
    private.write_bytes(key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())); os.chmod(private,0o600)
    report=sign_candidate_evaluation({"schema":"test","candidate_decision":"deny"},private)
    public=key.public_key()
    signature=report.pop("evaluation_signature")
    der=public.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    assert signature["key_id"]==hashlib.sha256(der).hexdigest()
    from scripts.decision_review_registry_checkpoint import canonical_digest
    public.verify(__import__("base64").b64decode(signature["signature_base64"]),
                  b"aetherstack-signer-rotation-candidate-evaluation-v1\0"+canonical_digest(report).encode())
    report["candidate_decision"]="allow"
    with pytest.raises(Exception):
        public.verify(__import__("base64").b64decode(signature["signature_base64"]),
                      b"aetherstack-signer-rotation-candidate-evaluation-v1\0"+canonical_digest(report).encode())


def test_controller_live_fetch_recomputes_candidate_and_rejects_drift(tmp_path,monkeypatch):
    import scripts.evaluate_signer_rotation_release_candidate as adapter
    packet,handoff_path,_=_packet_and_paths(tmp_path)
    export=_all_gates(packet)
    export["controller_fetch_identity"]={"subject":"svc:controller","tenant_namespace":hashlib.sha256(b"tenant-a").hexdigest(),
      "issuer":"https://idp.example/issuer","audience":"aetherstack-workbench","roles":["aetherstack:read"],
      "token_lifetime_seconds":240}
    raw=json.dumps(export).encode()
    endpoint="https://workbench.example/api/v1/production-gates"
    monkeypatch.setattr(adapter,"fetch_gate_export",lambda _url,_token:(raw,endpoint,"https://workbench.example"))
    report=evaluate_candidate(handoff_path,raw,"tenant-a",api_endpoint=endpoint,api_origin="https://workbench.example")
    acceptance={"service_subject":"svc:controller","tenant_namespace":hashlib.sha256(b"tenant-a").hexdigest(),
      "issuer":"https://idp.example/issuer","audience":"aetherstack-workbench","roles":["aetherstack:read"],
      "max_token_lifetime_seconds":300}
    verified=verify_candidate_against_live_workbench(report,handoff_path=handoff_path,api_url="https://workbench.example",
      tenant_id="tenant-a",bearer_token="short-lived-token",identity_acceptance=acceptance)
    assert verified["live_gate_export_sha256"]==report["gate_export_sha256"]
    changed={**report,"handoff_sha256":"f"*64}
    with pytest.raises(ValueError,match="differs_from_live_workbench_state"):
        verify_candidate_against_live_workbench(changed,handoff_path=handoff_path,api_url="https://workbench.example",
          tenant_id="tenant-a",bearer_token="short-lived-token",identity_acceptance=acceptance)
    wrong_subject={**acceptance,"service_subject":"svc:unexpected"}
    with pytest.raises(ValueError,match="token_identity_does_not_match_acceptance"):
        verify_candidate_against_live_workbench(report,handoff_path=handoff_path,api_url="https://workbench.example",
          tenant_id="tenant-a",bearer_token="short-lived-token",identity_acceptance=wrong_subject)
    with pytest.raises(ValueError,match="token_identity_does_not_match_acceptance"):
        verify_candidate_against_live_workbench(report,handoff_path=handoff_path,api_url="https://workbench.example",
          tenant_id="tenant-a",bearer_token="short-lived-token",identity_acceptance={**acceptance,"roles":["aetherstack:read","aetherstack:write"]})
    long_lived={**export,"controller_fetch_identity":{**export["controller_fetch_identity"],"token_lifetime_seconds":301}}
    long_raw=json.dumps(long_lived).encode()
    monkeypatch.setattr(adapter,"fetch_gate_export",lambda _url,_token:(long_raw,endpoint,"https://workbench.example"))
    with pytest.raises(ValueError,match="token_lifetime_does_not_match_acceptance"):
        verify_candidate_against_live_workbench(report,handoff_path=handoff_path,api_url="https://workbench.example",
          tenant_id="tenant-a",bearer_token="short-lived-token",identity_acceptance=acceptance)
