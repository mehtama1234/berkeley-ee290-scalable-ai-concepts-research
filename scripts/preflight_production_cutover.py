#!/usr/bin/env python3
"""Unified Production Cutover Preflight Engine for AetherStack.

Runs deterministic offline repo-side readiness checks and inspects non-secret
environment presence flags for external owner prerequisites.

Governance invariant:
  Repo-side checks passing NEVER authorizes production cutover. All five
  governance gates remain strictly ``False`` and ``held_out_workload_authorized``
  remains strictly ``False`` regardless of environment variables.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app.backend.storage.postgres_rls import (
    load_rls_schema_sql,
    verify_rls_schema_invariants,
)
from scripts import (
    validate_course_publishing,
    validate_deploy_artifacts,
    validate_observability_pack,
)

RLS_DDL_REL_PATH = "deploy/db/001_aetherstack_rls_schema.sql"
K8S_DIR_REL_PATH = "deploy/k8s"
MIN_K8S_MANIFEST_FILES = 5

EXTERNAL_PREREQ_ENV_VARS: dict[str, str] = {
    "oidc_idp_configured": "AETHERSTACK_OIDC_ISSUER",
    "postgres_dsn_configured": "AETHERSTACK_POSTGRES_DSN",
    "worm_bucket_configured": "AETHERSTACK_WORM_BUCKET",
    "kms_key_configured": "AETHERSTACK_KMS_KEY_ID",
}


def _check_postgres_rls_ddl(repo_root: Path) -> dict[str, Any]:
    ddl_path = repo_root / RLS_DDL_REL_PATH
    if not ddl_path.is_file():
        return {
            "ok": False,
            "error_count": 1,
            "summary": f"Missing PostgreSQL 16 RLS schema DDL at {RLS_DDL_REL_PATH}",
            "path": RLS_DDL_REL_PATH,
            "missing_invariants": ["schema_file_missing"],
        }

    try:
        sql_text = load_rls_schema_sql(ddl_path)
        invariants = verify_rls_schema_invariants(sql_text)
    except Exception as exc:
        return {
            "ok": False,
            "error_count": 1,
            "summary": f"Failed to verify PostgreSQL 16 RLS schema DDL: {exc}",
            "path": RLS_DDL_REL_PATH,
            "missing_invariants": [str(exc)],
        }

    ok = bool(invariants["ok"])
    missing = list(invariants["missing"])
    tables = list(invariants["required_tables"])
    return {
        "ok": ok,
        "error_count": len(missing),
        "summary": (
            f"Verified PostgreSQL 16 RLS invariants across {len(tables)} tables"
            if ok
            else f"PostgreSQL 16 RLS DDL failed {len(missing)} invariant(s)"
        ),
        "path": RLS_DDL_REL_PATH,
        "checked_tables": tables,
        "missing_invariants": missing,
    }


def _check_deploy_artifacts(repo_root: Path) -> dict[str, Any]:
    report = validate_deploy_artifacts.validate_all(repo_root)
    ok = bool(report["ok"])
    error_count = int(report["error_count"])
    dockerfiles = list(report.get("checked_dockerfiles", []))
    return {
        "ok": ok,
        "error_count": error_count,
        "summary": (
            f"Validated {len(dockerfiles)} Dockerfiles and {report.get('checked_compose', 'deploy/docker-compose.yml')}"
            if ok
            else f"Deploy artifact validation failed with {error_count} error(s)"
        ),
        "checked_dockerfiles": dockerfiles,
        "checked_compose": report.get("checked_compose"),
    }


def _check_observability_pack(repo_root: Path) -> dict[str, Any]:
    report = validate_observability_pack.validate_all(repo_root)
    ok = bool(report["ok"])
    error_count = int(report["error_count"])
    panel_count = int(report.get("panel_count", 0))
    alert_count = int(report.get("alert_count", 0))
    return {
        "ok": ok,
        "error_count": error_count,
        "summary": (
            f"Validated Grafana dashboard ({panel_count} panels) and PrometheusRule ({alert_count} alerts)"
            if ok
            else f"Observability pack validation failed with {error_count} error(s)"
        ),
        "panel_count": panel_count,
        "alert_count": alert_count,
    }


def _check_course_publishing(repo_root: Path) -> dict[str, Any]:
    report = validate_course_publishing.validate_all(repo_root)
    ok = bool(report["ok"])
    error_count = int(report["error_count"])
    whitepaper = report.get("whitepaper") or {}
    slides = report.get("slides") or {}
    return {
        "ok": ok,
        "error_count": error_count,
        "summary": (
            f"Validated illustrations, whitepaper ({whitepaper.get('svg_count', 0)} SVGs), "
            f"and deck ({slides.get('slide_count', 0)} slides)"
            if ok
            else f"Course publishing validation failed with {error_count} error(s)"
        ),
        "whitepaper_svg_count": int(whitepaper.get("svg_count", 0)),
        "slide_count": int(slides.get("slide_count", 0)),
    }


def _check_k8s_manifests(repo_root: Path) -> dict[str, Any]:
    k8s_dir = repo_root / K8S_DIR_REL_PATH
    errors: list[str] = []
    if not k8s_dir.is_dir():
        return {
            "ok": False,
            "error_count": 1,
            "summary": f"Missing Kubernetes manifests directory {K8S_DIR_REL_PATH}",
            "file_count": 0,
            "document_count": 0,
            "files": [],
            "errors": [f"{K8S_DIR_REL_PATH}: directory does not exist"],
        }

    yaml_files = sorted(k8s_dir.glob("*.yaml"))
    if len(yaml_files) < MIN_K8S_MANIFEST_FILES:
        errors.append(
            f"{K8S_DIR_REL_PATH}: expected at least {MIN_K8S_MANIFEST_FILES} *.yaml files (found {len(yaml_files)})"
        )

    total_docs = 0
    for yaml_path in yaml_files:
        try:
            text = yaml_path.read_text(encoding="utf-8")
            docs = validate_deploy_artifacts.load_yaml_documents(text)
        except Exception as exc:
            errors.append(f"{yaml_path.name}: failed to parse YAML ({exc})")
            continue
        non_empty_docs = [doc for doc in docs if isinstance(doc, dict) and len(doc) > 0]
        if not non_empty_docs:
            errors.append(f"{yaml_path.name}: contains no non-empty YAML documents")
        total_docs += len(non_empty_docs)

    ok = len(errors) == 0
    return {
        "ok": ok,
        "error_count": len(errors),
        "summary": (
            f"Validated {len(yaml_files)} Kubernetes manifest files ({total_docs} YAML documents)"
            if ok
            else f"Kubernetes manifests check failed with {len(errors)} error(s)"
        ),
        "file_count": len(yaml_files),
        "document_count": total_docs,
        "files": [p.name for p in yaml_files],
        "errors": errors,
    }


def _check_openapi_contracts() -> dict[str, Any]:
    from app.backend.main import app
    from scripts.check_openapi_contracts import validate_openapi_schema

    schema = app.openapi()
    report = validate_openapi_schema(schema)
    ok = report.get("status") == "pass"
    errors = list(report.get("errors", []))
    path_count = int(report.get("path_count", 0))
    operation_count = int(report.get("operation_count", 0))
    return {
        "ok": ok,
        "error_count": len(errors),
        "summary": (
            f"Validated OpenAPI {report.get('openapi_version')} schema "
            f"({path_count} paths, {operation_count} operations)"
            if ok
            else f"OpenAPI contract verification failed with {len(errors)} error(s)"
        ),
        "openapi_version": report.get("openapi_version"),
        "path_count": path_count,
        "operation_count": operation_count,
    }


def _inspect_external_owner_prerequisites() -> dict[str, bool]:
    """Check presence of non-secret env var names; never read or return secret values."""
    return {
        "oidc_idp_configured": bool(os.environ.get("AETHERSTACK_OIDC_ISSUER", "").strip()),
        "postgres_dsn_configured": bool(os.environ.get("AETHERSTACK_POSTGRES_DSN", "").strip()),
        "worm_bucket_configured": bool(os.environ.get("AETHERSTACK_WORM_BUCKET", "").strip()),
        "kms_key_configured": bool(os.environ.get("AETHERSTACK_KMS_KEY_ID", "").strip()),
        # Always False: requires signed external owner review outside env vars.
        "held_out_workload_authorized": False,
    }


def run_preflight(
    repo_root: Path | None = None,
    include_openapi: bool = False,
) -> dict[str, Any]:
    """Run deterministic repo-side cutover preflight checks and report governance gates."""
    root = REPO_ROOT if repo_root is None else Path(repo_root).resolve()

    repo_checks: dict[str, dict[str, Any]] = {
        "postgres_rls_ddl": _check_postgres_rls_ddl(root),
        "deploy_artifacts": _check_deploy_artifacts(root),
        "observability_pack": _check_observability_pack(root),
        "course_publishing": _check_course_publishing(root),
        "k8s_manifests": _check_k8s_manifests(root),
    }
    if include_openapi:
        repo_checks["openapi_contracts"] = _check_openapi_contracts()

    repo_checks_all_passed = all(bool(check["ok"]) for check in repo_checks.values())
    external_prereqs = _inspect_external_owner_prerequisites()
    external_prerequisites_satisfied = bool(
        all(external_prereqs.values()) and external_prereqs["held_out_workload_authorized"]
    )

    return {
        "repo_checks_all_passed": repo_checks_all_passed,
        "repo_checks": repo_checks,
        "external_owner_prerequisites": external_prereqs,
        "external_prerequisites_satisfied": external_prerequisites_satisfied,
        "governance_gates": {
            "production_authorized": False,
            "claims_allowed": False,
            "external_idp_verified": False,
            "external_worm_custody_verified": False,
            "held_out_workload_executed": False,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run the AetherStack Production Cutover Preflight Engine."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=REPO_ROOT,
        help="Repository root path (defaults to parent of scripts/).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=True,
        help="Emit JSON report to stdout (enabled by default).",
    )
    parser.add_argument(
        "--include-openapi",
        action="store_true",
        default=False,
        help="Include live FastAPI OpenAPI 3.x contract verification as the 6th check.",
    )
    args = parser.parse_args(argv)
    report = run_preflight(
        repo_root=args.repo_root.resolve(),
        include_openapi=args.include_openapi,
    )
    print(json.dumps(report, indent=2))
    return 0 if report["repo_checks_all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
