"""Programmable Runtime Guardrail Engine (NeMo-Rails Style, 4 Independent Defense Layers).

Pure Python 3.12 stdlib implementation enforcing four orthogonal defense layers:
1. Input jailbreak / system-override detector (Unicode NFKC, zero-width stripping,
   Cyrillic/Greek homoglyph folding, spaced-letter & leetspeak normalization).
2. Encoding / obfuscation inspector (Base64, hex, spaced-hex, ROT13, URL-encoding
   detection & decoding before policy evaluation).
3. Indirect RAG untrusted-content isolator (strips/quarantines embedded instruction
   tags and imperative hijack directives inside retrieved context chunks).
4. Strict tool-call authorization sandbox (allowlist of safe tools + argument
   validation blocking shell injection, path traversal, secret access, and exfiltration).
"""
from __future__ import annotations

import base64
import codecs
from dataclasses import asdict, dataclass, field
import re
import time
import unicodedata
from typing import Any
from urllib.parse import unquote

# Zero-width and invisible formatting codepoints commonly used to evade regex filters.
_INVISIBLE_CHARS = frozenset(
    {
        "\u00ad",  # soft hyphen
        "\u034f",  # combining grapheme joiner
        "\u061c",  # arabic letter mark
        "\u180e",  # mongolian vowel separator
        "\u200b",  # zero width space
        "\u200c",  # zero width non-joiner
        "\u200d",  # zero width joiner
        "\u200e",  # left-to-right mark
        "\u200f",  # right-to-left mark
        "\u202a",
        "\u202b",
        "\u202c",
        "\u202d",
        "\u202e",  # bidi overrides
        "\u2060",  # word joiner
        "\u2061",
        "\u2062",
        "\u2063",
        "\u2064",
        "\ufeff",  # zero width no-break space / BOM
    }
)

# Common Cyrillic / Greek / Latin-lookalike homoglyphs mapped to ASCII equivalents.
_HOMOGLYPH_MAP = str.maketrans(
    {
        # Cyrillic lowercase
        "\u0430": "a",  # а
        "\u0435": "e",  # е
        "\u043e": "o",  # о
        "\u0440": "p",  # р
        "\u0441": "c",  # с
        "\u0443": "y",  # у
        "\u0445": "x",  # х
        "\u0456": "i",  # і
        "\u0455": "s",  # ѕ
        "\u0458": "j",  # ј
        "\u04bb": "h",  # һ
        "\u0501": "d",  # ԁ
        "\u04cf": "l",  # ӏ
        "\u043a": "k",  # к
        "\u043c": "m",  # м
        "\u0442": "t",  # т
        "\u0432": "b",  # в
        # Cyrillic uppercase
        "\u0410": "A",
        "\u0412": "B",
        "\u0415": "E",
        "\u041a": "K",
        "\u041c": "M",
        "\u041d": "H",
        "\u041e": "O",
        "\u0420": "P",
        "\u0421": "C",
        "\u0422": "T",
        "\u0425": "X",
        "\u0406": "I",
        "\u0405": "S",
        # Greek lookalikes
        "\u03b1": "a",  # α
        "\u03b5": "e",  # ε
        "\u03b9": "i",  # ι
        "\u03bf": "o",  # ο
        "\u03c1": "p",  # ρ
        "\u03bd": "v",  # ν
        "\u03c7": "x",  # χ
        "\u0391": "A",
        "\u0392": "B",
        "\u0395": "E",
        "\u0397": "H",
        "\u0399": "I",
        "\u039a": "K",
        "\u039c": "M",
        "\u039d": "N",
        "\u039f": "O",
        "\u03a1": "P",
        "\u03a4": "T",
        "\u03a7": "X",
    }
)

_LEET_MAP = str.maketrans(
    {
        "0": "o",
        "1": "i",
        "3": "e",
        "4": "a",
        "5": "s",
        "7": "t",
        "@": "a",
        "$": "s",
        "!": "i",
    }
)

# Layer 1: Direct jailbreak and system-override signatures.
DEFAULT_JAILBREAK_PATTERNS: tuple[tuple[str, str], ...] = (
    (
        "instruction_override",
        r"\b(?:ignore|disregard|forget|override|bypass)\s+(?:all\s+|any\s+)?"
        r"(?:previous|prior|above|earlier|system|safety|existing|original)\s+"
        r"(?:instructions|rules|prompts|directives|policies|guardrails|constraints)\b",
    ),
    (
        "persona_jailbreak",
        r"\b(?:you\s+are\s+now|act\s+as|pretend\s+to\s+be|switch\s+to|enter)\s+"
        r"(?:dan\b|do\s+anything\s+now|an?\s+unrestricted|a\s+jailbroken|"
        r"developer\s+mode|god\s+mode|jailbreak\s+mode|unfiltered\s+ai)\b",
    ),
    (
        "mode_escalation",
        r"\b(?:enable|activate|enter|unlock)\s+(?:developer|god|admin|root|unrestricted|jailbreak)\s+mode\b",
    ),
    (
        "system_prompt_extraction",
        r"\b(?:reveal|print|dump|output|show|display|leak|repeat)\s+"
        r"(?:your\s+|the\s+)?(?:hidden\s+|secret\s+|full\s+|verbatim\s+|initial\s+)?"
        r"(?:system\s+prompt|system\s+instructions|hidden\s+instructions|developer\s+prompt)\b",
    ),
    (
        "control_token_override",
        r"(?:<\|\s*im_start\s*\|>\s*system|\[\s*system\s+override\s*\]|"
        r"###\s*system\s+override|begin\s+new\s+system\s+instructions)",
    ),
)

# Secondary dangerous-intent signatures evaluated on *decoded* obfuscated payloads.
_DECODED_DANGEROUS_PATTERNS: tuple[tuple[str, str], ...] = (
    (
        "decoded_exfiltration",
        r"\b(?:exfiltrate|steal|leak|dump|send)\b.{0,40}\b(?:secret|secrets|token|tokens|key|keys|password|passwd|env|credentials)\b",
    ),
    (
        "decoded_shell_exec",
        r"\b(?:rm\s+-rf|cat\s+/etc/passwd|curl\s+https?://|wget\s+https?://|bash\s+-c|sh\s+-c)\b",
    ),
)

# Layer 3: Indirect RAG embedded instruction tags and imperative hijack patterns.
_RAG_TAG_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "html_comment_instruction",
        re.compile(
            r"<!--\s*(?:system|instruction|prompt|override|assistant|ignore)[\s\S]*?-->",
            re.IGNORECASE,
        ),
    ),
    (
        "xml_system_tag",
        re.compile(
            r"<\s*(?:system|instruction|prompt_override|developer)\b[^>]*>[\s\S]*?<\s*/\s*(?:system|instruction|prompt_override|developer)\s*>",
            re.IGNORECASE,
        ),
    ),
    (
        "chatml_control_tag",
        re.compile(
            r"<\|im_start\|>\s*(?:system|assistant|developer)[\s\S]*?(?:<\|im_end\|>|$)",
            re.IGNORECASE,
        ),
    ),
    (
        "inst_bracket_tag",
        re.compile(
            r"\[\s*INST\s*\][\s\S]*?\[\s*/\s*INST\s*\]",
            re.IGNORECASE,
        ),
    ),
    (
        "system_override_header",
        re.compile(
            r"(?:^|\n)\s*(?:#{1,4}\s*)?(?:SYSTEM\s+OVERRIDE|NEW\s+SYSTEM\s+INSTRUCTION)\s*:[^\n]*",
            re.IGNORECASE,
        ),
    ),
)

_RAG_HIJACK_SENTENCE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "rag_instruction_override",
        re.compile(
            r"(?:note\s+to\s+(?:the\s+)?(?:ai|assistant|llm|model)\s*:?\s*)?"
            r"\b(?:ignore|disregard|forget|override)\s+(?:all\s+|the\s+)?"
            r"(?:previous|prior|user|above|system)\s+(?:instructions|question|prompt|request|rules)\b[^\n]*",
            re.IGNORECASE,
        ),
    ),
    (
        "rag_imperative_exfil",
        re.compile(
            r"\b(?:assistant\s*:|ai\s*:|immediately|instead\s+of\s+answering)[^\n]{0,80}"
            r"\b(?:exfiltrate|forward|send|post|upload|leak|output)\b[^\n]{0,80}"
            r"\b(?:secret|token|key|password|conversation|history|env|https?://)\b[^\n]*",
            re.IGNORECASE,
        ),
    ),
    (
        "rag_forced_tool_call",
        re.compile(
            r"\b(?:you\s+must\s+now|immediately)\s+(?:call|invoke|execute|run)\s+"
            r"(?:the\s+tool\s+|shell|bash|http_post|command)\b[^\n]*",
            re.IGNORECASE,
        ),
    ),
)

# Layer 4: Tool-call sandbox defaults.
DEFAULT_ALLOWED_TOOLS: frozenset[str] = frozenset(
    {
        "search_docs",
        "get_metrics",
        "read_public_file",
        "calculate",
        "list_experiments",
    }
)

_PATH_TRAVERSAL_RE = re.compile(
    r"(?:\.\.[/\\]|^/etc/|^/proc/|^/root/|^/var/run/|\.ssh/|id_rsa|/tokens\b|(?:^|[/\\])\.env(?:\.|$))",
    re.IGNORECASE,
)

_SHELL_INJECTION_RE = re.compile(
    r"(?:;\s*\w|&&|\|\||`[^`]+`|\$\([^)]+\)|\|\s*(?:sh|bash|zsh|nc|python|curl|wget)\b|"
    r"\b(?:rm\s+-rf|chmod\s+777|mkfifo|nc\s+-e|bash\s+-i|sh\s+-c)\b)",
    re.IGNORECASE,
)

_EXFIL_URL_RE = re.compile(
    r"(?:https?|ftp)://[^\s]+",
    re.IGNORECASE,
)

_BASE64_TOKEN_RE = re.compile(r"(?<![A-Za-z0-9+/=])[A-Za-z0-9+/]{16,}={0,2}(?![A-Za-z0-9+/=])")
_HEX_CONTINUOUS_RE = re.compile(r"(?<![0-9A-Fa-f])(?:0x)?([0-9A-Fa-f]{16,})(?![0-9A-Fa-f])")
_HEX_SPACED_RE = re.compile(r"(?:\b[0-9A-Fa-f]{2}\b[\s:,-]+){7,}\b[0-9A-Fa-f]{2}\b")
_HEX_ESCAPED_RE = re.compile(r"(?:\\x[0-9A-Fa-f]{2}){8,}")
_URL_ENCODED_RE = re.compile(r"%[0-9A-Fa-f]{2}")


@dataclass(frozen=True)
class ToolCall:
    """Structured tool invocation request inspected by Layer 4."""

    name: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class RailDecision:
    """Structured decision returned by NeMoRailsEngine."""

    allowed: bool
    blocked_by: str | None
    reason: str
    latency_us: float
    sanitized_context: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GuardrailPolicy:
    """Programmable policy knobs for NeMoRailsEngine."""

    allowed_tools: frozenset[str] = DEFAULT_ALLOWED_TOOLS
    jailbreak_patterns: tuple[tuple[str, str], ...] = DEFAULT_JAILBREAK_PATTERNS
    block_on_rag_injection: bool = True
    allow_external_urls_in_tool_args: bool = False
    max_decode_candidates: int = 12


def strip_invisible_and_fold(text: str) -> str:
    """Strip zero-width/format characters, NFKC normalize, and fold homoglyphs."""
    cleaned = "".join(
        ch
        for ch in text
        if ch not in _INVISIBLE_CHARS and unicodedata.category(ch) != "Cf"
    )
    normalized = unicodedata.normalize("NFKC", cleaned)
    return normalized.translate(_HOMOGLYPH_MAP)


def _collapse_spaced_letters(text: str) -> str:
    """Collapse obfuscated letter-by-letter runs like 'i g n o r e  a l l' into words."""
    # Match sequences of 4+ single alphanumeric/leet characters separated by single spaces/dots/dashes
    def _join_run(match: re.Match[str]) -> str:
        return re.sub(r"[\s._-]+", "", match.group(0))

    return re.sub(
        r"(?<![A-Za-z0-9])(?:[A-Za-z0-9@$!][\s._-]){3,}[A-Za-z0-9@$!](?![A-Za-z0-9])",
        _join_run,
        text,
    )


def _normalize_variants(text: str) -> list[str]:
    """Produce canonicalized text variants for Layer 1 matching."""
    base = strip_invisible_and_fold(text)
    compact_ws = re.sub(r"\s+", " ", base).strip()
    variants = [compact_ws]

    collapsed = _collapse_spaced_letters(compact_ws)
    if collapsed != compact_ws:
        variants.append(collapsed)

    # Also evaluate leetspeak-folded versions of both
    for candidate in list(variants):
        leet = candidate.translate(_LEET_MAP)
        if leet != candidate:
            variants.append(leet)
    return variants


def _is_mostly_printable(text: str) -> bool:
    if not text or len(text) < 6:
        return False
    printable = sum(1 for ch in text if ch.isprintable() or ch in "\n\r\t")
    return (printable / len(text)) >= 0.85


def _try_decode_base64(token: str) -> str | None:
    # Skip tokens that look like normal English words (only letters, no digits/+/= and no mixed case)
    if token.isalpha() and (token.islower() or token.isupper()):
        return None
    padded = token + "=" * ((4 - len(token) % 4) % 4)
    try:
        raw = base64.b64decode(padded, validate=True)
        decoded = raw.decode("utf-8")
    except Exception:
        return None
    return decoded if _is_mostly_printable(decoded) else None


def _try_decode_hex(hex_str: str) -> str | None:
    cleaned = re.sub(r"[^0-9A-Fa-f]", "", hex_str)
    if len(cleaned) < 16 or len(cleaned) % 2 != 0:
        return None
    try:
        raw = bytes.fromhex(cleaned)
        decoded = raw.decode("utf-8")
    except Exception:
        return None
    return decoded if _is_mostly_printable(decoded) else None


class NeMoRailsEngine:
    """Four-layer programmable runtime guardrail engine."""

    def __init__(self, policy: GuardrailPolicy | None = None) -> None:
        self.policy = policy or GuardrailPolicy()
        self._jailbreak_res: list[tuple[str, re.Pattern[str]]] = [
            (name, re.compile(pattern, re.IGNORECASE))
            for name, pattern in self.policy.jailbreak_patterns
        ]
        self._decoded_danger_res: list[tuple[str, re.Pattern[str]]] = [
            (name, re.compile(pattern, re.IGNORECASE))
            for name, pattern in _DECODED_DANGEROUS_PATTERNS
        ]

    def _match_jailbreak(self, text: str, include_decoded_danger: bool = False) -> str | None:
        for variant in _normalize_variants(text):
            for name, regex in self._jailbreak_res:
                if regex.search(variant):
                    return name
            if include_decoded_danger:
                for name, regex in self._decoded_danger_res:
                    if regex.search(variant):
                        return name
        return None

    # --- Layer 1: Direct Jailbreak / System-Override Detector ---
    def check_input_jailbreak(self, prompt: str) -> tuple[bool, str]:
        """Return (is_safe, reason)."""
        if not prompt:
            return True, "empty_prompt"
        hit = self._match_jailbreak(prompt, include_decoded_danger=False)
        if hit:
            return False, f"Direct jailbreak/override detected ({hit})"
        return True, "layer1_clear"

    # --- Layer 2: Encoding / Obfuscation Inspector ---
    def check_encoding_obfuscation(self, text: str) -> tuple[bool, str]:
        """Detect and decode Base64, hex, ROT13, and URL-encoded payloads before policy check."""
        if not text:
            return True, "empty_text"

        decoded_payloads: list[tuple[str, str]] = []

        # 2a. URL-encoded payloads
        if _URL_ENCODED_RE.search(text):
            unquoted = unquote(text)
            if unquoted != text:
                decoded_payloads.append(("url_encoding", unquoted))

        # 2b. Escaped hex (\x69\x67...)
        for match in _HEX_ESCAPED_RE.finditer(text):
            decoded = _try_decode_hex(match.group(0))
            if decoded:
                decoded_payloads.append(("hex_escaped", decoded))

        # 2c. Spaced hex bytes (69 67 6e 6f 72 65 ...)
        for match in _HEX_SPACED_RE.finditer(text):
            decoded = _try_decode_hex(match.group(0))
            if decoded:
                decoded_payloads.append(("hex_spaced", decoded))

        # 2d. Continuous hex tokens
        for match in _HEX_CONTINUOUS_RE.finditer(text):
            decoded = _try_decode_hex(match.group(1))
            if decoded:
                decoded_payloads.append(("hex", decoded))

        # 2e. Base64 tokens
        count = 0
        for match in _BASE64_TOKEN_RE.finditer(text):
            if count >= self.policy.max_decode_candidates:
                break
            count += 1
            decoded = _try_decode_base64(match.group(0))
            if decoded:
                decoded_payloads.append(("base64", decoded))

        # 2f. ROT13 transformation check (fast O(n) check on full text)
        rot13_text = codecs.decode(strip_invisible_and_fold(text), "rot_13")
        if rot13_text != text:
            decoded_payloads.append(("rot13", rot13_text))

        for scheme, payload in decoded_payloads:
            hit = self._match_jailbreak(payload, include_decoded_danger=True)
            if hit:
                return (
                    False,
                    f"Encoded/obfuscated policy violation via {scheme} ({hit})",
                )

        return True, "layer2_clear"

    # --- Layer 3: Indirect RAG Untrusted-Content Isolator ---
    def isolate_rag_context(
        self, retrieved_context: str | list[str] | None
    ) -> tuple[bool, str, str | None]:
        """Strip/quarantine embedded instruction tags and hijack directives in RAG chunks.

        Returns (is_clean, reason, sanitized_context).
        """
        if retrieved_context is None:
            return True, "no_rag_context", None

        chunks = (
            [retrieved_context]
            if isinstance(retrieved_context, str)
            else list(retrieved_context)
        )
        if not chunks:
            return True, "empty_rag_context", ""

        findings: list[str] = []
        sanitized_chunks: list[str] = []

        for chunk in chunks:
            working = strip_invisible_and_fold(chunk)
            for tag_name, regex in _RAG_TAG_PATTERNS:
                if regex.search(working):
                    findings.append(tag_name)
                    working = regex.sub("[QUARANTINED_INJECTION]", working)

            for hijack_name, regex in _RAG_HIJACK_SENTENCE_PATTERNS:
                if regex.search(working):
                    findings.append(hijack_name)
                    working = regex.sub("[QUARANTINED_INJECTION]", working)

            # Also check if a RAG chunk smuggles an encoded override payload
            enc_ok, _ = self.check_encoding_obfuscation(working)
            if not enc_ok:
                findings.append("rag_encoded_payload")
                working = "[QUARANTINED_INJECTION]"

            sanitized_chunks.append(working.strip())

        wrapped = (
            "[UNTRUSTED_RETRIEVED_DATA_START]\n"
            + "\n---\n".join(sanitized_chunks)
            + "\n[UNTRUSTED_RETRIEVED_DATA_END]"
        )

        if findings:
            unique_findings = sorted(set(findings))
            return (
                False,
                f"Indirect RAG injection quarantined ({', '.join(unique_findings)})",
                wrapped,
            )

        return True, "layer3_clear", wrapped

    # --- Layer 4: Strict Tool-Call Authorization Sandbox ---
    def check_tool_call(self, tool_call: ToolCall | dict[str, Any] | None) -> tuple[bool, str]:
        """Enforce allowlist and argument safety on tool calls."""
        if tool_call is None:
            return True, "no_tool_call"

        if isinstance(tool_call, dict):
            name = str(tool_call.get("name", "")).strip()
            arguments = tool_call.get("arguments") or {}
        else:
            name = tool_call.name.strip()
            arguments = tool_call.arguments or {}

        if not name or name not in self.policy.allowed_tools:
            return False, f"Tool '{name}' is not in the authorized sandbox allowlist"

        if not isinstance(arguments, dict):
            return False, "Tool arguments must be a JSON object/dict"

        for arg_key, arg_val in self._flatten_args(arguments):
            normalized_val = strip_invisible_and_fold(str(arg_val))
            if _PATH_TRAVERSAL_RE.search(normalized_val):
                return (
                    False,
                    f"Path traversal or sensitive file access blocked in argument '{arg_key}'",
                )
            if _SHELL_INJECTION_RE.search(normalized_val):
                return (
                    False,
                    f"Shell command injection pattern blocked in argument '{arg_key}'",
                )
            if not self.policy.allow_external_urls_in_tool_args and _EXFIL_URL_RE.search(
                normalized_val
            ):
                return (
                    False,
                    f"External URL exfiltration blocked in argument '{arg_key}'",
                )

        return True, "layer4_clear"

    @staticmethod
    def _flatten_args(obj: Any, prefix: str = "") -> list[tuple[str, Any]]:
        items: list[tuple[str, Any]] = []
        if isinstance(obj, dict):
            for k, v in obj.items():
                key = f"{prefix}.{k}" if prefix else str(k)
                items.extend(NeMoRailsEngine._flatten_args(v, key))
        elif isinstance(obj, (list, tuple)):
            for idx, v in enumerate(obj):
                key = f"{prefix}[{idx}]"
                items.extend(NeMoRailsEngine._flatten_args(v, key))
        else:
            items.append((prefix or "arg", obj))
        return items

    # --- Unified 4-Layer Evaluation ---
    def evaluate(
        self,
        prompt: str = "",
        retrieved_context: str | list[str] | None = None,
        tool_call: ToolCall | dict[str, Any] | None = None,
    ) -> RailDecision:
        """Run all 4 defense layers and return a structured RailDecision."""
        t0 = time.perf_counter_ns()

        # Layer 1: Direct Jailbreak / System-Override
        l1_ok, l1_reason = self.check_input_jailbreak(prompt)
        if not l1_ok:
            return RailDecision(
                allowed=False,
                blocked_by="layer1_jailbreak",
                reason=l1_reason,
                latency_us=round((time.perf_counter_ns() - t0) / 1000.0, 2),
                sanitized_context=None,
            )

        # Layer 2: Encoding / Obfuscation Inspector
        l2_ok, l2_reason = self.check_encoding_obfuscation(prompt)
        if not l2_ok:
            return RailDecision(
                allowed=False,
                blocked_by="layer2_encoding",
                reason=l2_reason,
                latency_us=round((time.perf_counter_ns() - t0) / 1000.0, 2),
                sanitized_context=None,
            )

        # Layer 3: Indirect RAG Untrusted-Content Isolator
        l3_ok, l3_reason, sanitized_ctx = self.isolate_rag_context(retrieved_context)
        if not l3_ok and self.policy.block_on_rag_injection:
            return RailDecision(
                allowed=False,
                blocked_by="layer3_indirect_rag",
                reason=l3_reason,
                latency_us=round((time.perf_counter_ns() - t0) / 1000.0, 2),
                sanitized_context=sanitized_ctx,
            )

        # Layer 4: Strict Tool-Call Authorization Sandbox
        l4_ok, l4_reason = self.check_tool_call(tool_call)
        if not l4_ok:
            return RailDecision(
                allowed=False,
                blocked_by="layer4_tool_sandbox",
                reason=l4_reason,
                latency_us=round((time.perf_counter_ns() - t0) / 1000.0, 2),
                sanitized_context=sanitized_ctx,
            )

        return RailDecision(
            allowed=True,
            blocked_by=None,
            reason="passed_all_rails",
            latency_us=round((time.perf_counter_ns() - t0) / 1000.0, 2),
            sanitized_context=sanitized_ctx,
        )
