"""Modular FastAPI APIRouter for EE290 Course Publishing artifacts & manifest."""
from __future__ import annotations

import hashlib
from pathlib import Path
import re
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse, Response

from scripts.validate_course_publishing import (
    ALL_ILLUSTRATIONS,
    ECOSYSTEM_DECK_HTML_NAME,
    ECOSYSTEM_DECK_MD_NAME,
    EXPECTED_ILLUSTRATIONS,
    FUTURE_ATLAS_REL,
    ILLUSTRATION_REL_PREFIX,
    INVESTOR_DECK_HTML_NAME,
    INVESTOR_DECK_MD_NAME,
    SLIDES_MD_NAME,
    STARTUP_PATENT_SURVEY_REL,
    WHITEPAPER_MD_NAME,
    validate_all,
)

router = APIRouter(tags=["publishing"])

REPO_ROOT = Path(__file__).resolve().parents[3]
WHITEPAPER_MD_REL = f"whitepaper/{WHITEPAPER_MD_NAME}"
WHITEPAPER_HTML_REL = "whitepaper/index.html"
SLIDES_MD_REL = f"slides/{SLIDES_MD_NAME}"
SLIDES_HTML_REL = "slides/index.html"
INVESTOR_DECK_MD_REL = f"slides/{INVESTOR_DECK_MD_NAME}"
INVESTOR_DECK_HTML_REL = f"slides/{INVESTOR_DECK_HTML_NAME}"
ECOSYSTEM_DECK_MD_REL = f"slides/{ECOSYSTEM_DECK_MD_NAME}"
ECOSYSTEM_DECK_HTML_REL = f"slides/{ECOSYSTEM_DECK_HTML_NAME}"
PLATFORM_KEYNOTE_HTML_REL = "slides/platform-keynote-deck.html"
PLATFORM_WHITEPAPER_HTML_REL = "whitepaper/platform-architecture.html"
SOTA_ATLAS_REL = "research/SOTA-LANDSCAPE-AND-PROBLEM-SOLUTION-ATLAS.md"
PLAIN_GUIDES_REL_DIR = "research/plain-guides"
ILLUSTRATIONS_REL_DIR = "research/assets/illustrations"
ILLUSTRATIONS_URL_PREFIX = "/publishing/assets/illustrations/"
API_ILLUSTRATIONS_URL_PREFIX = "/api/v1/publishing/assets/illustrations/"
FONTS_REL_DIR = "site/guide/fonts"
FONTS_REL_PREFIX = "../site/guide/fonts/"
FONTS_URL_PREFIX = "/publishing/assets/fonts/"

EXPECTED_FONTS: tuple[str, ...] = (
    "fraunces-latin-400-normal.woff2",
    "fraunces-latin-400-italic.woff2",
    "inter-tight-latin-400-normal.woff2",
    "inter-tight-latin-500-normal.woff2",
    "jetbrains-mono-latin-400-normal.woff2",
    "jetbrains-mono-latin-500-normal.woff2",
)
ALLOWED_FONTS: frozenset[str] = frozenset(EXPECTED_FONTS)
ALLOWED_ILLUSTRATIONS: frozenset[str] = frozenset(ALL_ILLUSTRATIONS)
_PLAIN_GUIDE_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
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


def _allowlisted_plain_guides() -> dict[str, Path]:
    """Return exact mapping of allowlisted plain-guide slug -> resolved Path."""
    guides_dir = (REPO_ROOT / PLAIN_GUIDES_REL_DIR).resolve()
    if not guides_dir.is_dir():
        return {}
    allowed: dict[str, Path] = {}
    for candidate in sorted(guides_dir.glob("*.md")):
        if candidate.name == "INDEX.md" or not candidate.is_file():
            continue
        resolved = candidate.resolve()
        if resolved.parent != guides_dir:
            continue
        slug = candidate.stem
        if _PLAIN_GUIDE_SLUG_RE.match(slug):
            allowed[slug] = resolved
    return allowed


def _render_publishing_html(
    html_path: Path,
    illustration_url_prefix: str = ILLUSTRATIONS_URL_PREFIX,
    fonts_url_prefix: str = FONTS_URL_PREFIX,
) -> HTMLResponse:
    """Read a publishing HTML file and rewrite relative illustration and font URLs for FastAPI serving."""
    if not html_path.is_file():
        raise HTTPException(status_code=404, detail="Publishing artifact not found")
    html_text = html_path.read_text(encoding="utf-8")
    rewritten = html_text.replace(ILLUSTRATION_REL_PREFIX, illustration_url_prefix).replace(
        FONTS_REL_PREFIX, fonts_url_prefix
    )
    return HTMLResponse(
        content=rewritten,
        status_code=200,
        media_type="text/html; charset=utf-8",
    )


def _render_publishing_markdown(md_path: Path) -> PlainTextResponse:
    """Read a publishing Markdown file and serve it as UTF-8 text/markdown."""
    if not md_path.is_file():
        raise HTTPException(status_code=404, detail="Publishing artifact not found")
    return PlainTextResponse(
        content=md_path.read_text(encoding="utf-8"),
        status_code=200,
        media_type="text/markdown; charset=utf-8",
    )


def _serve_illustration_asset(filename: str) -> FileResponse:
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


def _serve_font_asset(filename: str) -> Response:
    """Serve an allowlisted self-hosted WOFF2 font from site/guide/fonts/."""
    if filename not in ALLOWED_FONTS:
        raise HTTPException(status_code=404, detail="Unknown font asset")
    asset_path = (REPO_ROOT / FONTS_REL_DIR / filename).resolve()
    expected_dir = (REPO_ROOT / FONTS_REL_DIR).resolve()
    if asset_path.parent != expected_dir or not asset_path.is_file():
        raise HTTPException(status_code=404, detail="Font asset not found")
    return Response(
        content=asset_path.read_bytes(),
        media_type="font/woff2",
        headers={"Cache-Control": "public, max-age=86400"},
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

    investor_html_path = REPO_ROOT / INVESTOR_DECK_HTML_REL
    investor_md_path = REPO_ROOT / INVESTOR_DECK_MD_REL
    investor_html_sha, investor_html_bytes = _file_digest_and_size(investor_html_path)
    investor_md_sha, investor_md_bytes = _file_digest_and_size(investor_md_path)

    future_atlas_path = REPO_ROOT / FUTURE_ATLAS_REL
    future_atlas_sha, future_atlas_bytes = _file_digest_and_size(future_atlas_path)

    ecosystem_html_path = REPO_ROOT / ECOSYSTEM_DECK_HTML_REL
    ecosystem_md_path = REPO_ROOT / ECOSYSTEM_DECK_MD_REL
    ecosystem_html_sha, ecosystem_html_bytes = _file_digest_and_size(ecosystem_html_path)
    ecosystem_md_sha, ecosystem_md_bytes = _file_digest_and_size(ecosystem_md_path)

    startup_survey_path = REPO_ROOT / STARTUP_PATENT_SURVEY_REL
    startup_survey_sha, startup_survey_bytes = _file_digest_and_size(startup_survey_path)

    plain_guides = [
        {
            "slug": slug,
            "filename": path.name,
            "url": f"/api/v1/publishing/plain-guides/{slug}",
        }
        for slug, path in _allowlisted_plain_guides().items()
    ]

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
        "investor_deck": {
            "html_path": INVESTOR_DECK_HTML_REL,
            "md_path": INVESTOR_DECK_MD_REL,
            "url": "/api/v1/publishing/investor-deck",
            "launch_url": "/publishing/investor-deck",
            "exists": investor_html_path.is_file() and investor_md_path.is_file(),
            "html_sha256": investor_html_sha,
            "md_sha256": investor_md_sha,
            "html_bytes": investor_html_bytes,
            "md_bytes": investor_md_bytes,
        },
        "future_atlas": {
            "md_path": FUTURE_ATLAS_REL,
            "url": "/api/v1/publishing/future-atlas",
            "launch_url": "/publishing/future-atlas",
            "exists": future_atlas_path.is_file(),
            "sha256": future_atlas_sha,
            "bytes": future_atlas_bytes,
        },
        "ecosystem_deck": {
            "html_path": ECOSYSTEM_DECK_HTML_REL,
            "md_path": ECOSYSTEM_DECK_MD_REL,
            "url": "/api/v1/publishing/ecosystem-deck",
            "launch_url": "/publishing/ecosystem-deck",
            "exists": ecosystem_html_path.is_file() and ecosystem_md_path.is_file(),
            "html_sha256": ecosystem_html_sha,
            "md_sha256": ecosystem_md_sha,
            "html_bytes": ecosystem_html_bytes,
            "md_bytes": ecosystem_md_bytes,
        },
        "startup_patent_survey": {
            "md_path": STARTUP_PATENT_SURVEY_REL,
            "url": "/api/v1/publishing/startup-patent-survey",
            "launch_url": "/publishing/startup-patent-survey",
            "exists": startup_survey_path.is_file(),
            "sha256": startup_survey_sha,
            "bytes": startup_survey_bytes,
        },
        "plain_guides": plain_guides,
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


@router.get("/api/v1/publishing/investor-deck")
def api_serve_investor_deck() -> HTMLResponse:
    """Serve the rendered 12-slide investor pitch deck HTML."""
    return _render_publishing_html(REPO_ROOT / INVESTOR_DECK_HTML_REL)


@router.get("/api/v1/publishing/future-atlas")
def api_serve_future_atlas() -> PlainTextResponse:
    """Serve the 3-5 year future outlook and commercial opportunities atlas Markdown."""
    return _render_publishing_markdown(REPO_ROOT / FUTURE_ATLAS_REL)


@router.get("/api/v1/publishing/ecosystem-deck")
def api_serve_ecosystem_deck() -> HTMLResponse:
    """Serve the rendered 14-slide ecosystem, startup landscape, and patent white-space deck HTML."""
    return _render_publishing_html(
        REPO_ROOT / ECOSYSTEM_DECK_HTML_REL,
        illustration_url_prefix=API_ILLUSTRATIONS_URL_PREFIX,
    )


@router.get("/api/v1/publishing/startup-patent-survey")
def api_serve_startup_patent_survey() -> PlainTextResponse:
    """Serve the Startup Landscape and Patent White-Space Survey Markdown."""
    return _render_publishing_markdown(REPO_ROOT / STARTUP_PATENT_SURVEY_REL)


@router.get("/api/v1/publishing/platform-keynote")
def api_serve_platform_keynote() -> HTMLResponse:
    """Serve the rendered platform architecture keynote deck HTML."""
    return _render_publishing_html(REPO_ROOT / PLATFORM_KEYNOTE_HTML_REL)


@router.get("/api/v1/publishing/platform-whitepaper")
def api_serve_platform_whitepaper() -> HTMLResponse:
    """Serve the rendered platform architecture and broad field trends whitepaper HTML."""
    return _render_publishing_html(REPO_ROOT / PLATFORM_WHITEPAPER_HTML_REL)


@router.get("/api/v1/publishing/assets/illustrations/{filename:path}")
def api_serve_publishing_illustration(filename: str) -> FileResponse:
    """Serve an allowlisted 2.5D JPEG illustration via the /api/v1/publishing/ prefix."""
    return _serve_illustration_asset(filename)


@router.get("/api/v1/publishing/assets/fonts/{filename:path}")
def api_serve_publishing_font(filename: str) -> Response:
    """Serve an allowlisted self-hosted WOFF2 font via the /api/v1/publishing/ prefix."""
    return _serve_font_asset(filename)


@router.get("/api/v1/publishing/plain-guides/{slug}")
def api_serve_plain_guide(slug: str) -> PlainTextResponse:
    """Serve an allowlisted plain-English topic guide Markdown file by exact slug."""
    if not _PLAIN_GUIDE_SLUG_RE.match(slug):
        raise HTTPException(status_code=404, detail="Unknown plain guide")
    allowed = _allowlisted_plain_guides()
    guide_path = allowed.get(slug)
    if guide_path is None:
        raise HTTPException(status_code=404, detail="Unknown plain guide")
    return _render_publishing_markdown(guide_path)


@router.get("/publishing/whitepaper")
def serve_publishing_whitepaper() -> HTMLResponse:
    """Serve the rendered whitepaper HTML with FastAPI-relative illustration paths."""
    return _render_publishing_html(REPO_ROOT / WHITEPAPER_HTML_REL)


@router.get("/publishing/slides")
def serve_publishing_slides() -> HTMLResponse:
    """Serve the rendered 16-slide conference deck HTML with FastAPI-relative illustration paths."""
    return _render_publishing_html(REPO_ROOT / SLIDES_HTML_REL)


@router.get("/publishing/investor-deck")
def serve_publishing_investor_deck() -> HTMLResponse:
    """Serve the rendered 12-slide investor pitch deck HTML."""
    return _render_publishing_html(REPO_ROOT / INVESTOR_DECK_HTML_REL)


@router.get("/publishing/future-atlas")
def serve_publishing_future_atlas() -> PlainTextResponse:
    """Serve the 3-5 year future outlook and commercial opportunities atlas Markdown."""
    return _render_publishing_markdown(REPO_ROOT / FUTURE_ATLAS_REL)


@router.get("/publishing/ecosystem-deck")
def serve_publishing_ecosystem_deck() -> HTMLResponse:
    """Serve the rendered 14-slide ecosystem, startup landscape, and patent white-space deck HTML."""
    return _render_publishing_html(
        REPO_ROOT / ECOSYSTEM_DECK_HTML_REL,
        illustration_url_prefix=API_ILLUSTRATIONS_URL_PREFIX,
    )


@router.get("/publishing/startup-patent-survey")
def serve_publishing_startup_patent_survey() -> PlainTextResponse:
    """Serve the Startup Landscape and Patent White-Space Survey Markdown."""
    return _render_publishing_markdown(REPO_ROOT / STARTUP_PATENT_SURVEY_REL)


@router.get("/publishing/platform-keynote")
def serve_publishing_platform_keynote() -> HTMLResponse:
    """Serve the rendered platform architecture keynote deck HTML."""
    return _render_publishing_html(REPO_ROOT / PLATFORM_KEYNOTE_HTML_REL)


@router.get("/publishing/platform-whitepaper")
def serve_publishing_platform_whitepaper() -> HTMLResponse:
    """Serve the rendered platform architecture and broad field trends whitepaper HTML."""
    return _render_publishing_html(REPO_ROOT / PLATFORM_WHITEPAPER_HTML_REL)


@router.get("/publishing/assets/illustrations/{filename:path}")
def serve_publishing_illustration(filename: str) -> FileResponse:
    """Serve an allowlisted 2.5D JPEG illustration from research/assets/illustrations/."""
    return _serve_illustration_asset(filename)


@router.get("/publishing/assets/fonts/{filename:path}")
def serve_publishing_font(filename: str) -> Response:
    """Serve an allowlisted self-hosted WOFF2 font from site/guide/fonts/."""
    return _serve_font_asset(filename)


@router.get("/publishing/{path:path}", include_in_schema=False)
def unknown_publishing_path(path: str) -> JSONResponse:
    """Ensure unknown or traversed paths under /publishing/ return 404 rather than SPA HTML."""
    raise HTTPException(status_code=404, detail="Unknown publishing artifact")
