#!/usr/bin/env python3
"""Deterministic FastAPI OpenAPI contract verification for AetherStack Workbench.

Validates that the live FastAPI OpenAPI 3.x schema:
1. Has valid OpenAPI 3.x top-level structure (`openapi`, `info`, `paths`).
2. Contains zero duplicate `operationId` values across all paths and HTTP methods.
3. Exposes all required core platform paths (health, shadow, telemetry,
   observability, decisions, evidence, labs, papers, MML, control-plane,
   guardrails, chat).
4. Defines a non-empty JSON schema on every POST endpoint that declares a
   `requestBody`.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

HTTP_METHODS = frozenset({"get", "post", "put", "patch", "delete", "options", "head", "trace"})
OPENAPI_3X_RE = re.compile(r"^3\.\d+(\.\d+)?$")

REQUIRED_PATHS: tuple[str, ...] = (
    "/api/v1/health",
    "/api/v1/shadow/evaluate",
    "/api/v1/telemetry/engine-snapshot",
    "/api/v1/observability/middleware",
    "/api/v1/decision-records",
    "/api/v1/decision-records/{record_id}",
    "/api/v1/evidence/federated-report",
    "/api/v1/evidence/federated-export-status",
    "/api/v1/labs",
    "/api/v1/labs/{lab_id}/simulate",
    "/api/v1/papers",
    "/api/v1/mml",
    "/api/v1/control-plane/state",
    "/api/v1/control-plane/evaluate",
    "/api/v1/guardrails/check",
    "/api/v1/chat/completions",
)


def _has_valid_json_schema(request_body: Any) -> bool:
    if not isinstance(request_body, dict):
        return False
    content = request_body.get("content")
    if not isinstance(content, dict) or not content:
        return False
    for media_type, media_spec in content.items():
        if not isinstance(media_type, str):
            continue
        base_type = media_type.split(";", 1)[0].strip().lower()
        if base_type == "application/json" or base_type.endswith("+json"):
            if isinstance(media_spec, dict):
                schema_obj = media_spec.get("schema")
                if isinstance(schema_obj, dict) and len(schema_obj) > 0:
                    return True
    return False


def validate_openapi_schema(
    schema: Any,
    required_paths: Iterable[str] = REQUIRED_PATHS,
) -> dict[str, Any]:
    """Validate an OpenAPI 3.x schema dict and return a structured report."""
    errors: list[str] = []
    req_paths = list(required_paths)

    if not isinstance(schema, dict):
        return {
            "status": "fail",
            "openapi_version": None,
            "title": None,
            "path_count": 0,
            "operation_count": 0,
            "verified_required_paths": [],
            "missing_required_paths": sorted(req_paths),
            "duplicate_operation_ids": [],
            "post_request_bodies_checked": 0,
            "invalid_post_request_bodies": [],
            "errors": ["OpenAPI schema must be a JSON object"],
        }

    # 1. Valid OpenAPI 3.x structure (openapi, info, paths)
    openapi_version = schema.get("openapi")
    if not isinstance(openapi_version, str) or not OPENAPI_3X_RE.match(openapi_version.strip()):
        errors.append(f"Invalid or missing OpenAPI 3.x version: {openapi_version!r}")

    info = schema.get("info")
    title = info.get("title") if isinstance(info, dict) else None
    if not isinstance(info, dict):
        errors.append("Missing or invalid top-level 'info' object")
    else:
        if not isinstance(info.get("title"), str) or not info["title"].strip():
            errors.append("Missing or empty 'info.title'")
        if not isinstance(info.get("version"), str) or not info["version"].strip():
            errors.append("Missing or empty 'info.version'")

    paths = schema.get("paths")
    if not isinstance(paths, dict) or not paths:
        errors.append("Missing or empty top-level 'paths' object")
        paths = {}

    # 2. Zero duplicate operationId values across all paths/methods
    # 4. Every POST endpoint with a requestBody defines a JSON schema
    operation_ids: list[str] = []
    operation_count = 0
    post_request_bodies_checked = 0
    invalid_post_request_bodies: list[str] = []

    for path, path_item in sorted(paths.items()):
        if not isinstance(path_item, dict):
            errors.append(f"Path item for {path!r} is not an object")
            continue
        for method, operation in path_item.items():
            method_lower = str(method).lower()
            if method_lower not in HTTP_METHODS:
                continue
            if not isinstance(operation, dict):
                errors.append(f"Operation {method_lower.upper()} {path} is not an object")
                continue
            operation_count += 1
            op_id = operation.get("operationId")
            if isinstance(op_id, str) and op_id.strip():
                operation_ids.append(op_id)
            else:
                errors.append(f"Missing operationId on {method_lower.upper()} {path}")

            if method_lower == "post" and "requestBody" in operation and operation["requestBody"] is not None:
                post_request_bodies_checked += 1
                if not _has_valid_json_schema(operation["requestBody"]):
                    invalid_post_request_bodies.append(path)
                    errors.append(
                        f"POST {path} declares requestBody without a valid JSON schema"
                    )

    op_counts = Counter(operation_ids)
    duplicate_operation_ids = sorted(op_id for op_id, count in op_counts.items() if count > 1)
    if duplicate_operation_ids:
        errors.append(
            f"Duplicate operationId values detected: {', '.join(duplicate_operation_ids)}"
        )

    # 3. Core platform paths presence
    verified_required_paths = [p for p in req_paths if p in paths]
    missing_required_paths = sorted(p for p in req_paths if p not in paths)
    if missing_required_paths:
        errors.append(
            f"Missing required platform paths: {', '.join(missing_required_paths)}"
        )

    return {
        "status": "pass" if not errors else "fail",
        "openapi_version": openapi_version,
        "title": title,
        "path_count": len(paths),
        "operation_count": operation_count,
        "verified_required_paths": verified_required_paths,
        "missing_required_paths": missing_required_paths,
        "duplicate_operation_ids": duplicate_operation_ids,
        "post_request_bodies_checked": post_request_bodies_checked,
        "invalid_post_request_bodies": sorted(invalid_post_request_bodies),
        "errors": errors,
    }


def main() -> int:
    from app.backend.main import app

    schema = app.openapi()
    report = validate_openapi_schema(schema)
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "pass" else 1


if __name__ == "__main__":
    sys.exit(main())
