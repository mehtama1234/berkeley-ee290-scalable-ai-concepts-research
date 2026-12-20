"""Modular FastAPI APIRouter for AetherStack Platform Diagnostics."""
from __future__ import annotations

import os
from pathlib import Path
import sys
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse

from ..middleware import get_middleware_metrics
from ..storage.postgres_rls import (
    DEFAULT_SCHEMA_PATH,
    load_rls_schema_sql,
    verify_rls_schema_invariants,
)

router = APIRouter(prefix="/api/v1", tags=["platform-diagnostics"])

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.preflight_production_cutover import run_preflight

RLS_DDL_REL_PATH = "deploy/db/001_aetherstack_rls_schema.sql"


def _resolve_tenant_id(request: Request) -> str:
    """Derive tenant_id strictly from authenticated principal (or 'local' in local mode)."""
    identity = getattr(request.state, "identity", None)
    if identity is not None and getattr(identity, "tenant_id", None):
        return str(identity.tenant_id)
    auth_config = getattr(request.app.state, "auth_config", None)
    if auth_config is not None and getattr(auth_config, "mode", "local") != "local":
        raise HTTPException(status_code=401, detail="Authentication required")
    return "local"


def _check_storage_diagnostics() -> dict[str, Any]:
    postgres_dsn_configured = bool(os.getenv("AETHERSTACK_POSTGRES_DSN", "").strip())
    active_backend = "postgres_rls" if postgres_dsn_configured else "sqlite_local"

    ddl_path = DEFAULT_SCHEMA_PATH
    ddl_exists = ddl_path.is_file()
    if ddl_exists:
        sql_text = load_rls_schema_sql(ddl_path)
        invariants = verify_rls_schema_invariants(sql_text)
        passed = bool(invariants["ok"])
        checked_tables = list(invariants["required_tables"])
        missing_invariants = list(invariants["missing"])
    else:
        passed = False
        checked_tables = []
        missing_invariants = ["schema_file_missing"]

    return {
        "active_backend": active_backend,
        "postgres_dsn_configured": postgres_dsn_configured,
        "rls_ddl_path": RLS_DDL_REL_PATH,
        "rls_ddl_exists": ddl_exists,
        "rls_ddl_valid": passed,
        "passed": passed,
        "checked_tables": checked_tables,
        "missing_invariants": missing_invariants,
    }


def _check_deploy_artifacts() -> dict[str, bool]:
    return {
        "deploy/k8s/": (REPO_ROOT / "deploy" / "k8s").is_dir(),
        "deploy/docker/": (REPO_ROOT / "deploy" / "docker").is_dir(),
        "deploy/docker-compose.yml": (REPO_ROOT / "deploy" / "docker-compose.yml").is_file(),
        "deploy/db/001_aetherstack_rls_schema.sql": (
            REPO_ROOT / "deploy" / "db" / "001_aetherstack_rls_schema.sql"
        ).is_file(),
    }


def _build_planes_summary(artifacts: dict[str, bool]) -> list[dict[str, Any]]:
    return [
        {
            "plane": 1,
            "id": "workbench_backend",
            "name": "Workbench & Control-Plane Backend",
            "local_port": 8000,
            "artifacts": {
                "deploy/docker/": artifacts["deploy/docker/"],
                "deploy/docker-compose.yml": artifacts["deploy/docker-compose.yml"],
            },
        },
        {
            "plane": 2,
            "id": "inference_router_gateway",
            "name": "Inference Router Gateway",
            "local_port": 8090,
            "artifacts": {
                "deploy/docker/": artifacts["deploy/docker/"],
                "deploy/docker-compose.yml": artifacts["deploy/docker-compose.yml"],
            },
        },
        {
            "plane": 3,
            "id": "guardrails_service",
            "name": "Guardrails & Safety Verifier",
            "local_port": 8091,
            "artifacts": {
                "deploy/docker/": artifacts["deploy/docker/"],
                "deploy/docker-compose.yml": artifacts["deploy/docker-compose.yml"],
            },
        },
        {
            "plane": 4,
            "id": "orchestrator_flywheel",
            "name": "Orchestrator & Flywheel Service",
            "local_port": 8092,
            "artifacts": {
                "deploy/docker/": artifacts["deploy/docker/"],
                "deploy/docker-compose.yml": artifacts["deploy/docker-compose.yml"],
            },
        },
        {
            "plane": 5,
            "id": "deployment_and_storage",
            "name": "Deployment, PostgreSQL 16 RLS & Kubernetes Manifests",
            "local_port": None,
            "artifacts": dict(artifacts),
        },
    ]


@router.get("/platform/diagnostics")
def platform_diagnostics(request: Request) -> JSONResponse:
    """Return read-only platform diagnostics across storage, middleware, planes, and governance gates."""
    _resolve_tenant_id(request)
    middleware_metrics = get_middleware_metrics()
    deploy_artifacts = _check_deploy_artifacts()

    payload: dict[str, Any] = {
        "status": "ok",
        "storage": _check_storage_diagnostics(),
        "middleware": {
            "w3c_traceparent_enabled": True,
            "rate_limit_rps": middleware_metrics["rate_limit_rps"],
            "counters": middleware_metrics,
        },
        "planes": _build_planes_summary(deploy_artifacts),
        "deploy_artifacts": deploy_artifacts,
        "governance_gates": {
            "production_authorized": False,
            "claims_allowed": False,
            "external_idp_verified": False,
            "external_worm_custody_verified": False,
            "held_out_workload_executed": False,
        },
    }
    return JSONResponse(
        status_code=200,
        content=payload,
        headers={"Cache-Control": "no-store"},
    )


@router.get("/platform/cutover-readiness")
def platform_cutover_readiness(request: Request) -> JSONResponse:
    """Return read-only production cutover preflight report with fail-closed governance gates."""
    _resolve_tenant_id(request)
    payload = run_preflight(REPO_ROOT, include_openapi=False)
    return JSONResponse(
        status_code=200,
        content=payload,
        headers={"Cache-Control": "no-store"},
    )
