"""Modular FastAPI APIRouter for EE290 Course Publishing artifacts & manifest."""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse

from scripts.validate_course_publishing import (
    EXPECTED_ILLUSTRATIONS,
    ILLUSTRATION_REL_PREFIX,
    SLIDES_MD_NAME,
    WHITEPAPER_MD_NAME,
    validate_all,
)

router = APIRouter(tags=["publishing"])

REPO_ROOT = Path(__file__).resolve().parents[3]
WHITEPAPER_MD_REL = f"whitepaper/{WHITEPAPER_MD_NAME}"
WHITEPAPER_HTML_REL = "whitepaper/index.html"
SLIDES_MD_REL = f"slides/{SLIDES_MD_NAME}"
SLIDES_HTML_REL = "slides/index.html"
SOTA_ATLAS_REL = "research/SOTA-LANDSCAPE-AND-PROBLEM-SOLUTION-ATLAS.md"
ILLUSTRATIONS_REL_DIR = "research/assets/illustrations"
ILLUSTRATIONS_URL_PREFIX = "/publishing/assets/illustrations/"

ALLOWED_ILLUSTRATIONS: frozenset[str] = frozenset(EXPECTED_ILLUSTRATIONS)
_SLIDE_SECTION_RE = re.compile(
    r"""<section\b[^>]*\bclass\s*=\s*["'][^"']*\bslide\b[^"']*["']""",
    re.IGNORECASE,
)


def _resolve_tenant_id(request: Request) -> str:
    """Derive tenant_id strictly from authenticated principal (or 'local' in local mode)."""
    identity = getattr(request.state, "identity", None)
    if identity is not None and getattr(identity, "tenant_id", None):
        return str(identity.tenant_id)
    auth_config = getattr(request.app.state, "auth_config", None)
    if auth_config is not None and getattr(auth_config, "mode", "local") != "local":
        raise HTTPException(status_code=401, detail="Authentication required")
    return "local"


def _file_digest_and_size(path: Path) -> tuple[str | None, int]:
    """Return (hex_sha256, byte_length) for an existing file, or (None, 0) if missing."""
    if not path.is_file():
        return None, 0
    raw = path.read_bytes()
    return hashlib.sha256(raw).hexdigest(), len(raw)


def _count_deck_slides(html_path: Path) -> int:
    """Count top-level <section class="...slide..."> elements in the conference deck HTML."""
    if not html_path.is_file():
        return 0
    return len(_SLIDE_SECTION_RE.findall(html_path.read_text(encoding="utf-8")))


def _render_publishing_html(html_path: Path) -> HTMLResponse:
    """Read a publishing HTML file and rewrite relative illustration URLs for FastAPI serving."""
    if not html_path.is_file():
        raise HTTPException(status_code=404, detail="Publishing artifact not found")
    html_text = html_path.read_text(encoding="utf-8")
    rewritten = html_text.replace(ILLUSTRATION_REL_PREFIX, ILLUSTRATIONS_URL_PREFIX)
    return HTMLResponse(
        content=rewritten,
        status_code=200,
        media_type="text/html; charset=utf-8",
    )


@router.get("/api/v1/publishing/manifest")
def publishing_manifest(request: Request) -> JSONResponse:
    """Return live SHA-256 digests, validator status, and governance gates for course publishing artifacts."""
    _resolve_tenant_id(request)

    wp_md_sha, wp_md_bytes = _file_digest_and_size(REPO_ROOT / WHITEPAPER_MD_REL)
    wp_html_sha, wp_html_bytes = _file_digest_and_size(REPO_ROOT / WHITEPAPER_HTML_REL)
    slides_md_sha, slides_md_bytes = _file_digest_and_size(REPO_ROOT / SLIDES_MD_REL)
    slides_html_path = REPO_ROOT / SLIDES_HTML_REL
    slides_html_sha, slides_html_bytes = _file_digest_and_size(slides_html_path)
    atlas_sha, atlas_bytes = _file_digest_and_size(REPO_ROOT / SOTA_ATLAS_REL)

    illustrations: list[dict[str, Any]] = []
    for filename in EXPECTED_ILLUSTRATIONS:
        rel_path = f"{ILLUSTRATIONS_REL_DIR}/{filename}"
        sha, size = _file_digest_and_size(REPO_ROOT / rel_path)
        illustrations.append(
            {
                "filename": filename,
                "path": rel_path,
                "url": f"{ILLUSTRATIONS_URL_PREFIX}{filename}",
                "sha256": sha,
                "bytes": size,
            }
        )

    validation_report = validate_all(REPO_ROOT)
    slide_count = _count_deck_slides(slides_html_path)

    payload: dict[str, Any] = {
        "status": "ok",
        "whitepaper": {
            "md_path": WHITEPAPER_MD_REL,
            "html_path": WHITEPAPER_HTML_REL,
            "launch_url": "/publishing/whitepaper",
            "md_sha256": wp_md_sha,
            "html_sha256": wp_html_sha,
            "md_bytes": wp_md_bytes,
            "html_bytes": wp_html_bytes,
        },
        "slides": {
            "md_path": SLIDES_MD_REL,
            "html_path": SLIDES_HTML_REL,
            "launch_url": "/publishing/slides",
            "md_sha256": slides_md_sha,
            "html_sha256": slides_html_sha,
            "md_bytes": slides_md_bytes,
            "html_bytes": slides_html_bytes,
            "slide_count": slide_count,
        },
        "sota_atlas": {
            "path": SOTA_ATLAS_REL,
            "sha256": atlas_sha,
            "bytes": atlas_bytes,
        },
        "illustrations": illustrations,
        "validation": {
            "ok": bool(validation_report["ok"]),
            "error_count": int(validation_report["error_count"]),
        },
        "governance_gates": {
            "claims_allowed": False,
            "production_authorized": False,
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


@router.get("/publishing/whitepaper")
def serve_publishing_whitepaper() -> HTMLResponse:
    """Serve the rendered whitepaper HTML with FastAPI-relative illustration paths."""
    return _render_publishing_html(REPO_ROOT / WHITEPAPER_HTML_REL)


@router.get("/publishing/slides")
def serve_publishing_slides() -> HTMLResponse:
    """Serve the rendered 16-slide conference deck HTML with FastAPI-relative illustration paths."""
    return _render_publishing_html(REPO_ROOT / SLIDES_HTML_REL)


@router.get("/publishing/assets/illustrations/{filename:path}")
def serve_publishing_illustration(filename: str) -> FileResponse:
    """Serve an allowlisted 2.5D JPEG illustration from research/assets/illustrations/."""
    if filename not in ALLOWED_ILLUSTRATIONS:
        raise HTTPException(status_code=404, detail="Unknown illustration asset")
    asset_path = (REPO_ROOT / ILLUSTRATIONS_REL_DIR / filename).resolve()
    expected_dir = (REPO_ROOT / ILLUSTRATIONS_REL_DIR).resolve()
    if asset_path.parent != expected_dir or not asset_path.is_file():
        raise HTTPException(status_code=404, detail="Illustration asset not found")
    return FileResponse(
        path=asset_path,
        media_type="image/jpeg",
        headers={"Cache-Control": "public, max-age=3600"},
    )


@router.get("/publishing/{path:path}", include_in_schema=False)
def unknown_publishing_path(path: str) -> JSONResponse:
    """Ensure unknown or traversed paths under /publishing/ return 404 rather than SPA HTML."""
    raise HTTPException(status_code=404, detail="Unknown publishing artifact")
