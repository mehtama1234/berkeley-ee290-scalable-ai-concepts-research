"""Deterministic offline tests for AetherStack deployment artifacts and validator."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import validate_deploy_artifacts as vda  # noqa: E402


# ---------------------------------------------------------------------------
# Positive tests against the real repository deployment artifacts
# ---------------------------------------------------------------------------


def test_real_repo_validate_all_passes() -> None:
    report = vda.validate_all(REPO_ROOT)
    assert report["ok"] is True, f"Unexpected validation errors: {report['errors']}"
    assert report["error_count"] == 0
    assert len(report["checked_dockerfiles"]) == 3


def test_real_repo_cli_exits_zero_with_json_summary() -> None:
    proc = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts/validate_deploy_artifacts.py")],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr={proc.stderr}\nstdout={proc.stdout}"
    payload = json.loads(proc.stdout)
    assert payload["ok"] is True
    assert payload["error_count"] == 0


def test_k8s_reference_ports_and_health_extracted() -> None:
    specs = vda.extract_k8s_service_specs(REPO_ROOT / "deploy/k8s/services.yaml")
    assert specs["workbench-api"] == {"port": 8000, "health_path": "/api/v1/health"}
    assert specs["router-go"] == {"port": 8090, "health_path": "/healthz"}
    assert specs["guardrails"] == {"port": 8091, "health_path": "/healthz"}
    assert specs["orchestrator"] == {"port": 8092, "health_path": "/healthz"}


# ---------------------------------------------------------------------------
# Negative synthetic tests: Dockerfiles
# ---------------------------------------------------------------------------


def test_dockerfile_missing_user_fails(tmp_path: Path) -> None:
    df = tmp_path / "Dockerfile.missing_user"
    df.write_text(
        "FROM python:3.12-slim AS builder\n"
        "RUN echo build\n"
        "FROM python:3.12-slim AS runtime\n"
        "HEALTHCHECK CMD [\"python3\", \"-c\", \"'http://127.0.0.1:8000/api/v1/health'\"]\n"
        "CMD [\"python3\", \"-m\", \"http.server\"]\n",
        encoding="utf-8",
    )
    errors = vda.validate_dockerfile(df, expected_health_path="/api/v1/health")
    assert any("missing non-root USER 65532" in err for err in errors)


def test_dockerfile_root_user_zero_fails(tmp_path: Path) -> None:
    df = tmp_path / "Dockerfile.root_user"
    df.write_text(
        "FROM python:3.12-slim AS builder\n"
        "RUN echo build\n"
        "FROM python:3.12-slim AS runtime\n"
        "USER 0:0\n"
        "HEALTHCHECK CMD [\"python3\", \"-c\", \"'http://127.0.0.1:8090/healthz'\"]\n"
        "CMD [\"/usr/local/bin/app\"]\n",
        encoding="utf-8",
    )
    errors = vda.validate_dockerfile(df, expected_health_path="/healthz")
    assert any("runs as root" in err for err in errors)


def test_dockerfile_leaked_secret_pattern_fails(tmp_path: Path) -> None:
    df = tmp_path / "Dockerfile.leaked_secret"
    df.write_text(
        "FROM python:3.12-slim AS builder\n"
        "RUN echo build\n"
        "FROM python:3.12-slim AS runtime\n"
        "ENV AETHERSTACK_API_KEY=sk-1234567890abcdefghijklmnop\n"
        "USER 65532:65532\n"
        "HEALTHCHECK CMD [\"python3\", \"-c\", \"'http://127.0.0.1:8091/healthz'\"]\n",
        encoding="utf-8",
    )
    errors = vda.validate_dockerfile(df, expected_health_path="/healthz")
    assert any("secret" in err.lower() for err in errors)


def test_dockerfile_single_stage_and_missing_healthcheck_fails(tmp_path: Path) -> None:
    df = tmp_path / "Dockerfile.single_stage"
    df.write_text(
        "FROM python:3.12-slim\n"
        "USER 65532:65532\n"
        "CMD [\"python3\"]\n",
        encoding="utf-8",
    )
    errors = vda.validate_dockerfile(df, expected_health_path="/healthz")
    assert any("multi-stage" in err for err in errors)
    assert any("HEALTHCHECK" in err for err in errors)


# ---------------------------------------------------------------------------
# Negative synthetic tests: docker-compose.yml
# ---------------------------------------------------------------------------


def test_compose_missing_no_new_privileges_fails(tmp_path: Path) -> None:
    original = (REPO_ROOT / "deploy/docker-compose.yml").read_text(encoding="utf-8")
    mutated = original.replace('      - "no-new-privileges:true"\n', "", 1)
    bad_compose = tmp_path / "docker-compose.yml"
    bad_compose.write_text(mutated, encoding="utf-8")

    errors = vda.validate_compose(
        bad_compose, k8s_services_path=REPO_ROOT / "deploy/k8s/services.yaml"
    )
    assert any("no-new-privileges:true" in err for err in errors)


def test_compose_missing_rls_sql_mount_fails(tmp_path: Path) -> None:
    original = (REPO_ROOT / "deploy/docker-compose.yml").read_text(encoding="utf-8")
    mutated = original.replace(
        "      - ./db/001_aetherstack_rls_schema.sql:/docker-entrypoint-initdb.d/001_aetherstack_rls_schema.sql:ro\n",
        "",
    )
    bad_compose = tmp_path / "docker-compose.yml"
    bad_compose.write_text(mutated, encoding="utf-8")

    errors = vda.validate_compose(
        bad_compose, k8s_services_path=REPO_ROOT / "deploy/k8s/services.yaml"
    )
    assert any("001_aetherstack_rls_schema.sql" in err for err in errors)


def test_compose_port_mismatch_with_k8s_fails(tmp_path: Path) -> None:
    original = (REPO_ROOT / "deploy/docker-compose.yml").read_text(encoding="utf-8")
    mutated = original.replace('"8090:8090"', '"8090:9999"', 1)
    bad_compose = tmp_path / "docker-compose.yml"
    bad_compose.write_text(mutated, encoding="utf-8")

    errors = vda.validate_compose(
        bad_compose, k8s_services_path=REPO_ROOT / "deploy/k8s/services.yaml"
    )
    assert any("does not match k8s" in err for err in errors)
