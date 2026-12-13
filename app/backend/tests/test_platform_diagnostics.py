"""Tests for Wave 7 Slice 1: Platform Diagnostics APIRouter & warning-free OpenAPI schema."""
from __future__ import annotations

import warnings

import pytest
from fastapi.testclient import TestClient

from app.backend.main import app
from app.backend.middleware import reset_middleware_metrics, reset_rate_limiter
from scripts.check_openapi_contracts import validate_openapi_schema


@pytest.fixture(autouse=True)
def _clean_env_and_middleware(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.delenv("AETHERSTACK_POSTGRES_DSN", raising=False)
    monkeypatch.delenv("AETHERSTACK_RATE_LIMIT_RPS", raising=False)
    monkeypatch.delenv("AETHERSTACK_RATE_LIMIT_BURST", raising=False)
    reset_rate_limiter()
    reset_middleware_metrics()
    yield
    reset_rate_limiter()
    reset_middleware_metrics()


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as live:
        yield live


def test_platform_diagnostics_endpoint_contract(client: TestClient):
    response = client.get("/api/v1/platform/diagnostics")
    assert response.status_code == 200
    assert "no-store" in response.headers["cache-control"].lower()

    data = response.json()
    assert data["status"] == "ok"

    # Storage diagnostics
    storage = data["storage"]
    assert storage["active_backend"] == "sqlite_local"
    assert storage["postgres_dsn_configured"] is False
    assert storage["rls_ddl_path"] == "deploy/db/001_aetherstack_rls_schema.sql"
    assert storage["rls_ddl_exists"] is True
    assert storage["rls_ddl_valid"] is True
    assert storage["passed"] is True
    assert storage["missing_invariants"] == []
    assert set(storage["checked_tables"]) >= {
        "aetherstack_decision_records",
        "aetherstack_audit_events",
        "aetherstack_private_evidence_meta",
    }

    # Middleware diagnostics
    middleware = data["middleware"]
    assert middleware["w3c_traceparent_enabled"] is True
    assert middleware["rate_limit_rps"] == 0.0
    assert isinstance(middleware["counters"], dict)
    assert "requests_total" in middleware["counters"]

    # Planes 1-5 summary & deploy artifacts
    planes = data["planes"]
    assert len(planes) == 5
    assert [p["plane"] for p in planes] == [1, 2, 3, 4, 5]
    ports = {p["plane"]: p["local_port"] for p in planes}
    assert ports == {1: 8000, 2: 8090, 3: 8091, 4: 8092, 5: None}

    deploy_artifacts = data["deploy_artifacts"]
    assert deploy_artifacts == {
        "deploy/k8s/": True,
        "deploy/docker/": True,
        "deploy/docker-compose.yml": True,
        "deploy/db/001_aetherstack_rls_schema.sql": True,
    }

    # Governance gates strictly False
    gates = data["governance_gates"]
    assert gates == {
        "production_authorized": False,
        "claims_allowed": False,
        "external_idp_verified": False,
        "external_worm_custody_verified": False,
        "held_out_workload_executed": False,
    }
    assert all(value is False for value in gates.values())


def test_platform_diagnostics_reflects_postgres_dsn_and_rate_limit(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setenv("AETHERSTACK_POSTGRES_DSN", "postgresql://aetherstack_app@127.0.0.1:5432/aetherstack")
    monkeypatch.setenv("AETHERSTACK_RATE_LIMIT_RPS", "25")

    response = client.get("/api/v1/platform/diagnostics")
    assert response.status_code == 200
    data = response.json()
    assert data["storage"]["active_backend"] == "postgres_rls"
    assert data["storage"]["postgres_dsn_configured"] is True
    assert data["middleware"]["rate_limit_rps"] == 25.0


def test_openapi_schema_emits_zero_duplicate_operation_id_warnings():
    app.openapi_schema = None
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        schema = app.openapi()

    duplicate_warnings = [
        str(w.message)
        for w in caught
        if "duplicate operation id" in str(w.message).lower()
    ]
    assert duplicate_warnings == [], f"Unexpected Duplicate Operation ID warnings: {duplicate_warnings}"
    assert "/api/v1/platform/diagnostics" in schema["paths"]
    assert "/api/v1/decision-records/{record_id}/review-packet" in schema["paths"]


def test_check_openapi_contracts_passes_with_zero_errors():
    app.openapi_schema = None
    report = validate_openapi_schema(app.openapi())
    assert report["status"] == "pass"
    assert report["errors"] == []
    assert report["duplicate_operation_ids"] == []
