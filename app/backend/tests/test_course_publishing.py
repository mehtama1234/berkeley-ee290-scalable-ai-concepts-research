"""Tests for EE290 Scalable AI course publishing validator (illustrations, whitepaper, slides)."""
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

import validate_course_publishing as pub_val  # noqa: E402


def _make_valid_jpeg_bytes(size: int = 55_000) -> bytes:
    """Return synthetic bytes starting with valid JPEG magic header and exceeding 50,000 bytes."""
    assert size > pub_val.MIN_ILLUSTRATION_BYTES
    return pub_val.JPEG_MAGIC_BYTES + b"\xe0" + (b"\x00" * (size - 4))


def _make_valid_whitepaper_md() -> str:
    header = (
        "# Scalable AI First-Principles Whitepaper\n\n"
        "Review gate: claims_allowed: false | production_authorized: false\n\n"
        "## Five-Plane Architecture\n"
        "- Plane 1: Silicon roofline and memory-bandwidth ceilings.\n"
        "- Plane 2: Sparse parallelism and communication overlap.\n"
        "- Plane 3: Asynchronous RLVR rollouts and verifier leases.\n"
        "- Plane 4: Disaggregated prefill and decode serving pools.\n"
        "- Plane 5: Harness governance, guardrails, and safety gates.\n\n"
        "## 5-Whys First-Principles Analysis\n"
        "- Why 1: Decode stalls when KV cache traffic saturates HBM bandwidth.\n"
        "- Why 2: Each token reads full layer weights across low arithmetic intensity.\n"
        "- Why 3: Batching trades tail latency against memory capacity limits.\n"
        "- Why 4: Prefill bursts interfere with decode step-time budgets.\n"
        "- Why 5: Physical memory movement and queuing delay bound throughput.\n\n"
    )
    filler = (
        "Measured memory bandwidth, network collective overhead, and scheduling delay "
        "determine effective utilization across every layer of the stack. "
    ) * 45
    text = header + filler
    assert len(text) > pub_val.MIN_WHITEPAPER_MD_CHARS
    return text


def _make_valid_slides_md() -> str:
    header = (
        "# Scalable AI Conference Deck\n\n"
        "Review gate: claims_allowed: false | production_authorized: false\n\n"
        "## Agenda Across Five Planes\n"
        "- Plane 1: Hardware roofline and arithmetic intensity.\n"
        "- Plane 2: Sparse Mixture-of-Experts and collective overlap.\n"
        "- Plane 3: Asynchronous verifier-guided RL loops.\n"
        "- Plane 4: Disaggregated prefill/decode serving.\n"
        "- Plane 5: Safety harness and deterministic governance.\n\n"
    )
    filler = (
        "Each slide isolates a physical constraint, shows the measurable bottleneck, "
        "and states the falsifiable condition that changes the architectural choice. "
    ) * 30
    text = header + filler
    assert len(text) > pub_val.MIN_SLIDES_MD_CHARS
    return text


def _make_illustration_img_tags() -> str:
    return "\n".join(
        f'  <figure><img src="../research/assets/illustrations/{name}" alt="{name}"></figure>'
        for name in pub_val.EXPECTED_ILLUSTRATIONS
    )


def _make_svg_blocks(count: int = 6) -> str:
    return "\n".join(
        f'  <svg viewBox="0 0 100 40" role="img" aria-label="Chart {i}"><rect width="100" height="40"/></svg>'
        for i in range(1, count + 1)
    )


def _make_valid_whitepaper_html(svg_count: int = 6, extra_img_tags: str = "") -> str:
    return (
        "<!DOCTYPE html>\n"
        "<html lang=\"en\">\n"
        "<head><meta charset=\"utf-8\"><title>Scalable AI Whitepaper</title></head>\n"
        "<body>\n"
        "  <h1>Scalable AI First-Principles Whitepaper</h1>\n"
        f"{_make_illustration_img_tags()}\n"
        f"{extra_img_tags}\n"
        f"{_make_svg_blocks(svg_count)}\n"
        "</body>\n"
        "</html>\n"
    )


def _make_valid_slides_html(slide_count: int = 16, svg_count: int = 6, extra_img_tags: str = "") -> str:
    slides = "\n".join(
        f'  <section class="slide" data-slide="{i}"><h2>Slide {i}</h2></section>'
        for i in range(1, slide_count + 1)
    )
    return (
        "<!doctype html>\n"
        "<html lang=\"en\">\n"
        "<head><meta charset=\"utf-8\"><title>Scalable AI Conference Deck</title></head>\n"
        "<body>\n"
        f"{slides}\n"
        f"{_make_illustration_img_tags()}\n"
        f"{extra_img_tags}\n"
        f"{_make_svg_blocks(svg_count)}\n"
        "</body>\n"
        "</html>\n"
    )


def _build_synthetic_bundle(root: Path) -> Path:
    ill_dir = root / "research" / "assets" / "illustrations"
    wp_dir = root / "whitepaper"
    slides_dir = root / "slides"
    ill_dir.mkdir(parents=True, exist_ok=True)
    wp_dir.mkdir(parents=True, exist_ok=True)
    slides_dir.mkdir(parents=True, exist_ok=True)

    jpeg_payload = _make_valid_jpeg_bytes()
    for name in pub_val.EXPECTED_ILLUSTRATIONS:
        (ill_dir / name).write_bytes(jpeg_payload)

    (wp_dir / pub_val.WHITEPAPER_MD_NAME).write_text(_make_valid_whitepaper_md(), encoding="utf-8")
    (wp_dir / "index.html").write_text(_make_valid_whitepaper_html(), encoding="utf-8")

    (slides_dir / pub_val.SLIDES_MD_NAME).write_text(_make_valid_slides_md(), encoding="utf-8")
    (slides_dir / "index.html").write_text(_make_valid_slides_html(), encoding="utf-8")
    return root


def test_valid_synthetic_bundle_passes_validate_all(tmp_path: Path) -> None:
    bundle = _build_synthetic_bundle(tmp_path)
    report = pub_val.validate_all(bundle)
    assert report["ok"] is True, report["errors"]
    assert report["error_count"] == 0
    assert report["errors"] == []
    assert report["illustrations"]["ok"] is True
    assert report["whitepaper"]["ok"] is True
    assert report["whitepaper"]["svg_count"] == 6
    assert report["slides"]["ok"] is True
    assert report["slides"]["slide_count"] == 16
    assert report["slides"]["svg_count"] == 6


def test_cli_exits_zero_on_valid_synthetic_bundle_and_one_on_failure(tmp_path: Path) -> None:
    bundle = _build_synthetic_bundle(tmp_path)
    proc_ok = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "validate_course_publishing.py"), "--repo-root", str(bundle)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_ok.returncode == 0, proc_ok.stderr or proc_ok.stdout
    payload_ok = json.loads(proc_ok.stdout)
    assert payload_ok["ok"] is True
    assert payload_ok["error_count"] == 0

    (bundle / "whitepaper" / "index.html").unlink()
    proc_fail = subprocess.run(
        [sys.executable, str(SCRIPTS_DIR / "validate_course_publishing.py"), "--repo-root", str(bundle)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc_fail.returncode == 1
    payload_fail = json.loads(proc_fail.stdout)
    assert payload_fail["ok"] is False
    assert payload_fail["error_count"] >= 1


@pytest.mark.parametrize(
    "cliche",
    [
        "paradigm shift",
        "state-of-the-art",
        "synergy",
        "REVOLUTIONARY",
        "Holistic",
        "unlocks",
        "seamless",
        "game-changer",
    ],
)
def test_injected_marketing_cliche_fails_validate_cliche_free(cliche: str) -> None:
    text = f"This architecture introduces a {cliche} approach to GPU scheduling."
    errors = pub_val.validate_cliche_free(text, label="synthetic.md")
    assert len(errors) == 1
    assert "synthetic.md" in errors[0]
    assert cliche.lower() in errors[0].lower()


def test_cliche_free_respects_word_boundaries() -> None:
    clean_text = "Counterrevolutionary ideas, unholistic notes, and synergystic typos do not match whole-word cliches."
    assert pub_val.validate_cliche_free(clean_text, label="clean.md") == []


@pytest.mark.parametrize(
    "vague_phrase",
    [
        "more robust",
        "more efficient",
        "works better",
        "better performance",
        "higher accuracy",
        "more scalable",
        "MORE ROBUST",
        "Works Better",
        "Better Performance",
    ],
)
def test_injected_vague_phrase_fails_validate_plain_direct_prose(vague_phrase: str) -> None:
    text = f"This kernel schedule makes decode {vague_phrase} under heavy load."
    errors = pub_val.validate_plain_direct_prose(text, label="synthetic.md")
    assert len(errors) == 1
    assert "synthetic.md" in errors[0]
    assert "banned vague phrase" in errors[0]
    assert vague_phrase.lower() in errors[0].lower()


@pytest.mark.parametrize(
    ("analogy_sentence", "expected_matches"),
    [
        ("Imagine a commercial kitchen with six prep stations.", ["imagine a", "commercial kitchen"]),
        ("Think of a master chef plating dishes in parallel.", ["think of a", "master chef"]),
        ("A GPU acts like a chopping board during decode.", ["like a ", "chopping board"]),
        ("HBM behaves like a walk-in freezer far from SRAM.", ["like a ", "walk-in freezer"]),
        ("All-to-all dispatch creates a traffic jam on NVLink.", ["traffic jam"]),
    ],
)
def test_injected_analogy_phrasing_fails_validate_plain_direct_prose(
    analogy_sentence: str,
    expected_matches: list[str],
) -> None:
    errors = pub_val.validate_plain_direct_prose(analogy_sentence, label="analogy.md")
    assert len(errors) >= len(expected_matches), errors
    for expected in expected_matches:
        assert any(
            "banned analogy phrase" in e and expected.strip() in e.lower() for e in errors
        ), (expected, errors)


def test_vague_and_analogy_phrases_fail_validate_whitepaper_and_slides(tmp_path: Path) -> None:
    bundle = _build_synthetic_bundle(tmp_path)
    wp_dir = bundle / "whitepaper"
    slides_dir = bundle / "slides"
    ill_dir = bundle / "research" / "assets" / "illustrations"

    # Inject vague phrases and analogy framing into whitepaper MD and HTML
    wp_md = _make_valid_whitepaper_md() + "\nThis change makes training more robust and works better.\n"
    (wp_dir / pub_val.WHITEPAPER_MD_NAME).write_text(wp_md, encoding="utf-8")

    wp_html = _make_valid_whitepaper_html().replace(
        "</body>",
        "  <p>Imagine a commercial kitchen serving tokens at better performance.</p>\n</body>",
    )
    (wp_dir / "index.html").write_text(wp_html, encoding="utf-8")

    wp_report = pub_val.validate_whitepaper(wp_dir, ill_dir)
    assert wp_report["ok"] is False
    assert any("more robust" in e for e in wp_report["errors"]), wp_report["errors"]
    assert any("works better" in e for e in wp_report["errors"]), wp_report["errors"]
    assert any("imagine a" in e for e in wp_report["errors"]), wp_report["errors"]
    assert any("commercial kitchen" in e for e in wp_report["errors"]), wp_report["errors"]
    assert any("better performance" in e for e in wp_report["errors"]), wp_report["errors"]

    # Inject vague phrases and analogy framing into slides MD and HTML
    slides_md = _make_valid_slides_md() + "\nThink of a master chef delivering better performance.\n"
    (slides_dir / pub_val.SLIDES_MD_NAME).write_text(slides_md, encoding="utf-8")

    slides_html = _make_valid_slides_html().replace(
        "</body>",
        "  <p>This router is more robust and works better for routing.</p>\n</body>",
    )
    (slides_dir / "index.html").write_text(slides_html, encoding="utf-8")

    slides_report = pub_val.validate_slides(slides_dir, ill_dir)
    assert slides_report["ok"] is False
    assert any("think of a" in e for e in slides_report["errors"]), slides_report["errors"]
    assert any("master chef" in e for e in slides_report["errors"]), slides_report["errors"]
    assert any("better performance" in e for e in slides_report["errors"]), slides_report["errors"]
    assert any("more robust" in e for e in slides_report["errors"]), slides_report["errors"]
    assert any("works better" in e for e in slides_report["errors"]), slides_report["errors"]


def test_html_style_and_script_blocks_are_stripped_before_prose_scan(tmp_path: Path) -> None:
    bundle = _build_synthetic_bundle(tmp_path)
    wp_dir = bundle / "whitepaper"
    slides_dir = bundle / "slides"
    ill_dir = bundle / "research" / "assets" / "illustrations"

    style_and_script = (
        "<style>/* works better like a commercial kitchen */ .seamless { color: #111; }</style>\n"
        "<script>const note = 'Imagine a master chef with more robust better performance';</script>\n"
    )
    (wp_dir / "index.html").write_text(
        _make_valid_whitepaper_html().replace("</head>", f"{style_and_script}</head>"),
        encoding="utf-8",
    )
    (slides_dir / "index.html").write_text(
        _make_valid_slides_html().replace("</head>", f"{style_and_script}</head>"),
        encoding="utf-8",
    )

    wp_report = pub_val.validate_whitepaper(wp_dir, ill_dir)
    assert wp_report["ok"] is True, wp_report["errors"]

    slides_report = pub_val.validate_slides(slides_dir, ill_dir)
    assert slides_report["ok"] is True, slides_report["errors"]


def test_missing_or_non_jpeg_or_small_illustration_fails(tmp_path: Path) -> None:
    bundle = _build_synthetic_bundle(tmp_path)
    ill_dir = bundle / "research" / "assets" / "illustrations"

    # 1. Missing illustration
    (ill_dir / pub_val.EXPECTED_ILLUSTRATIONS[0]).unlink()
    # 2. Non-JPEG magic bytes (PNG header)
    (ill_dir / pub_val.EXPECTED_ILLUSTRATIONS[1]).write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 60_000)
    # 3. Undersized JPEG (<= 50,000 bytes)
    (ill_dir / pub_val.EXPECTED_ILLUSTRATIONS[2]).write_bytes(pub_val.JPEG_MAGIC_BYTES + b"\x00" * 1000)

    errors = pub_val.validate_illustrations(ill_dir)
    assert any("missing required illustration" in e for e in errors), errors
    assert any("invalid JPEG magic bytes" in e for e in errors), errors
    assert any("must be > 50000 bytes" in e for e in errors), errors


def test_broken_illustration_src_and_too_few_svgs_fail_whitepaper(tmp_path: Path) -> None:
    bundle = _build_synthetic_bundle(tmp_path)
    wp_dir = bundle / "whitepaper"
    ill_dir = bundle / "research" / "assets" / "illustrations"

    broken_html = _make_valid_whitepaper_html(
        svg_count=3,
        extra_img_tags='  <img src="../research/assets/illustrations/missing_diagram_25d.jpg" alt="broken">',
    )
    (wp_dir / "index.html").write_text(broken_html, encoding="utf-8")

    report = pub_val.validate_whitepaper(wp_dir, ill_dir)
    assert report["ok"] is False
    assert any("at least 6 <svg> elements" in e for e in report["errors"]), report["errors"]
    assert any("missing_diagram_25d.jpg" in e for e in report["errors"]), report["errors"]


def test_broken_illustration_src_too_few_slides_and_svgs_fail_slides(tmp_path: Path) -> None:
    bundle = _build_synthetic_bundle(tmp_path)
    slides_dir = bundle / "slides"
    ill_dir = bundle / "research" / "assets" / "illustrations"

    broken_html = _make_valid_slides_html(
        slide_count=10,
        svg_count=4,
        extra_img_tags='  <img src="../research/assets/illustrations/nonexistent_slide.jpg" alt="broken">',
    )
    (slides_dir / "index.html").write_text(broken_html, encoding="utf-8")

    report = pub_val.validate_slides(slides_dir, ill_dir)
    assert report["ok"] is False
    assert report["slide_count"] == 10
    assert any("at least 16 slides" in e for e in report["errors"]), report["errors"]
    assert any("at least 6 <svg> elements" in e for e in report["errors"]), report["errors"]
    assert any("nonexistent_slide.jpg" in e for e in report["errors"]), report["errors"]


def test_missing_review_gates_fail_whitepaper_and_slides(tmp_path: Path) -> None:
    bundle = _build_synthetic_bundle(tmp_path)
    ill_dir = bundle / "research" / "assets" / "illustrations"

    wp_md = _make_valid_whitepaper_md().replace("claims_allowed: false", "claims_allowed: true")
    wp_md = wp_md.replace("production_authorized: false", "")
    (bundle / "whitepaper" / pub_val.WHITEPAPER_MD_NAME).write_text(wp_md, encoding="utf-8")

    slides_md = _make_valid_slides_md().replace("claims_allowed: false", "").replace(
        "production_authorized: false", ""
    )
    (bundle / "slides" / pub_val.SLIDES_MD_NAME).write_text(slides_md, encoding="utf-8")

    wp_report = pub_val.validate_whitepaper(bundle / "whitepaper", ill_dir)
    assert wp_report["ok"] is False
    assert any("claims_allowed: false" in e for e in wp_report["errors"]), wp_report["errors"]
    assert any("production_authorized: false" in e for e in wp_report["errors"]), wp_report["errors"]

    slides_report = pub_val.validate_slides(bundle / "slides", ill_dir)
    assert slides_report["ok"] is False
    assert any("claims_allowed: false" in e for e in slides_report["errors"]), slides_report["errors"]
    assert any("production_authorized: false" in e for e in slides_report["errors"]), slides_report["errors"]


def test_missing_five_whys_and_plane_fail_whitepaper(tmp_path: Path) -> None:
    bundle = _build_synthetic_bundle(tmp_path)
    ill_dir = bundle / "research" / "assets" / "illustrations"

    wp_md = _make_valid_whitepaper_md()
    for token in ("5-Whys", "Why 1", "Why 2", "Why 3", "Why 4", "Why 5", "Plane 4"):
        wp_md = wp_md.replace(token, "Section")
    (bundle / "whitepaper" / pub_val.WHITEPAPER_MD_NAME).write_text(wp_md, encoding="utf-8")

    wp_report = pub_val.validate_whitepaper(bundle / "whitepaper", ill_dir)
    assert wp_report["ok"] is False
    assert any("5-Whys" in e for e in wp_report["errors"]), wp_report["errors"]
    assert any("Plane 4" in e for e in wp_report["errors"]), wp_report["errors"]


def test_real_repo_illustrations_pass() -> None:
    errors = pub_val.validate_illustrations(REPO_ROOT / "research" / "assets" / "illustrations")
    assert errors == [], errors


def test_real_repo_course_publishing_passes() -> None:
    report = pub_val.validate_all(REPO_ROOT)
    assert report["ok"] is True, report["errors"]
    assert report["error_count"] == 0
    assert report["illustrations"]["ok"] is True
    assert report["whitepaper"]["ok"] is True
    assert report["slides"]["ok"] is True
