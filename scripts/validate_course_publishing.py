#!/usr/bin/env python3
"""Deterministic offline validator for EE290 Scalable AI course publishing artifacts.

Validates:
  1. research/assets/illustrations/:
     - All 6 expected 2.5D JPEG illustrations exist, start with JPEG magic bytes
       (0xFF 0xD8 0xFF), and exceed 50,000 bytes.
  2. whitepaper/:
     - SCALABLE-AI-FIRST-PRINCIPLES-WHITEPAPER.md exists, > 4,000 chars,
       cliche-free, covers Planes 1-5, includes 5-Whys structure, and carries
       claims_allowed: false and production_authorized: false gates.
     - index.html exists, valid HTML5, cliche-free, >= 6 inline <svg> elements,
       references all 6 illustrations, and all illustration src paths resolve.
  3. slides/:
     - SCALABLE-AI-CONFERENCE-DECK.md exists, > 3,000 chars, cliche-free,
       covers Planes 1-5, and carries claims_allowed: false and
       production_authorized: false gates.
     - index.html exists, valid HTML5, cliche-free, >= 16 slides, >= 6 inline
       <svg> elements, references all 6 illustrations, and all illustration src
       paths resolve.

Pure Python stdlib (zero third-party dependencies).
"""
from __future__ import annotations

import argparse
import hashlib
import html as html_lib
import json
from pathlib import Path
import re
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]

BANNED_CLICHES = (
    "revolutionary",
    "paradigm shift",
    "state-of-the-art",
    "holistic",
    "unlocks",
    "seamless",
    "game-changer",
    "synergy",
)

BANNED_VAGUE_PHRASES = (
    "more robust",
    "more efficient",
    "works better",
    "better performance",
    "higher accuracy",
    "more scalable",
)

BANNED_ANALOGY_PATTERNS = (
    "imagine a",
    "think of a",
    "like a ",
    "commercial kitchen",
    "master chef",
    "chopping board",
    "walk-in freezer",
    "traffic jam",
)

BANNED_DECK_PLACEHOLDERS = (
    "No product specifications wired yet",
    "No kill criteria wired yet",
)

EXPECTED_ILLUSTRATIONS = (
    "hero_five_plane_flywheel_25d.jpg",
    "plane1_silicon_roofline_25d.jpg",
    "plane2_sparse_parallelism_25d.jpg",
    "plane3_async_rlvr_25d.jpg",
    "plane4_disaggregated_serving_25d.jpg",
    "plane5_harness_safety_25d.jpg",
)

ECOSYSTEM_ILLUSTRATIONS = (
    "ecosystem_startup_landscape_25d.jpg",
    "patent_whitespace_radar_25d.jpg",
    "future_frontier_2031_25d.jpg",
)

ALL_ILLUSTRATIONS = EXPECTED_ILLUSTRATIONS + ECOSYSTEM_ILLUSTRATIONS

JPEG_MAGIC_BYTES = b"\xff\xd8\xff"
MIN_ILLUSTRATION_BYTES = 50_000
MIN_WHITEPAPER_MD_CHARS = 4_000
MIN_SLIDES_MD_CHARS = 3_000
MIN_SVG_COUNT = 6
MIN_SLIDE_COUNT = 16
EXPECTED_GUIDE_DECK_SLIDES = 6
EXPECTED_INVESTOR_DECK_SLIDES = 12
MIN_INVESTOR_DECK_SVGS = 4
EXPECTED_ECOSYSTEM_DECK_SLIDES = 14
MIN_ECOSYSTEM_DECK_SVGS = 8
MAX_PROSE_SENTENCE_WORDS = 28

ILLUSTRATION_REL_PREFIX = "../research/assets/illustrations/"
WHITEPAPER_MD_NAME = "SCALABLE-AI-FIRST-PRINCIPLES-WHITEPAPER.md"
SLIDES_MD_NAME = "SCALABLE-AI-CONFERENCE-DECK.md"
FUTURE_ATLAS_REL = "research/FUTURE-OUTLOOK-AND-COMMERCIAL-OPPORTUNITIES.md"
INVESTOR_DECK_MD_NAME = "INVESTOR-PITCH-DECK.md"
INVESTOR_DECK_HTML_NAME = "investor-deck.html"
STARTUP_PATENT_SURVEY_REL = "research/STARTUP-LANDSCAPE-AND-PATENT-WHITESPACE-SURVEY.md"
ECOSYSTEM_DECK_MD_NAME = "ECOSYSTEM-LANDSCAPE-DECK.md"
ECOSYSTEM_DECK_HTML_NAME = "ecosystem-landscape-deck.html"


def _compile_phrase_patterns(
    phrases: tuple[str, ...],
) -> tuple[tuple[str, re.Pattern[str]], ...]:
    compiled: list[tuple[str, re.Pattern[str]]] = []
    for phrase in phrases:
        if phrase.endswith(" "):
            body = re.escape(phrase.rstrip()).replace(r"\ ", r"\s+")
            regex = r"\b" + body + r"\s+"
        else:
            body = re.escape(phrase).replace(r"\ ", r"\s+")
            regex = r"\b" + body + r"\b"
        compiled.append((phrase, re.compile(regex, re.IGNORECASE)))
    return tuple(compiled)


_CLICHE_PATTERNS = _compile_phrase_patterns(BANNED_CLICHES)
_VAGUE_PHRASE_PATTERNS = _compile_phrase_patterns(BANNED_VAGUE_PHRASES)
_ANALOGY_PATTERNS = _compile_phrase_patterns(BANNED_ANALOGY_PATTERNS)

_HTML5_DOCTYPE_RE = re.compile(r"^\s*\ufeff?<!doctype\s+html\s*>", re.IGNORECASE)
_HTML_STYLE_BLOCK_RE = re.compile(r"<style\b[^>]*>.*?</style>", re.IGNORECASE | re.DOTALL)
_HTML_SCRIPT_BLOCK_RE = re.compile(r"<script\b[^>]*>.*?</script>", re.IGNORECASE | re.DOTALL)
_HTML_SVG_BLOCK_RE = re.compile(r"<svg\b[^>]*>.*?</svg>", re.IGNORECASE | re.DOTALL)
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_HTML_PROSE_BLOCK_RE = re.compile(r"<(?:p|li)\b[^>]*>(.*?)</(?:p|li)>", re.IGNORECASE | re.DOTALL)
_SVG_TAG_RE = re.compile(r"<svg\b", re.IGNORECASE)
_HTML_OPEN_TAG_RE = re.compile(r"<[a-zA-Z][a-zA-Z0-9:-]*\b[^>]*>", re.DOTALL)
_SLIDE_CLASS_RE = re.compile(r"""\bclass\s*=\s*["'][^"']*\bslide\b[^"']*["']""", re.IGNORECASE)
_DATA_SLIDE_RE = re.compile(r"\bdata-slide(?:\s*=|\b)", re.IGNORECASE)
_DATA_SLIDE_VALUE_RE = re.compile(r"""\bdata-slide\s*=\s*["'](\d+)["']""", re.IGNORECASE)
_ILLUSTRATION_SRC_RE = re.compile(
    r"""\bsrc\s*=\s*["'](\.\./research/assets/illustrations/[^"']+)["']""",
    re.IGNORECASE,
)
_CLAIMS_ALLOWED_FALSE_RE = re.compile(r"\bclaims_allowed\s*:\s*false\b", re.IGNORECASE)
_PRODUCTION_AUTH_FALSE_RE = re.compile(r"\bproduction_authorized\s*:\s*false\b", re.IGNORECASE)
_FIVE_WHYS_LABEL_RE = re.compile(r"\b5[-\s]Whys\b", re.IGNORECASE)
_MD_FENCED_CODE_RE = re.compile(r"```.*?```", re.DOTALL)
_MD_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:[-'/][A-Za-z0-9]+)*")
_THREE_TO_FIVE_YEAR_RE = re.compile(r"\b3\s*(?:[-–—]|to)\s*5\s*(?:[-–—]?\s*)?year", re.IGNORECASE)
_COMMERCIAL_RE = re.compile(r"\bcommercial\b", re.IGNORECASE)
_PATENT_WHITESPACE_RE = re.compile(r"\bpatent\s+white[\s-]*space\b", re.IGNORECASE)
_SLIDE_CONTAINER_OPEN_RE = re.compile(r"<(?:section|article|div)\b[^>]*>", re.IGNORECASE | re.DOTALL)
_EXACT_SLIDE_CLASS_RE = re.compile(
    r"""\bclass\s*=\s*["'](?:[^"']*\s)?slide(?:\s[^"']*)?["']""",
    re.IGNORECASE,
)


def _strip_html_style_and_script(html_text: str) -> str:
    """Strip <style> and <script> blocks from HTML before scanning prose."""
    cleaned = _HTML_STYLE_BLOCK_RE.sub(" ", html_text)
    cleaned = _HTML_SCRIPT_BLOCK_RE.sub(" ", cleaned)
    return cleaned


def validate_cliche_free(text: str, label: str) -> list[str]:
    """Return errors for any banned marketing cliches found in text."""
    errors: list[str] = []
    for cliche, pattern in _CLICHE_PATTERNS:
        if pattern.search(text):
            errors.append(f"{label}: contains banned marketing cliche '{cliche}'")
    return errors


def validate_plain_direct_prose(text: str, label: str) -> list[str]:
    """Return errors for banned marketing cliches, circular vague phrases, or analogy framing."""
    errors = validate_cliche_free(text, label)
    for phrase, pattern in _VAGUE_PHRASE_PATTERNS:
        if pattern.search(text):
            errors.append(f"{label}: contains banned vague phrase '{phrase}'")
    for phrase, pattern in _ANALOGY_PATTERNS:
        if pattern.search(text):
            errors.append(f"{label}: contains banned analogy phrase '{phrase}'")
    return errors


def validate_illustrations(illustrations_dir: Path) -> list[str]:
    """Validate that all 6 expected 2.5D JPEG illustrations exist and are valid JPEGs > 50,000 bytes."""
    errors: list[str] = []
    if not illustrations_dir.is_dir():
        return [f"{illustrations_dir}: illustrations directory does not exist"]

    for filename in EXPECTED_ILLUSTRATIONS:
        path = illustrations_dir / filename
        if not path.is_file():
            errors.append(f"{path}: missing required illustration '{filename}'")
            continue

        size = path.stat().st_size
        if size <= MIN_ILLUSTRATION_BYTES:
            errors.append(
                f"{path}: illustration size {size} bytes must be > {MIN_ILLUSTRATION_BYTES} bytes"
            )

        with path.open("rb") as fh:
            header = fh.read(3)
        if header != JPEG_MAGIC_BYTES:
            errors.append(
                f"{path}: invalid JPEG magic bytes {header!r} (expected {JPEG_MAGIC_BYTES!r})"
            )

    return errors


def _validate_planes_and_gates(text: str, label: str) -> list[str]:
    errors: list[str] = []
    for plane_num in range(1, 6):
        if not re.search(rf"\bPlane\s+{plane_num}\b", text, re.IGNORECASE):
            errors.append(f"{label}: missing required reference to 'Plane {plane_num}'")
    if not _CLAIMS_ALLOWED_FALSE_RE.search(text):
        errors.append(f"{label}: missing required gate 'claims_allowed: false'")
    if not _PRODUCTION_AUTH_FALSE_RE.search(text):
        errors.append(f"{label}: missing required gate 'production_authorized: false'")
    return errors


def _count_slides(html_text: str) -> int:
    count = 0
    for tag in _HTML_OPEN_TAG_RE.findall(html_text):
        if _SLIDE_CLASS_RE.search(tag) or _DATA_SLIDE_RE.search(tag):
            count += 1
    return count


def _validate_html_illustrations(
    html_text: str,
    illustrations_dir: Path,
    label: str,
) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    raw_srcs = _ILLUSTRATION_SRC_RE.findall(html_text)
    referenced: list[str] = []

    for rel_src in raw_srcs:
        clean_src = rel_src.split("?", 1)[0].split("#", 1)[0]
        rel_name = clean_src[len(ILLUSTRATION_REL_PREFIX) :]
        referenced.append(rel_name)
        candidate = illustrations_dir / rel_name
        if not rel_name or ".." in Path(rel_name).parts or not candidate.is_file():
            errors.append(
                f"{label}: illustration src '{rel_src}' does not resolve to an existing file in {illustrations_dir}"
            )

    for expected_name in EXPECTED_ILLUSTRATIONS:
        expected_ref = f"{ILLUSTRATION_REL_PREFIX}{expected_name}"
        if expected_ref not in html_text:
            errors.append(f"{label}: missing required illustration reference '{expected_ref}'")

    return errors, sorted(set(referenced))


def validate_whitepaper(whitepaper_dir: Path, illustrations_dir: Path) -> dict[str, Any]:
    """Validate whitepaper Markdown and HTML artifacts."""
    errors: list[str] = []
    md_path = whitepaper_dir / WHITEPAPER_MD_NAME
    html_path = whitepaper_dir / "index.html"

    md_chars = 0
    if not md_path.is_file():
        errors.append(f"{md_path}: whitepaper Markdown file does not exist")
    else:
        md_text = md_path.read_text(encoding="utf-8")
        md_chars = len(md_text)
        md_label = str(md_path)
        if md_chars <= MIN_WHITEPAPER_MD_CHARS:
            errors.append(
                f"{md_label}: length {md_chars} chars must be > {MIN_WHITEPAPER_MD_CHARS} chars"
            )
        errors.extend(validate_plain_direct_prose(md_text, md_label))
        errors.extend(_validate_planes_and_gates(md_text, md_label))

        has_all_why_steps = all(
            re.search(rf"\bWhy\s+{idx}\b", md_text, re.IGNORECASE) for idx in range(1, 6)
        )
        has_five_whys_label = bool(_FIVE_WHYS_LABEL_RE.search(md_text))
        if not (has_all_why_steps or has_five_whys_label):
            errors.append(
                f"{md_label}: missing explicit 5-Whys structure ('Why 1'..'Why 5' or '5-Whys')"
            )

    svg_count = 0
    referenced_illustrations: list[str] = []
    if not html_path.is_file():
        errors.append(f"{html_path}: whitepaper HTML file does not exist")
    else:
        html_text = html_path.read_text(encoding="utf-8")
        html_label = str(html_path)
        if not _HTML5_DOCTYPE_RE.match(html_text):
            errors.append(f"{html_label}: missing valid HTML5 <!DOCTYPE html> declaration")
        errors.extend(
            validate_plain_direct_prose(_strip_html_style_and_script(html_text), html_label)
        )
        svg_count = len(_SVG_TAG_RE.findall(html_text))
        if svg_count < MIN_SVG_COUNT:
            errors.append(
                f"{html_label}: must contain at least {MIN_SVG_COUNT} <svg> elements (found {svg_count})"
            )
        ill_errors, referenced_illustrations = _validate_html_illustrations(
            html_text, illustrations_dir, html_label
        )
        errors.extend(ill_errors)

    return {
        "ok": len(errors) == 0,
        "error_count": len(errors),
        "errors": errors,
        "md_path": str(md_path),
        "html_path": str(html_path),
        "md_chars": md_chars,
        "svg_count": svg_count,
        "referenced_illustrations": referenced_illustrations,
    }


def validate_slides(slides_dir: Path, illustrations_dir: Path) -> dict[str, Any]:
    """Validate conference slide deck Markdown and HTML artifacts."""
    errors: list[str] = []
    md_path = slides_dir / SLIDES_MD_NAME
    html_path = slides_dir / "index.html"

    md_chars = 0
    if not md_path.is_file():
        errors.append(f"{md_path}: conference deck Markdown file does not exist")
    else:
        md_text = md_path.read_text(encoding="utf-8")
        md_chars = len(md_text)
        md_label = str(md_path)
        if md_chars <= MIN_SLIDES_MD_CHARS:
            errors.append(
                f"{md_label}: length {md_chars} chars must be > {MIN_SLIDES_MD_CHARS} chars"
            )
        errors.extend(validate_plain_direct_prose(md_text, md_label))
        errors.extend(_validate_planes_and_gates(md_text, md_label))

    slide_count = 0
    svg_count = 0
    referenced_illustrations: list[str] = []
    if not html_path.is_file():
        errors.append(f"{html_path}: conference deck HTML file does not exist")
    else:
        html_text = html_path.read_text(encoding="utf-8")
        html_label = str(html_path)
        if not _HTML5_DOCTYPE_RE.match(html_text):
            errors.append(f"{html_label}: missing valid HTML5 <!DOCTYPE html> declaration")
        errors.extend(
            validate_plain_direct_prose(_strip_html_style_and_script(html_text), html_label)
        )
        slide_count = _count_slides(html_text)
        if slide_count < MIN_SLIDE_COUNT:
            errors.append(
                f"{html_label}: must contain at least {MIN_SLIDE_COUNT} slides (found {slide_count})"
            )
        svg_count = len(_SVG_TAG_RE.findall(html_text))
        if svg_count < MIN_SVG_COUNT:
            errors.append(
                f"{html_label}: must contain at least {MIN_SVG_COUNT} <svg> elements (found {svg_count})"
            )
        ill_errors, referenced_illustrations = _validate_html_illustrations(
            html_text, illustrations_dir, html_label
        )
        errors.extend(ill_errors)

    return {
        "ok": len(errors) == 0,
        "error_count": len(errors),
        "errors": errors,
        "md_path": str(md_path),
        "html_path": str(html_path),
        "md_chars": md_chars,
        "slide_count": slide_count,
        "svg_count": svg_count,
        "referenced_illustrations": referenced_illustrations,
    }


def _split_sentences(block: str) -> list[str]:
    """Split a prose block into sentences while preserving decimals, filenames, and abbreviations."""
    text = re.sub(r"\s+", " ", block).strip()
    if not text:
        return []
    text = re.sub(r"^\d+[.)]\s+", "", text)
    # Protect decimals (e.g. 28.6, 0.3), filenames (run_all_labs.py), and common abbreviations.
    dot_token = "\u2423"
    text = re.sub(r"(?<=\d)\.(?=\d)", dot_token, text)
    text = re.sub(
        r"(?<=\w)\.(?=(?:py|md|html|json|css|js|txt|sh|yml|yaml|go|jpg|png|svg)\b)",
        dot_token,
        text,
        flags=re.IGNORECASE,
    )
    text = re.sub(r"\b(e\.g|i\.e|vs|Dr|Prof|Fig|No)\.", lambda m: m.group(0).replace(".", dot_token), text, flags=re.IGNORECASE)
    raw_parts = re.split(r"[.!?]+(?:\s+|$)", text)
    return [part.replace(dot_token, ".").strip() for part in raw_parts if part.strip()]


def _validate_max_sentence_words(
    prose_blocks: list[str],
    label: str,
    max_words: int = MAX_PROSE_SENTENCE_WORDS,
) -> list[str]:
    """Return errors for any prose sentence exceeding max_words words."""
    errors: list[str] = []
    for block in prose_blocks:
        for sentence in _split_sentences(block):
            words = _WORD_RE.findall(sentence)
            if len(words) > max_words:
                snippet = sentence[:110] + ("..." if len(sentence) > 110 else "")
                errors.append(
                    f"{label}: prose sentence has {len(words)} words (max {max_words}): '{snippet}'"
                )
    return errors


def _extract_markdown_prose_paragraphs(md_text: str) -> list[str]:
    """Extract prose paragraphs from Markdown, skipping code fences, tables, headings, and metadata."""
    cleaned = _MD_FENCED_CODE_RE.sub("\n", md_text)
    blocks: list[str] = []
    current: list[str] = []

    def _flush() -> None:
        if current:
            blocks.append(" ".join(current))
            current.clear()

    for raw_line in cleaned.splitlines():
        line = raw_line.strip()
        if not line:
            _flush()
            continue
        if (
            line.startswith("#")
            or line.startswith("|")
            or line.startswith("<!--")
            or re.match(r"^[-*_]{3,}$", line)
        ):
            _flush()
            continue
        # Strip blockquote prefix
        if line.startswith(">"):
            line = line.lstrip(">").strip()
            if not line:
                _flush()
                continue
        # Skip pure metadata key: value lines (e.g. source_sha256: <hex>, claims_allowed: false)
        if re.match(r"^(?:[-*]\s+)?(?:\*\*)?[a-z][a-z0-9_ -]{1,32}(?:\*\*)?:\s*(?:`[^`]+`|false|true|[0-9a-f]{16,}|\S+/\S+)\s*$", line, re.IGNORECASE):
            _flush()
            continue
        # Normalize markdown links and emphasis
        normalized = _MD_LINK_RE.sub(r"\1", line)
        normalized = normalized.replace("**", "").replace("__", "")
        # Treat bullet / numbered list items as standalone blocks
        list_match = re.match(r"^(?:[-*+]|\d+[.)])\s+(.*)$", normalized)
        if list_match:
            _flush()
            blocks.append(list_match.group(1).strip())
        else:
            current.append(normalized)

    _flush()
    return blocks


def _extract_html_prose_blocks(html_text: str) -> list[str]:
    """Extract visible <p> and <li> prose blocks from HTML after stripping style/script/svg."""
    cleaned = _strip_html_style_and_script(html_text)
    cleaned = _HTML_SVG_BLOCK_RE.sub(" ", cleaned)
    blocks: list[str] = []
    for match in _HTML_PROSE_BLOCK_RE.finditer(cleaned):
        inner = _HTML_TAG_RE.sub(" ", match.group(1))
        text = html_lib.unescape(inner)
        text = re.sub(r"\s+", " ", text).strip()
        if text:
            blocks.append(text)
    return blocks


def _has_five_whys_section(text: str) -> bool:
    """Return True if text contains a 5-Whys structure with 5 numbered why items."""
    if all(re.search(rf"\bWhy\s+{idx}\b", text, re.IGNORECASE) for idx in range(1, 6)):
        return True
    if all(
        re.search(
            rf"(?:^|\n)\s*(?:[-*]\s*)?(?:\*\*|__)?{idx}[.)]\s*(?:\*\*|__)?\s*Why\b",
            text,
            re.IGNORECASE,
        )
        for idx in range(1, 6)
    ):
        return True
    if _FIVE_WHYS_LABEL_RE.search(text):
        # Check for 5 numbered items anywhere after a 5-Whys heading/label
        m = _FIVE_WHYS_LABEL_RE.search(text)
        assert m is not None
        tail = text[m.start() :]
        if all(
            re.search(rf"(?:^|\n)\s*(?:[-*]\s*)?(?:\*\*|__)?{idx}[.)]\s+", tail)
            for idx in range(1, 6)
        ):
            return True
    return False


def validate_plain_guides(repo_root: Path) -> list[str]:
    """Validate research/plain-guides/INDEX.md and every SHA-256 pinned plain guide."""
    errors: list[str] = []
    deep_surveys_dir = repo_root / "research" / "deep-surveys"
    plain_guides_dir = repo_root / "research" / "plain-guides"

    if not deep_surveys_dir.is_dir():
        return [f"{deep_surveys_dir}: deep-surveys directory does not exist"]

    survey_files = sorted(deep_surveys_dir.glob("*.md"))
    if not survey_files:
        return [f"{deep_surveys_dir}: no deep-survey Markdown files found"]

    if not plain_guides_dir.is_dir():
        return [f"{plain_guides_dir}: plain-guides directory does not exist"]

    index_path = plain_guides_dir / "INDEX.md"
    if not index_path.is_file():
        errors.append(f"{index_path}: missing required plain-guides INDEX.md")
    else:
        index_text = index_path.read_text(encoding="utf-8")
        errors.extend(validate_plain_direct_prose(index_text, str(index_path)))

    for survey_path in survey_files:
        slug = survey_path.stem
        guide_path = plain_guides_dir / f"{slug}.md"
        if not guide_path.is_file():
            errors.append(
                f"{guide_path}: missing required plain guide for deep survey '{survey_path.name}'"
            )
            continue

        guide_text = guide_path.read_text(encoding="utf-8")
        guide_label = str(guide_path)

        expected_sha256 = hashlib.sha256(survey_path.read_bytes()).hexdigest()
        if expected_sha256 not in guide_text.lower():
            errors.append(
                f"{guide_label}: missing exact SHA-256 '{expected_sha256}' of source '{survey_path.name}'"
            )

        if not _CLAIMS_ALLOWED_FALSE_RE.search(guide_text):
            errors.append(f"{guide_label}: missing required gate 'claims_allowed: false'")
        if not _PRODUCTION_AUTH_FALSE_RE.search(guide_text):
            errors.append(f"{guide_label}: missing required gate 'production_authorized: false'")

        if not _has_five_whys_section(guide_text):
            errors.append(
                f"{guide_label}: missing required 5-Whys section ('1. Why'..'5. Why' or 'Why 1'..'Why 5')"
            )

        errors.extend(validate_plain_direct_prose(guide_text, guide_label))
        prose_blocks = _extract_markdown_prose_paragraphs(guide_text)
        errors.extend(
            _validate_max_sentence_words(prose_blocks, guide_label, MAX_PROSE_SENTENCE_WORDS)
        )

    return errors


def validate_guide_deck(repo_root: Path) -> list[str]:
    """Validate site/guide/deck.html for 6 slides, zero placeholders, gates, and plain prose."""
    deck_path = repo_root / "site" / "guide" / "deck.html"
    if not deck_path.is_file():
        return [f"{deck_path}: Guide deck HTML file does not exist"]

    html_text = deck_path.read_text(encoding="utf-8")
    label = str(deck_path)
    errors: list[str] = []

    if not _HTML5_DOCTYPE_RE.match(html_text):
        errors.append(f"{label}: missing valid HTML5 <!DOCTYPE html> declaration")

    found_slides = sorted(set(_DATA_SLIDE_VALUE_RE.findall(html_text)))
    expected_slides = [str(i) for i in range(EXPECTED_GUIDE_DECK_SLIDES)]
    if found_slides != expected_slides:
        errors.append(
            f"{label}: must contain slides data-slide='0'..'5' (found {found_slides})"
        )

    cleaned = _strip_html_style_and_script(html_text)
    for placeholder in BANNED_DECK_PLACEHOLDERS:
        if placeholder.lower() in cleaned.lower():
            errors.append(f"{label}: contains banned placeholder text '{placeholder}'")

    if not _CLAIMS_ALLOWED_FALSE_RE.search(cleaned):
        errors.append(f"{label}: missing required gate 'claims_allowed: false'")
    if not _PRODUCTION_AUTH_FALSE_RE.search(cleaned):
        errors.append(f"{label}: missing required gate 'production_authorized: false'")

    errors.extend(validate_plain_direct_prose(cleaned, label))
    prose_blocks = _extract_html_prose_blocks(html_text)
    errors.extend(
        _validate_max_sentence_words(prose_blocks, label, MAX_PROSE_SENTENCE_WORDS)
    )

    return errors


def _count_investor_slides(html_text: str) -> int:
    """Count slide container tags (<section|article|div>) carrying class='slide' or data-slide."""
    cleaned = _strip_html_style_and_script(html_text)
    count = 0
    for tag in _SLIDE_CONTAINER_OPEN_RE.findall(cleaned):
        if _EXACT_SLIDE_CLASS_RE.search(tag) or _DATA_SLIDE_RE.search(tag):
            count += 1
    return count


def validate_future_atlas(repo_root: Path) -> list[str]:
    """Validate research/FUTURE-OUTLOOK-AND-COMMERCIAL-OPPORTUNITIES.md."""
    atlas_path = repo_root / FUTURE_ATLAS_REL
    if not atlas_path.is_file():
        return [f"{atlas_path}: future atlas Markdown file does not exist"]

    text = atlas_path.read_text(encoding="utf-8")
    label = str(atlas_path)
    errors: list[str] = []

    if not _THREE_TO_FIVE_YEAR_RE.search(text):
        errors.append(f"{label}: missing required 3-5 year outlook reference")
    if not _COMMERCIAL_RE.search(text):
        errors.append(f"{label}: missing required commercial opportunities reference")

    errors.extend(_validate_planes_and_gates(text, label))
    errors.extend(validate_plain_direct_prose(text, label))
    prose_blocks = _extract_markdown_prose_paragraphs(text)
    errors.extend(
        _validate_max_sentence_words(prose_blocks, label, MAX_PROSE_SENTENCE_WORDS)
    )
    return errors


def validate_investor_deck(repo_root: Path) -> list[str]:
    """Validate slides/INVESTOR-PITCH-DECK.md and slides/investor-deck.html."""
    slides_dir = repo_root / "slides"
    md_path = slides_dir / INVESTOR_DECK_MD_NAME
    html_path = slides_dir / INVESTOR_DECK_HTML_NAME
    errors: list[str] = []

    if not md_path.is_file():
        errors.append(f"{md_path}: investor pitch deck Markdown file does not exist")
    else:
        md_text = md_path.read_text(encoding="utf-8")
        md_label = str(md_path)
        if not _CLAIMS_ALLOWED_FALSE_RE.search(md_text):
            errors.append(f"{md_label}: missing required gate 'claims_allowed: false'")
        if not _PRODUCTION_AUTH_FALSE_RE.search(md_text):
            errors.append(f"{md_label}: missing required gate 'production_authorized: false'")
        errors.extend(validate_plain_direct_prose(md_text, md_label))
        md_blocks = _extract_markdown_prose_paragraphs(md_text)
        errors.extend(
            _validate_max_sentence_words(md_blocks, md_label, MAX_PROSE_SENTENCE_WORDS)
        )

    if not html_path.is_file():
        errors.append(f"{html_path}: investor pitch deck HTML file does not exist")
    else:
        html_text = html_path.read_text(encoding="utf-8")
        html_label = str(html_path)
        if not _HTML5_DOCTYPE_RE.match(html_text):
            errors.append(f"{html_label}: missing valid HTML5 <!DOCTYPE html> declaration")
        slide_count = _count_investor_slides(html_text)
        if slide_count != EXPECTED_INVESTOR_DECK_SLIDES:
            errors.append(
                f"{html_label}: must contain exactly {EXPECTED_INVESTOR_DECK_SLIDES} slides (found {slide_count})"
            )
        svg_count = len(_SVG_TAG_RE.findall(html_text))
        if svg_count < MIN_INVESTOR_DECK_SVGS:
            errors.append(
                f"{html_label}: must contain at least {MIN_INVESTOR_DECK_SVGS} <svg> elements (found {svg_count})"
            )
        cleaned = _strip_html_style_and_script(html_text)
        if not _CLAIMS_ALLOWED_FALSE_RE.search(cleaned):
            errors.append(f"{html_label}: missing required gate 'claims_allowed: false'")
        if not _PRODUCTION_AUTH_FALSE_RE.search(cleaned):
            errors.append(f"{html_label}: missing required gate 'production_authorized: false'")
        errors.extend(validate_plain_direct_prose(cleaned, html_label))
        html_blocks = _extract_html_prose_blocks(html_text)
        errors.extend(
            _validate_max_sentence_words(html_blocks, html_label, MAX_PROSE_SENTENCE_WORDS)
        )

    return errors


def validate_startup_patent_survey(repo_root: Path) -> list[str]:
    """Validate research/STARTUP-LANDSCAPE-AND-PATENT-WHITESPACE-SURVEY.md."""
    survey_path = repo_root / STARTUP_PATENT_SURVEY_REL
    if not survey_path.is_file():
        return [f"{survey_path}: startup & patent white-space survey Markdown file does not exist"]

    text = survey_path.read_text(encoding="utf-8")
    label = str(survey_path)
    errors: list[str] = []

    if not _PATENT_WHITESPACE_RE.search(text):
        errors.append(f"{label}: missing required patent white-space reference")

    errors.extend(_validate_planes_and_gates(text, label))
    errors.extend(validate_plain_direct_prose(text, label))
    prose_blocks = _extract_markdown_prose_paragraphs(text)
    errors.extend(
        _validate_max_sentence_words(prose_blocks, label, MAX_PROSE_SENTENCE_WORDS)
    )
    return errors


def validate_ecosystem_deck(repo_root: Path) -> list[str]:
    """Validate slides/ECOSYSTEM-LANDSCAPE-DECK.md and slides/ecosystem-landscape-deck.html."""
    slides_dir = repo_root / "slides"
    illustrations_dir = repo_root / "research" / "assets" / "illustrations"
    md_path = slides_dir / ECOSYSTEM_DECK_MD_NAME
    html_path = slides_dir / ECOSYSTEM_DECK_HTML_NAME
    errors: list[str] = []

    for filename in ECOSYSTEM_ILLUSTRATIONS:
        img_path = illustrations_dir / filename
        if not img_path.is_file():
            errors.append(f"{img_path}: missing required ecosystem illustration '{filename}'")
            continue
        size = img_path.stat().st_size
        if size <= MIN_ILLUSTRATION_BYTES:
            errors.append(
                f"{img_path}: illustration size {size} bytes must be > {MIN_ILLUSTRATION_BYTES} bytes"
            )
        with img_path.open("rb") as fh:
            header = fh.read(3)
        if header != JPEG_MAGIC_BYTES:
            errors.append(
                f"{img_path}: invalid JPEG magic bytes {header!r} (expected {JPEG_MAGIC_BYTES!r})"
            )

    if not md_path.is_file():
        errors.append(f"{md_path}: ecosystem landscape deck Markdown file does not exist")
    else:
        md_text = md_path.read_text(encoding="utf-8")
        md_label = str(md_path)
        if not _CLAIMS_ALLOWED_FALSE_RE.search(md_text):
            errors.append(f"{md_label}: missing required gate 'claims_allowed: false'")
        if not _PRODUCTION_AUTH_FALSE_RE.search(md_text):
            errors.append(f"{md_label}: missing required gate 'production_authorized: false'")
        errors.extend(validate_plain_direct_prose(md_text, md_label))
        md_blocks = _extract_markdown_prose_paragraphs(md_text)
        errors.extend(
            _validate_max_sentence_words(md_blocks, md_label, MAX_PROSE_SENTENCE_WORDS)
        )

    if not html_path.is_file():
        errors.append(f"{html_path}: ecosystem landscape deck HTML file does not exist")
    else:
        html_text = html_path.read_text(encoding="utf-8")
        html_label = str(html_path)
        if not _HTML5_DOCTYPE_RE.match(html_text):
            errors.append(f"{html_label}: missing valid HTML5 <!DOCTYPE html> declaration")
        slide_count = _count_investor_slides(html_text)
        if slide_count != EXPECTED_ECOSYSTEM_DECK_SLIDES:
            errors.append(
                f"{html_label}: must contain exactly {EXPECTED_ECOSYSTEM_DECK_SLIDES} slides (found {slide_count})"
            )
        svg_count = len(_SVG_TAG_RE.findall(html_text))
        if svg_count < MIN_ECOSYSTEM_DECK_SVGS:
            errors.append(
                f"{html_label}: must contain at least {MIN_ECOSYSTEM_DECK_SVGS} <svg> elements (found {svg_count})"
            )
        for rel_src in _ILLUSTRATION_SRC_RE.findall(html_text):
            clean_src = rel_src.split("?", 1)[0].split("#", 1)[0]
            rel_name = clean_src[len(ILLUSTRATION_REL_PREFIX) :]
            candidate = illustrations_dir / rel_name
            if not rel_name or ".." in Path(rel_name).parts or not candidate.is_file():
                errors.append(
                    f"{html_label}: illustration src '{rel_src}' does not resolve to an existing file in {illustrations_dir}"
                )
        for expected_name in ECOSYSTEM_ILLUSTRATIONS:
            expected_ref = f"{ILLUSTRATION_REL_PREFIX}{expected_name}"
            if expected_ref not in html_text:
                errors.append(
                    f"{html_label}: missing required ecosystem illustration reference '{expected_ref}'"
                )
        cleaned = _strip_html_style_and_script(html_text)
        if not _CLAIMS_ALLOWED_FALSE_RE.search(cleaned):
            errors.append(f"{html_label}: missing required gate 'claims_allowed: false'")
        if not _PRODUCTION_AUTH_FALSE_RE.search(cleaned):
            errors.append(f"{html_label}: missing required gate 'production_authorized: false'")
        errors.extend(validate_plain_direct_prose(cleaned, html_label))
        html_blocks = _extract_html_prose_blocks(html_text)
        errors.extend(
            _validate_max_sentence_words(html_blocks, html_label, MAX_PROSE_SENTENCE_WORDS)
        )

    return errors


def validate_all(repo_root: Path = REPO_ROOT) -> dict[str, Any]:
    """Validate illustrations, whitepaper, conference slides, plain guides, Guide deck, future atlas, investor deck, startup survey, and ecosystem deck."""
    illustrations_dir = repo_root / "research" / "assets" / "illustrations"
    whitepaper_dir = repo_root / "whitepaper"
    slides_dir = repo_root / "slides"

    illustration_errors = validate_illustrations(illustrations_dir)
    whitepaper_report = validate_whitepaper(whitepaper_dir, illustrations_dir)
    slides_report = validate_slides(slides_dir, illustrations_dir)
    plain_guides_errors = validate_plain_guides(repo_root)
    guide_deck_errors = validate_guide_deck(repo_root)
    future_atlas_errors = validate_future_atlas(repo_root)
    investor_deck_errors = validate_investor_deck(repo_root)
    startup_patent_survey_errors = validate_startup_patent_survey(repo_root)
    ecosystem_deck_errors = validate_ecosystem_deck(repo_root)

    errors = (
        illustration_errors
        + whitepaper_report["errors"]
        + slides_report["errors"]
        + plain_guides_errors
        + guide_deck_errors
        + future_atlas_errors
        + investor_deck_errors
        + startup_patent_survey_errors
        + ecosystem_deck_errors
    )

    return {
        "ok": len(errors) == 0,
        "error_count": len(errors),
        "errors": errors,
        "illustrations": {
            "ok": len(illustration_errors) == 0,
            "dir": str(illustrations_dir),
            "expected_count": len(EXPECTED_ILLUSTRATIONS),
            "error_count": len(illustration_errors),
            "errors": illustration_errors,
        },
        "whitepaper": whitepaper_report,
        "slides": slides_report,
        "plain_guides": {
            "ok": len(plain_guides_errors) == 0,
            "dir": str(repo_root / "research" / "plain-guides"),
            "error_count": len(plain_guides_errors),
            "errors": plain_guides_errors,
        },
        "guide_deck": {
            "ok": len(guide_deck_errors) == 0,
            "path": str(repo_root / "site" / "guide" / "deck.html"),
            "error_count": len(guide_deck_errors),
            "errors": guide_deck_errors,
        },
        "future_atlas": {
            "ok": len(future_atlas_errors) == 0,
            "path": str(repo_root / FUTURE_ATLAS_REL),
            "error_count": len(future_atlas_errors),
            "errors": future_atlas_errors,
        },
        "investor_deck": {
            "ok": len(investor_deck_errors) == 0,
            "md_path": str(slides_dir / INVESTOR_DECK_MD_NAME),
            "html_path": str(slides_dir / INVESTOR_DECK_HTML_NAME),
            "error_count": len(investor_deck_errors),
            "errors": investor_deck_errors,
        },
        "startup_patent_survey": {
            "ok": len(startup_patent_survey_errors) == 0,
            "path": str(repo_root / STARTUP_PATENT_SURVEY_REL),
            "error_count": len(startup_patent_survey_errors),
            "errors": startup_patent_survey_errors,
        },
        "ecosystem_deck": {
            "ok": len(ecosystem_deck_errors) == 0,
            "md_path": str(slides_dir / ECOSYSTEM_DECK_MD_NAME),
            "html_path": str(slides_dir / ECOSYSTEM_DECK_HTML_NAME),
            "error_count": len(ecosystem_deck_errors),
            "errors": ecosystem_deck_errors,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate EE290 Scalable AI illustrations, whitepaper, conference slides, plain guides, and Guide deck."
    )
    parser.add_argument(
        "--repo-root",
        type=Path,
        default=REPO_ROOT,
        help="Repository root path (defaults to parent of scripts/).",
    )
    args = parser.parse_args(argv)
    report = validate_all(args.repo_root.resolve())
    print(json.dumps(report, indent=2))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
