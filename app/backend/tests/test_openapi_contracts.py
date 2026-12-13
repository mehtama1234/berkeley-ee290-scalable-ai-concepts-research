"""Tests for deterministic FastAPI OpenAPI contract verification."""
from __future__ import annotations

import copy

import pytest

from app.backend.main import app
from scripts.check_openapi_contracts import REQUIRED_PATHS, validate_openapi_schema


def _live_schema_copy() -> dict:
    return copy.deepcopy(app.openapi())


def test_live_aetherstack_openapi_schema_passes_all_contracts() -> None:
    report = validate_openapi_schema(app.openapi())
    assert report["status"] == "pass", report["errors"]
    assert report["errors"] == []
    assert report["openapi_version"].startswith("3.")
    assert report["path_count"] >= len(REQUIRED_PATHS)
    assert report["operation_count"] >= report["path_count"]
    assert report["duplicate_operation_ids"] == []
    assert report["missing_required_paths"] == []
    assert report["invalid_post_request_bodies"] == []
    assert report["post_request_bodies_checked"] > 0
    assert set(report["verified_required_paths"]) == set(REQUIRED_PATHS)


def test_missing_required_path_fails_contract() -> None:
    schema = _live_schema_copy()
    removed = "/api/v1/shadow/evaluate"
    assert removed in schema["paths"]
    del schema["paths"][removed]

    report = validate_openapi_schema(schema)
    assert report["status"] == "fail"
    assert removed in report["missing_required_paths"]
    assert removed not in report["verified_required_paths"]
    assert any("Missing required platform paths" in err for err in report["errors"])


def test_duplicate_operation_id_fails_contract() -> None:
    schema = _live_schema_copy()
    dup_id = "duplicate_contract_op_id"
    schema["paths"]["/api/v1/health"]["get"]["operationId"] = dup_id
    schema["paths"]["/api/v1/observability/middleware"]["get"]["operationId"] = dup_id

    report = validate_openapi_schema(schema)
    assert report["status"] == "fail"
    assert report["duplicate_operation_ids"] == [dup_id]
    assert any("Duplicate operationId" in err for err in report["errors"])


@pytest.mark.parametrize("bad_version", ["2.0", "4.0.0", "", None, 3.1])
def test_invalid_openapi_version_fails_contract(bad_version) -> None:
    schema = _live_schema_copy()
    schema["openapi"] = bad_version

    report = validate_openapi_schema(schema)
    assert report["status"] == "fail"
    assert any("OpenAPI 3.x" in err for err in report["errors"])


@pytest.mark.parametrize(
    "bad_request_body",
    [
        {"content": {}},
        {"content": {"text/plain": {"schema": {"type": "string"}}}},
        {"content": {"application/json": {}}},
        {"content": {"application/json": {"schema": {}}}},
    ],
)
def test_missing_post_request_body_json_schema_fails_contract(bad_request_body: dict) -> None:
    schema = _live_schema_copy()
    target_path = "/api/v1/shadow/evaluate"
    schema["paths"][target_path]["post"]["requestBody"] = bad_request_body

    report = validate_openapi_schema(schema)
    assert report["status"] == "fail"
    assert target_path in report["invalid_post_request_bodies"]
    assert any("requestBody without a valid JSON schema" in err for err in report["errors"])
