import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.backend.main import ProviderFeedbackAnchorObservationRequest, observe_provider_feedback_anchor
from app.backend.provider_adapter_runtime import load_feedback_anchor_observers


class _Registry:
    enabled = True
    acceptance_sha256 = "a" * 64

    def has_provider(self, provider_id):
        return provider_id == "fixture-provider"

    def verify_provider_receipt_public_key(self, provider_id, path):
        assert hashlib.sha256(path.read_bytes()).hexdigest() == hashlib.sha256(b"provider public key").hexdigest()


class _Observer:
    provider_id = "fixture-provider"

    def observe(self, actor_id, provider_id, anchor, previous, transition):
        return {"audit_actor": actor_id, "provider_id": provider_id,
                "feedback_audit_anchor_verified": True}


def _request(*, mode="oidc_api", roles=(), tenant="tenant-a", observers=None):
    identity = SimpleNamespace(issuer="https://issuer.invalid", subject="operator-17",
                               tenant_id=tenant, roles=frozenset(roles))
    app = SimpleNamespace(state=SimpleNamespace(auth_config=SimpleNamespace(mode=mode),
        feedback_anchor_observers=observers or {}))
    return SimpleNamespace(app=app, state=SimpleNamespace(identity=identity))


def test_observer_config_uses_external_config_digest_and_public_key_pins(tmp_path):
    (tmp_path / "custodian.pem").write_bytes(b"custodian public key")
    (tmp_path / "provider.pem").write_bytes(b"provider public key")
    config = {"schema": "aetherstack.provider-feedback-anchor-observer-config/1",
        "config_id": "fixture-config", "tenants": [{
            "tenant_namespace": hashlib.sha256(b"tenant-a").hexdigest(),
            "provider_id": "fixture-provider", "acceptance_sha256": "a" * 64,
            "custodian_public_key": "custodian.pem",
            "custodian_public_key_sha256": hashlib.sha256(b"custodian public key").hexdigest(),
            "expected_latest_anchor_sha256": "b" * 64,
            "provider_receipt_public_key": "provider.pem"}]}
    raw = json.dumps(config, separators=(",", ":")).encode()
    path = tmp_path / "observers.json"
    path.write_bytes(raw)
    observers = load_feedback_anchor_observers(path, hashlib.sha256(raw).hexdigest(),
        {"fixture-provider": _Registry()})
    assert list(observers) == [hashlib.sha256(b"tenant-a").hexdigest()]
    with pytest.raises(ValueError, match="config_pin_mismatch"):
        load_feedback_anchor_observers(path, "0" * 64, {"fixture-provider": _Registry()})


def test_feedback_anchor_route_requires_oidc_audit_role_and_pinned_tenant_config():
    body = ProviderFeedbackAnchorObservationRequest(provider_id="fixture-provider", anchor_json="{}")
    with pytest.raises(HTTPException) as role_error:
        observe_provider_feedback_anchor(_request(roles={"aetherstack:governance:reviewer"}), body)
    assert role_error.value.status_code == 403
    with pytest.raises(HTTPException) as missing_config:
        observe_provider_feedback_anchor(_request(roles={"aetherstack:gate:audit"}), body)
    assert missing_config.value.status_code == 503


def test_feedback_anchor_route_scopes_observer_by_tenant_and_audits_oidc_subject():
    namespace = hashlib.sha256(b"tenant-a").hexdigest()
    body = ProviderFeedbackAnchorObservationRequest(provider_id="fixture-provider", anchor_json="{}")
    response = observe_provider_feedback_anchor(_request(
        roles={"aetherstack:gate:audit"}, observers={namespace: _Observer()}), body)
    assert response["audit_actor"] == "operator-17"
    assert response["production_access_granted"] is False
    wrong_tenant = _request(roles={"aetherstack:gate:audit"}, tenant="tenant-b",
        observers={namespace: _Observer()})
    with pytest.raises(HTTPException) as error:
        observe_provider_feedback_anchor(wrong_tenant, body)
    assert error.value.status_code == 503


def test_feedback_anchor_route_does_not_allow_request_selected_provider():
    namespace = hashlib.sha256(b"tenant-a").hexdigest()
    body = ProviderFeedbackAnchorObservationRequest(provider_id="other-provider", anchor_json="{}")
    with pytest.raises(HTTPException) as error:
        observe_provider_feedback_anchor(_request(roles={"aetherstack:gate:audit"},
            observers={namespace: _Observer()}), body)
    assert error.value.status_code == 403
