"""Tests for Wave 10 Slice 2: Production Cutover Preflight Engine & API endpoint."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from app.backend.main import app
from app.backend.middleware import reset_middleware_metrics, reset_rate_limiter
from scripts.preflight_production_cutover import REPO_ROOT, run_preflight

ENV_PREREQ_VARS = (
    "AETHERSTACK_OIDC_ISSUER",
    "AETHERSTACK_POSTGRES_DSN",
    "AETHERSTACK_WORM_BUCKET",
    "AETHERSTACK_KMS_KEY_ID",
)

EXPECTED_GOVERNANCE_GATES = {
    "production_authorized": False,
    "claims_allowed": False,
    "external_idp_verified": False,
    "external_worm_custody_verified": False,
    "held_out_workload_executed": False,
}

EXPECTED_FIVE_REPO_CHECKS = {
    "postgres_rls_ddl",
    "deploy_artifacts",
    "observability_pack",
    "course_publishing",
    "k8s_manifests",
}


@pytest.fixture(autouse=True)
def _clean_env_and_middleware(monkeypatch: pytest.MonkeyPatch):
    for var in ENV_PREREQ_VARS:
        monkeypatch.delenv(var, raising=False)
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


def test_run_preflight_with_openapi_passes_all_six_checks_and_keeps_gates_false():
    report = run_preflight(include_openapi=True)

    assert report["repo_checks_all_passed"] is True
    repo_checks = report["repo_checks"]
    assert set(repo_checks.keys()) == EXPECTED_FIVE_REPO_CHECKS | {"openapi_contracts"}
    for name, check in repo_checks.items():
        assert check["ok"] is True, f"Check {name} failed: {check}"
        assert check["error_count"] == 0
        assert isinstance(check["summary"], str) and check["summary"]

    assert repo_checks["k8s_manifests"]["file_count"] >= 5
    assert repo_checks["k8s_manifests"]["document_count"] >= 5
    assert repo_checks["openapi_contracts"]["path_count"] >= 16

    assert report["external_owner_prerequisites"] == {
        "oidc_idp_configured": False,
        "postgres_dsn_configured": False,
        "worm_bucket_configured": False,
        "kms_key_configured": False,
        "held_out_workload_authorized": False,
    }
    assert report["external_prerequisites_satisfied"] is False
    assert report["governance_gates"] == EXPECTED_GOVERNANCE_GATES
    assert report["governance_gates"]["production_authorized"] is False


def test_cutover_readiness_endpoint_returns_200_no_store_and_all_gates_false(
    client: TestClient,
):
    response = client.get("/api/v1/platform/cutover-readiness")
    assert response.status_code == 200
    assert "no-store" in response.headers["cache-control"].lower()

    data = response.json()
    assert data["repo_checks_all_passed"] is True
    assert set(data["repo_checks"].keys()) == EXPECTED_FIVE_REPO_CHECKS
    assert "openapi_contracts" not in data["repo_checks"]
    for name, check in data["repo_checks"].items():
        assert check["ok"] is True, f"Endpoint check {name} failed: {check}"

    assert data["external_prerequisites_satisfied"] is False
    assert data["governance_gates"] == EXPECTED_GOVERNANCE_GATES
    assert all(v is False for v in data["governance_gates"].values())


def test_all_four_env_vars_set_still_keeps_held_out_and_production_authorized_false(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
):
    sentinel_secret = "postgresql://user:super_secret_sentinel_value@db.example.internal:5432/aether"
    monkeypatch.setenv("AETHERSTACK_OIDC_ISSUER", "https://idp.example.internal/oauth2/default")
    monkeypatch.setenv("AETHERSTACK_POSTGRES_DSN", sentinel_secret)
    monkeypatch.setenv("AETHERSTACK_WORM_BUCKET", "s3://aetherstack-worm-custody-bucket")
    monkeypatch.setenv("AETHERSTACK_KMS_KEY_ID", "arn:aws:kms:us-west-2:123456789012:key/test-key")

    report = run_preflight(include_openapi=False)
    assert report["external_owner_prerequisites"] == {
        "oidc_idp_configured": True,
        "postgres_dsn_configured": True,
        "worm_bucket_configured": True,
        "kms_key_configured": True,
        "held_out_workload_authorized": False,
    }
    assert report["external_prerequisites_satisfied"] is False
    assert report["governance_gates"]["production_authorized"] is False
    assert report["governance_gates"] == EXPECTED_GOVERNANCE_GATES
    assert sentinel_secret not in json.dumps(report)

    response = client.get("/api/v1/platform/cutover-readiness")
    assert response.status_code == 200
    assert "no-store" in response.headers["cache-control"].lower()
    api_data = response.json()
    assert api_data["external_owner_prerequisites"]["oidc_idp_configured"] is True
    assert api_data["external_owner_prerequisites"]["postgres_dsn_configured"] is True
    assert api_data["external_owner_prerequisites"]["worm_bucket_configured"] is True
    assert api_data["external_owner_prerequisites"]["kms_key_configured"] is True
    assert api_data["external_owner_prerequisites"]["held_out_workload_authorized"] is False
    assert api_data["external_prerequisites_satisfied"] is False
    assert api_data["governance_gates"]["production_authorized"] is False
    assert sentinel_secret not in response.text


def test_cli_include_openapi_exits_zero_with_valid_json():
    script_path = REPO_ROOT / "scripts" / "preflight_production_cutover.py"
    proc = subprocess.run(
        [sys.executable, str(script_path), "--include-openapi", "--json"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"CLI failed: stdout={proc.stdout}\nstderr={proc.stderr}"
    payload = json.loads(proc.stdout)
    assert payload["repo_checks_all_passed"] is True
    assert set(payload["repo_checks"].keys()) == EXPECTED_FIVE_REPO_CHECKS | {"openapi_contracts"}
    assert payload["external_prerequisites_satisfied"] is False
    assert payload["governance_gates"] == EXPECTED_GOVERNANCE_GATES


def test_cli_exits_one_when_repo_checks_fail(tmp_path: Path):
    script_path = REPO_ROOT / "scripts" / "preflight_production_cutover.py"
    proc = subprocess.run(
        [sys.executable, str(script_path), "--repo-root", str(tmp_path)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 1
    payload = json.loads(proc.stdout)
    assert payload["repo_checks_all_passed"] is False
    assert payload["governance_gates"] == EXPECTED_GOVERNANCE_GATES
