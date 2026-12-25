"""Tests for Wave 9 Slice 1: Course Publishing APIRouter & static serving."""
from __future__ import annotations

from pathlib import Path
import re
import warnings

import pytest
from fastapi.testclient import TestClient

from app.backend.main import app
from app.backend.middleware import reset_middleware_metrics, reset_rate_limiter
from app.backend.routers import publishing as publishing_router
from app.backend.routers.publishing import EXPECTED_FONTS, _render_publishing_html
from scripts.check_openapi_contracts import validate_openapi_schema
from scripts.validate_course_publishing import EXPECTED_ILLUSTRATIONS

SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


@pytest.fixture(autouse=True)
def _clean_middleware(monkeypatch: pytest.MonkeyPatch):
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


def test_publishing_manifest_endpoint_contract(client: TestClient):
    response = client.get("/api/v1/publishing/manifest")
    assert response.status_code == 200
    assert "no-store" in response.headers["cache-control"].lower()

    data = response.json()
    assert data["status"] == "ok"

    # Whitepaper metadata
    wp = data["whitepaper"]
    assert wp["md_path"] == "whitepaper/SCALABLE-AI-FIRST-PRINCIPLES-WHITEPAPER.md"
    assert wp["html_path"] == "whitepaper/index.html"
    assert wp["launch_url"] == "/publishing/whitepaper"
    assert SHA256_RE.match(wp["md_sha256"])
    assert SHA256_RE.match(wp["html_sha256"])
    assert wp["md_bytes"] > 4_000
    assert wp["html_bytes"] > 1_000

    # Slides metadata
    slides = data["slides"]
    assert slides["md_path"] == "slides/SCALABLE-AI-CONFERENCE-DECK.md"
    assert slides["html_path"] == "slides/index.html"
    assert slides["launch_url"] == "/publishing/slides"
    assert SHA256_RE.match(slides["md_sha256"])
    assert SHA256_RE.match(slides["html_sha256"])
    assert slides["md_bytes"] > 3_000
    assert slides["html_bytes"] > 1_000
    assert slides["slide_count"] == 16

    # SOTA Atlas metadata
    atlas = data["sota_atlas"]
    assert atlas["path"] == "research/SOTA-LANDSCAPE-AND-PROBLEM-SOLUTION-ATLAS.md"
    assert SHA256_RE.match(atlas["sha256"])
    assert atlas["bytes"] > 1_000

    # 6 custom 2.5D illustrations
    illustrations = data["illustrations"]
    assert len(illustrations) == 6
    assert [item["filename"] for item in illustrations] == list(EXPECTED_ILLUSTRATIONS)
    for item in illustrations:
        assert item["path"] == f"research/assets/illustrations/{item['filename']}"
        assert item["url"] == f"/publishing/assets/illustrations/{item['filename']}"
        assert SHA256_RE.match(item["sha256"])
        assert item["bytes"] > 50_000

    # Live validator summary
    validation = data["validation"]
    assert validation["ok"] is True
    assert validation["error_count"] == 0

    # Governance gates strictly False
    gates = data["governance_gates"]
    assert gates == {
        "claims_allowed": False,
        "production_authorized": False,
        "external_idp_verified": False,
        "external_worm_custody_verified": False,
        "held_out_workload_executed": False,
    }
    assert all(value is False for value in gates.values())


def test_publishing_whitepaper_and_slides_html_rewrite_illustration_paths(client: TestClient):
    for route in ("/publishing/whitepaper", "/publishing/slides"):
        response = client.get(route)
        assert response.status_code == 200
        content_type = response.headers["content-type"].lower()
        assert "text/html" in content_type
        assert "utf-8" in content_type

        body = response.text
        assert "../research/assets/illustrations/" not in body
        assert "../site/guide/fonts/" not in body
        for filename in EXPECTED_ILLUSTRATIONS:
            assert f"/publishing/assets/illustrations/{filename}" in body


def test_render_publishing_html_rewrites_font_paths(tmp_path: Path):
    sample_html = tmp_path / "sample.html"
    sample_html.write_text(
        "<style>@font-face{src:url('../site/guide/fonts/fraunces-latin-400-normal.woff2') format('woff2');}</style>",
        encoding="utf-8",
    )
    rendered = _render_publishing_html(sample_html)
    body = rendered.body.decode("utf-8")
    assert "../site/guide/fonts/" not in body
    assert "/publishing/assets/fonts/fraunces-latin-400-normal.woff2" in body


def test_publishing_illustration_serves_valid_jpeg(client: TestClient):
    response = client.get("/publishing/assets/illustrations/hero_five_plane_flywheel_25d.jpg")
    assert response.status_code == 200
    assert response.headers["content-type"].lower() == "image/jpeg"
    assert "public" in response.headers["cache-control"].lower()
    assert "max-age=3600" in response.headers["cache-control"].lower()
    assert response.content.startswith(b"\xff\xd8\xff")
    assert len(response.content) > 50_000


@pytest.mark.parametrize(
    "bad_filename",
    [
        "nonexistent.jpg",
        "..%2Fmain.py",
        "..%2F..%2Fmain.py",
        "../main.py",
        "hero_five_plane_flywheel_25d.png",
    ],
)
def test_publishing_illustration_rejects_traversal_and_unknown_files(
    client: TestClient, bad_filename: str
):
    response = client.get(f"/publishing/assets/illustrations/{bad_filename}")
    assert response.status_code == 404


@pytest.mark.parametrize(
    "prefix",
    ["/publishing/assets/fonts", "/api/v1/publishing/assets/fonts"],
)
def test_publishing_font_serves_valid_woff2(client: TestClient, prefix: str):
    response = client.get(f"{prefix}/fraunces-latin-400-normal.woff2")
    assert response.status_code == 200
    assert response.headers["content-type"].lower() == "font/woff2"
    if prefix.startswith("/publishing/"):
        assert "public" in response.headers["cache-control"].lower()
        assert "max-age=86400" in response.headers["cache-control"].lower()
    assert response.content.startswith(b"wOF2")
    assert len(response.content) > 10_000


def test_publishing_all_expected_fonts_served(client: TestClient):
    assert len(EXPECTED_FONTS) == 6
    for filename in EXPECTED_FONTS:
        response = client.get(f"/publishing/assets/fonts/{filename}")
        assert response.status_code == 200
        assert response.headers["content-type"].lower() == "font/woff2"
        assert response.content.startswith(b"wOF2")


@pytest.mark.parametrize(
    "prefix",
    ["/publishing/assets/fonts", "/api/v1/publishing/assets/fonts"],
)
@pytest.mark.parametrize(
    "bad_filename",
    [
        "nonexistent.woff2",
        "OFL-Fraunces.txt",
        "..%2Fmain.py",
        "..%2F..%2Fmain.py",
        "../main.py",
        "fraunces-latin-400-normal.ttf",
    ],
)
def test_publishing_font_rejects_traversal_and_unknown_files(
    client: TestClient, prefix: str, bad_filename: str
):
    response = client.get(f"{prefix}/{bad_filename}")
    assert response.status_code == 404


@pytest.mark.parametrize(
    "route",
    ["/publishing/platform-whitepaper", "/api/v1/publishing/platform-whitepaper"],
)
def test_publishing_platform_whitepaper_serves_html_and_rewrites_fonts(
    client: TestClient, route: str
):
    response = client.get(route)
    assert response.status_code == 200
    content_type = response.headers["content-type"].lower()
    assert "text/html" in content_type
    assert "utf-8" in content_type

    body = response.text
    assert "../site/guide/fonts/" not in body
    for filename in EXPECTED_FONTS:
        assert f"/publishing/assets/fonts/{filename}" in body


@pytest.mark.parametrize(
    "route",
    ["/publishing/platform-keynote", "/api/v1/publishing/platform-keynote"],
)
def test_publishing_platform_keynote_serves_html_and_rewrites_fonts(
    client: TestClient,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    route: str,
):
    real_keynote = publishing_router.REPO_ROOT / publishing_router.PLATFORM_KEYNOTE_HTML_REL
    if not real_keynote.is_file():
        staged = tmp_path / publishing_router.PLATFORM_KEYNOTE_HTML_REL
        staged.parent.mkdir(parents=True, exist_ok=True)
        font_faces = "".join(
            f"@font-face{{src:url('../site/guide/fonts/{name}') format('woff2');}}"
            for name in EXPECTED_FONTS
        )
        staged.write_text(
            f"<!DOCTYPE html><html><head><style>{font_faces}</style></head><body><h1>Platform Keynote</h1></body></html>",
            encoding="utf-8",
        )
        monkeypatch.setattr(publishing_router, "REPO_ROOT", tmp_path)

    response = client.get(route)
    assert response.status_code == 200
    content_type = response.headers["content-type"].lower()
    assert "text/html" in content_type
    assert "utf-8" in content_type

    body = response.text
    assert "../site/guide/fonts/" not in body
    for filename in EXPECTED_FONTS:
        assert f"/publishing/assets/fonts/{filename}" in body


def test_openapi_schema_has_zero_duplicate_operation_ids_and_passes_contracts():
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
    assert "/api/v1/publishing/manifest" in schema["paths"]
    assert "/publishing/whitepaper" in schema["paths"]
    assert "/publishing/slides" in schema["paths"]
    assert "/publishing/platform-keynote" in schema["paths"]
    assert "/api/v1/publishing/platform-keynote" in schema["paths"]
    assert "/publishing/platform-whitepaper" in schema["paths"]
    assert "/api/v1/publishing/platform-whitepaper" in schema["paths"]
    assert "/publishing/assets/illustrations/{filename}" in schema["paths"]
    assert "/publishing/assets/fonts/{filename}" in schema["paths"]
    assert "/api/v1/publishing/assets/fonts/{filename}" in schema["paths"]

    report = validate_openapi_schema(schema)
    assert report["status"] == "pass", report["errors"]
    assert report["errors"] == []
    assert report["duplicate_operation_ids"] == []
