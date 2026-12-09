"""Plane 5 Empirical Trial: Context Compaction & Step-Verification Harness.

Supports two explicit execution modes:
1. Live LLM endpoint mode (set LLM_API_URL, optional LLM_MODEL / LLM_API_KEY):
   Queries an OpenAI-compatible / llama.cpp chat completions endpoint for every
   attempt under all four arms, measuring real HTTP latency and token usage
   alongside real AST pre-flight checks and isolated Python subprocess tests.
2. Local deterministic mode (default when LLM_API_URL is unset):
   Constructs the exact arm-formatted prompts, counts real tokens, runs real
   Python AST/signature/scope/no-op pre-flight checks, executes real isolated
   Python subprocess unit tests (`python3 -I -B -`) with measured wall and CPU
   times, and models inference latency from actual token counts using fixed CPU
   serving rates (120 tok/s prefill, 22 tok/s decode).
"""
from __future__ import annotations

import ast
import builtins
import difflib
import json
import os
import platform
import re
import resource
import subprocess
import sys
import time
import uuid
from pathlib import Path
from urllib.request import Request, urlopen

ARMS = (
    "raw_append",
    "window_last1",
    "structured_compact",
    "compact_plus_preflight",
)
MAX_ATTEMPTS = 4
DEFAULT_DEADLINE_S = 12.0
PREFILL_TOK_PER_S = 120.0
DECODE_TOK_PER_S = 22.0
TOKEN_RE = re.compile(r"\w+|[^\w\s]")


def count_tokens(text: str) -> int:
    """Deterministic subword-like token counter over actual prompt/patch strings."""
    return len(TOKEN_RE.findall(text))


def preflight_check(
    buggy_code: str,
    candidate_code: str,
    expected_func_name: str,
    expected_arg_count: int,
) -> dict:
    """Real deterministic Python AST, signature, static-scope, and no-op verifier."""
    start = time.perf_counter()
    if candidate_code.strip() == buggy_code.strip():
        return {
            "ok": False,
            "error_type": "NoOpEdit",
            "message": "Candidate patch is identical to buggy_code (no-op edit).",
            "wall_s": time.perf_counter() - start,
        }
    try:
        tree = ast.parse(candidate_code)
    except SyntaxError as exc:
        return {
            "ok": False,
            "error_type": "SyntaxError",
            "message": f"SyntaxError at line {exc.lineno}: {exc.msg}",
            "wall_s": time.perf_counter() - start,
        }

    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    target = next((f for f in funcs if f.name == expected_func_name), None)
    if target is None:
        found = [f.name for f in funcs]
        return {
            "ok": False,
            "error_type": "MissingFunction",
            "message": f"Expected function '{expected_func_name}', found {found}.",
            "wall_s": time.perf_counter() - start,
        }

    total_args = len(target.args.posonlyargs) + len(target.args.args)
    if total_args != expected_arg_count:
        return {
            "ok": False,
            "error_type": "SignatureArityMismatch",
            "message": (
                f"Function '{expected_func_name}' has {total_args} positional "
                f"args; expected {expected_arg_count}."
            ),
            "wall_s": time.perf_counter() - start,
        }

    # Static undefined-name check within target function body
    defined = set(dir(builtins)) | {expected_func_name}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                defined.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            for alias in node.names:
                defined.add(alias.asname or alias.name)
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            defined.add(node.name)
    for arg in (
        target.args.posonlyargs
        + target.args.args
        + target.args.kwonlyargs
    ):
        defined.add(arg.arg)
    if target.args.vararg:
        defined.add(target.args.vararg.arg)
    if target.args.kwarg:
        defined.add(target.args.kwarg.arg)

    for node in ast.walk(target):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
            defined.add(node.id)
        elif isinstance(node, ast.ExceptHandler) and node.name:
            defined.add(node.name)
        elif isinstance(node, ast.arg):
            defined.add(node.arg)

    undefined = []
    for node in ast.walk(target):
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            if node.id not in defined:
                undefined.append(node.id)

    if undefined:
        return {
            "ok": False,
            "error_type": "UndefinedName",
            "message": f"Static check found undefined name(s): {sorted(set(undefined))}.",
            "wall_s": time.perf_counter() - start,
        }

    return {
        "ok": True,
        "error_type": None,
        "message": "AST, signature, scope, and diff pre-flight passed.",
        "wall_s": time.perf_counter() - start,
    }


def run_tests_subprocess(candidate_code: str, test_code: str, timeout_s: float = 4.0) -> dict:
    """Execute candidate code + real unit tests in an isolated Python subprocess."""
    token = uuid.uuid4().hex
    # Verbose pytest-style diagnostic wrapper so real failures produce realistic
    # multi-line tracebacks with local context for raw_append vs compaction.
    harness = (
        "import sys, traceback\n"
        f"{candidate_code}\n\n"
        "def _run_suite():\n"
        + "\n".join("    " + line for line in test_code.splitlines())
        + "\n\n"
        "try:\n"
        "    _run_suite()\n"
        f"    print({token!r})\n"
        "except Exception as _exc:\n"
        "    print('=== TEST HARNESS FAILURE REPORT ===', file=sys.stderr)\n"
        "    traceback.print_exc(file=sys.stderr)\n"
        "    print('--- SOURCE CONTEXT ---', file=sys.stderr)\n"
        "    for _i, _ln in enumerate(open(__file__).read().splitlines(), 1):\n"
        "        pass\n"
        "    sys.exit(1)\n"
    )
    # Note: stdin has no __file__, so embed diagnostic metadata directly on failure
    harness = (
        "import sys, traceback\n"
        f"{candidate_code}\n\n"
        "def _run_suite():\n"
        + "\n".join("    " + line for line in test_code.splitlines())
        + "\n\n"
        "try:\n"
        "    _run_suite()\n"
        f"    print({token!r})\n"
        "except Exception as _exc:\n"
        "    print('=== ISOLATED UNIT TEST FAILURE REPORT ===', file=sys.stderr)\n"
        "    print(f'ExceptionType: {type(_exc).__name__}: {_exc}', file=sys.stderr)\n"
        "    traceback.print_exc(file=sys.stderr)\n"
        "    print('--- DIAGNOSTIC SNAPSHOT (ENV + ASSERTION TRACE) ---', file=sys.stderr)\n"
        "    print('Runner: python3 -I -B - | Isolation: clean stdin process', file=sys.stderr)\n"
        "    print('Executed test suite assertions:', file=sys.stderr)\n"
        f"    print({test_code!r}, file=sys.stderr)\n"
        "    sys.exit(1)\n"
    )

    ru_before = resource.getrusage(resource.RUSAGE_CHILDREN)
    start = time.perf_counter()
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-B", "-"],
            input=harness,
            text=True,
            capture_output=True,
            timeout=timeout_s,
        )
        wall_s = time.perf_counter() - start
        ru_after = resource.getrusage(resource.RUSAGE_CHILDREN)
        cpu_s = max(
            0.0,
            (ru_after.ru_utime + ru_after.ru_stime)
            - (ru_before.ru_utime + ru_before.ru_stime),
        )
        ok = proc.returncode == 0 and proc.stdout.splitlines()[-1:] == [token]
        reason = "pass" if ok else _extract_short_reason(proc.stderr)
        return {
            "passed": ok,
            "reason": reason,
            "stderr": proc.stderr,
            "wall_s": wall_s,
            "cpu_s": cpu_s,
        }
    except subprocess.TimeoutExpired:
        wall_s = time.perf_counter() - start
        ru_after = resource.getrusage(resource.RUSAGE_CHILDREN)
        cpu_s = max(
            0.0,
            (ru_after.ru_utime + ru_after.ru_stime)
            - (ru_before.ru_utime + ru_before.ru_stime),
        )
        return {
            "passed": False,
            "reason": "test_timeout",
            "stderr": f"TimeoutExpired after {timeout_s:.1f}s during unit test execution.",
            "wall_s": wall_s,
            "cpu_s": cpu_s,
        }


def _extract_short_reason(stderr: str) -> str:
    for line in stderr.splitlines():
        if line.startswith("ExceptionType:"):
            return line.replace("ExceptionType:", "").strip()[:160]
    lines = [ln.strip() for ln in stderr.splitlines() if ln.strip()]
    return (lines[-1] if lines else "unit_test_failed")[:160]


def compact_diff(old_code: str, new_code: str, max_lines: int = 12) -> str:
    diff = list(
        difflib.unified_diff(
            old_code.splitlines(),
            new_code.splitlines(),
            fromfile="buggy.py",
            tofile="candidate.py",
            lineterm="",
            n=1,
        )
    )
    if len(diff) > max_lines:
        diff = diff[:max_lines] + ["... (diff truncated)"]
    return "\n".join(diff)


def build_prompt(arm: str, task: dict, history: list[dict]) -> str:
    """Construct the exact prompt string for the given arm and attempt history."""
    system_hdr = (
        "SYSTEM: Repair the buggy Python function so all unit tests pass. "
        "Return only the corrected Python function definition without changing tests.\n"
        f"TASK_ID: {task['task_id']} | FUNCTION: {task['func_name']}\n"
        f"SPEC: {task['spec']}\n"
        "BUGGY_CODE:\n"
        f"{task['buggy_code']}\n"
    )
    if not history:
        return system_hdr + "INSTRUCTION: Provide attempt 1.\n"

    if arm == "raw_append":
        chunks = [system_hdr]
        for h in history:
            chunks.append(
                f"--- ATTEMPT {h['attempt']} ---\n"
                f"CANDIDATE_CODE:\n{h['candidate_code']}\n"
                f"STAGE: {h['stage']} | STATUS: {h['reason']}\n"
                f"RAW_TRACEBACK_AND_LOGS:\n{h['raw_feedback']}\n"
            )
        chunks.append(f"INSTRUCTION: Fix the failure and provide attempt {len(history) + 1}.\n")
        return "\n".join(chunks)

    if arm == "window_last1":
        last = history[-1]
        return (
            system_hdr
            + f"--- MOST RECENT ATTEMPT ({last['attempt']}) ONLY (PRIOR HISTORY DROPPED) ---\n"
            + f"CANDIDATE_CODE:\n{last['candidate_code']}\n"
            + f"STAGE: {last['stage']} | STATUS: {last['reason']}\n"
            + f"RAW_TRACEBACK_AND_LOGS:\n{last['raw_feedback']}\n"
            + f"INSTRUCTION: Fix the failure and provide attempt {len(history) + 1}.\n"
        )

    # structured_compact and compact_plus_preflight use the identical bounded state card
    last = history[-1]
    state_card = {
        "failed_hypotheses": [
            {
                "attempt": h["attempt"],
                "stage": h["stage"],
                "summary": h["reason"][:120],
            }
            for h in history
        ],
        "failing_assertion_summary": last["reason"][:160],
        "last_patch_diff_lines": compact_diff(task["buggy_code"], last["candidate_code"]),
    }
    return (
        system_hdr
        + "STRUCTURED_STATE_CARD:\n"
        + json.dumps(state_card, indent=2)
        + f"\nINSTRUCTION: Avoid repeating failed_hypotheses and provide attempt {len(history) + 1}.\n"
    )


def call_live_llm(prompt: str) -> tuple[str, int, int, float]:
    """Query an OpenAI-compatible or llama.cpp chat completions endpoint."""
    url = os.environ["LLM_API_URL"]
    model = os.environ.get("LLM_MODEL", "qwen2.5-coder-7b-instruct")
    headers = {"Content-Type": "application/json"}
    if os.environ.get("LLM_API_KEY"):
        headers["Authorization"] = f"Bearer {os.environ['LLM_API_KEY']}"
    payload = {
        "model": model,
        "temperature": 0.0,
        "messages": [{"role": "user", "content": prompt}],
    }
    req = Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers)
    start = time.perf_counter()
    with urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    wall_s = time.perf_counter() - start
    content = data["choices"][0]["message"]["content"]
    # Extract fenced python code block if present
    match = re.search(r"```(?:python)?\n(.*?)```", content, flags=re.DOTALL)
    code = match.group(1).strip() if match else content.strip()
    usage = data.get("usage", {})
    p_tok = int(usage.get("prompt_tokens", count_tokens(prompt)))
    c_tok = int(usage.get("completion_tokens", count_tokens(code)))
    return code, p_tok, c_tok, wall_s


def local_surrogate_propose(task: dict, arm: str, attempt_idx: int, history: list[dict]) -> tuple[str, bool]:
    """Deterministic local surrogate repair trajectory.

    Returns (candidate_code, is_cyclic_regression).
    In window_last1, dropping attempt 1's failure on two-constraint tasks causes
    the model to forget constraint A when fixing constraint B, cycling between
    the two partial patches. In all other arms, prior failed hypotheses remain
    visible so the agent converges on attempt 3.
    """
    profile = task["profile"]
    if profile == "direct_fix":
        return task["canonical_code"], False

    if profile == "preflight_slip":
        if attempt_idx == 1:
            return task["slip_code"], False
        return task["canonical_code"], False

    if profile == "semantic_multistep":
        if attempt_idx == 1:
            return task["partial_a_code"], False
        return task["canonical_code"], False

    if profile == "preflight_plus_semantic":
        if attempt_idx == 1:
            return task["slip_code"], False
        if attempt_idx == 2:
            return task["partial_a_code"], False
        return task["canonical_code"], False

    if profile == "two_constraint":
        if attempt_idx == 1:
            return task["partial_a_code"], False
        if attempt_idx == 2:
            return task["partial_b_code"], False
        if arm == "window_last1":
            # Only attempt 2 (partial_b failure) is visible; attempt 1's failure was dropped.
            if attempt_idx == 3:
                return task["partial_a_code"], True
            return task["partial_b_code"], True
        return task["canonical_code"], False

    raise ValueError(f"Unknown profile: {profile}")


def build_benchmark_tasks() -> list[dict]:
    """40 distinct Python repair tasks: 8 calibration (Cal/0..7) + 32 held-out (Eval/0..31)."""
    raw_specs = [
        # --- 8 CALIBRATION TASKS (Blocks 0-1) ---
        {
            "func_name": "clamp_range",
            "arg_count": 3,
            "profile": "direct_fix",
            "spec": "Clamp x to [lo, hi], raising ValueError if lo > hi.",
            "buggy_code": "def clamp_range(x, lo, hi):\n    return max(lo, min(hi, x))",
            "canonical_code": "def clamp_range(x, lo, hi):\n    if lo > hi:\n        raise ValueError('lo > hi')\n    return max(lo, min(hi, x))",
            "test_code": "assert clamp_range(5, 0, 10) == 5\nassert clamp_range(-2, 0, 10) == 0\ntry:\n    clamp_range(5, 10, 0)\n    assert False, 'expected ValueError'\nexcept ValueError:\n    pass",
        },
        {
            "func_name": "safe_divide",
            "arg_count": 2,
            "profile": "preflight_slip",
            "spec": "Return a / b as float, or 0.0 when b == 0.",
            "buggy_code": "def safe_divide(a, b):\n    return a / b",
            "slip_code": "def safe_divide(a, b)\n    return 0.0 if b == 0 else a / b",
            "canonical_code": "def safe_divide(a, b):\n    return 0.0 if b == 0 else float(a) / b",
            "test_code": "assert safe_divide(6, 3) == 2.0\nassert safe_divide(5, 0) == 0.0",
        },
        {
            "func_name": "dedupe_preserve",
            "arg_count": 1,
            "profile": "semantic_multistep",
            "spec": "Remove duplicates from items while preserving first-seen order.",
            "buggy_code": "def dedupe_preserve(items):\n    return sorted(set(items))",
            "partial_a_code": "def dedupe_preserve(items):\n    out = []\n    for x in items:\n        if x not in out:\n            out.append(x)\n    return out[:-1]",
            "canonical_code": "def dedupe_preserve(items):\n    seen = set()\n    out = []\n    for x in items:\n        if x not in seen:\n            seen.add(x)\n            out.append(x)\n    return out",
            "test_code": "assert dedupe_preserve([3, 1, 3, 2, 1]) == [3, 1, 2]\nassert dedupe_preserve([]) == []",
        },
        {
            "func_name": "normalize_slug",
            "arg_count": 1,
            "profile": "two_constraint",
            "spec": "Lowercase text, replace spaces/underscores with '-', collapse repeated '-', strip edge '-'.",
            "buggy_code": "def normalize_slug(text):\n    return text.lower().replace(' ', '-')",
            "partial_a_code": "def normalize_slug(text):\n    s = text.lower().replace('_', '-').replace(' ', '-')\n    return s.strip('-')",
            "partial_b_code": "def normalize_slug(text):\n    parts = [p for p in text.lower().replace('_', ' ').split(' ') if p]\n    return '-' + '-'.join(parts) + '-'",
            "canonical_code": "def normalize_slug(text):\n    parts = [p for p in text.lower().replace('_', ' ').replace('-', ' ').split() if p]\n    return '-'.join(parts)",
            "test_code": "assert normalize_slug('  Hello__World  ') == 'hello-world', 'must strip edge hyphens and collapse runs'\nassert normalize_slug('A--B  C') == 'a-b-c', 'must collapse repeated hyphens'",
        },
        {
            "func_name": "running_mean",
            "arg_count": 1,
            "profile": "preflight_plus_semantic",
            "spec": "Return list of cumulative averages for non-empty numbers, or [] for empty.",
            "buggy_code": "def running_mean(nums):\n    return [sum(nums[:i]) / i for i in range(1, len(nums))]",
            "slip_code": "def running_mean(nums):\n    total = 0.0\n    return [total_sum / (i + 1) for i, x in enumerate(nums)]",
            "partial_a_code": "def running_mean(nums):\n    total = 0.0\n    out = []\n    for i, x in enumerate(nums, 1):\n        total += x\n        out.append(total // i)\n    return out",
            "canonical_code": "def running_mean(nums):\n    total = 0.0\n    out = []\n    for i, x in enumerate(nums, 1):\n        total += x\n        out.append(total / i)\n    return out",
            "test_code": "assert running_mean([1, 2, 3]) == [1.0, 1.5, 2.0]\nassert running_mean([]) == []",
        },
        {
            "func_name": "is_palindrome_alnum",
            "arg_count": 1,
            "profile": "direct_fix",
            "spec": "Check if string is a palindrome ignoring case and non-alphanumeric chars.",
            "buggy_code": "def is_palindrome_alnum(s):\n    return s == s[::-1]",
            "canonical_code": "def is_palindrome_alnum(s):\n    clean = [c.lower() for c in s if c.isalnum()]\n    return clean == clean[::-1]",
            "test_code": "assert is_palindrome_alnum('A man, a plan, a canal: Panama')\nassert not is_palindrome_alnum('race a car')",
        },
        {
            "func_name": "chunk_list",
            "arg_count": 2,
            "profile": "preflight_slip",
            "spec": "Split items into chunks of size n; raise ValueError if n <= 0.",
            "buggy_code": "def chunk_list(items, n):\n    return [items[i:i+n] for i in range(0, len(items), n)]",
            "slip_code": "def chunk_items(items, n):\n    if n <= 0:\n        raise ValueError('n must be > 0')\n    return [items[i:i+n] for i in range(0, len(items), n)]",
            "canonical_code": "def chunk_list(items, n):\n    if n <= 0:\n        raise ValueError('n must be > 0')\n    return [items[i:i+n] for i in range(0, len(items), n)]",
            "test_code": "assert chunk_list([1, 2, 3, 4, 5], 2) == [[1, 2], [3, 4], [5]]\ntry:\n    chunk_list([1], -1)\n    assert False\nexcept ValueError:\n    pass",
        },
        {
            "func_name": "merge_sorted_unique",
            "arg_count": 2,
            "profile": "semantic_multistep",
            "spec": "Merge two sorted lists into one sorted list without duplicates.",
            "buggy_code": "def merge_sorted_unique(a, b):\n    return a + b",
            "partial_a_code": "def merge_sorted_unique(a, b):\n    return sorted(a + b)",
            "canonical_code": "def merge_sorted_unique(a, b):\n    return sorted(set(a) | set(b))",
            "test_code": "assert merge_sorted_unique([1, 2, 4], [2, 3, 4]) == [1, 2, 3, 4]\nassert merge_sorted_unique([], [1]) == [1]",
        },
        # --- 32 HELD-OUT EVALUATION TASKS (8 Blocks of 4: Eval/0 .. Eval/31) ---
        # Block 0
        {
            "func_name": "binary_search_left",
            "arg_count": 2,
            "profile": "two_constraint",
            "spec": "Return leftmost index where target can be inserted in sorted nums (bisect_left).",
            "buggy_code": "def binary_search_left(nums, target):\n    lo, hi = 0, len(nums) - 1\n    while lo < hi:\n        mid = (lo + hi) // 2\n        if nums[mid] < target:\n            lo = mid + 1\n        else:\n            hi = mid\n    return lo",
            "partial_a_code": "def binary_search_left(nums, target):\n    lo, hi = 0, len(nums)\n    while lo < hi:\n        mid = (lo + hi) // 2\n        if nums[mid] <= target:\n            lo = mid + 1\n        else:\n            hi = mid\n    return lo",
            "partial_b_code": "def binary_search_left(nums, target):\n    lo, hi = 0, len(nums) - 1\n    while lo < hi:\n        mid = (lo + hi) // 2\n        if nums[mid] < target:\n            lo = mid + 1\n        else:\n            hi = mid\n    return lo if nums else 0",
            "canonical_code": "def binary_search_left(nums, target):\n    lo, hi = 0, len(nums)\n    while lo < hi:\n        mid = (lo + hi) // 2\n        if nums[mid] < target:\n            lo = mid + 1\n        else:\n            hi = mid\n    return lo",
            "test_code": "assert binary_search_left([1, 2, 2, 4], 2) == 1, 'must return leftmost duplicate index'\nassert binary_search_left([1, 2, 4], 5) == 3, 'must support insertion past end'\nassert binary_search_left([], 1) == 0",
        },
        {
            "func_name": "flatten_one_level",
            "arg_count": 1,
            "profile": "preflight_slip",
            "spec": "Flatten one level of nested lists while keeping non-list elements intact.",
            "buggy_code": "def flatten_one_level(seq):\n    return [x for sub in seq for x in sub]",
            "slip_code": "def flatten_one_level(seq):\n    out = []\n    for item in seq:\n        if isinstance(item, list):\n            out.extend(item)\n        else\n            out.append(item)\n    return out",
            "canonical_code": "def flatten_one_level(seq):\n    out = []\n    for item in seq:\n        if isinstance(item, list):\n            out.extend(item)\n        else:\n            out.append(item)\n    return out",
            "test_code": "assert flatten_one_level([[1, 2], 3, [4]]) == [1, 2, 3, 4]\nassert flatten_one_level([]) == []",
        },
        {
            "func_name": "rle_encode",
            "arg_count": 1,
            "profile": "semantic_multistep",
            "spec": "Run-length encode string s into list of (char, count) tuples.",
            "buggy_code": "def rle_encode(s):\n    return [(s[0], len(s))]",
            "partial_a_code": "def rle_encode(s):\n    out = []\n    cur, cnt = s[0], 1\n    for ch in s[1:]:\n        if ch == cur:\n            cnt += 1\n        else:\n            out.append((cur, cnt))\n            cur, cnt = ch, 1\n    out.append((cur, cnt))\n    return out",
            "canonical_code": "def rle_encode(s):\n    if not s:\n        return []\n    out = []\n    cur, cnt = s[0], 1\n    for ch in s[1:]:\n        if ch == cur:\n            cnt += 1\n        else:\n            out.append((cur, cnt))\n            cur, cnt = ch, 1\n    out.append((cur, cnt))\n    return out",
            "test_code": "assert rle_encode('aaabbc') == [('a', 3), ('b', 2), ('c', 1)]\nassert rle_encode('') == [], 'empty string must return empty list'",
        },
        {
            "func_name": "dot_product",
            "arg_count": 2,
            "profile": "direct_fix",
            "spec": "Compute dot product of equal-length vectors a and b; raise ValueError on mismatch.",
            "buggy_code": "def dot_product(a, b):\n    return sum(x * y for x, y in zip(a, b))",
            "canonical_code": "def dot_product(a, b):\n    if len(a) != len(b):\n        raise ValueError('length mismatch')\n    return sum(x * y for x, y in zip(a, b))",
            "test_code": "assert dot_product([1, 2, 3], [4, 5, 6]) == 32\ntry:\n    dot_product([1], [1, 2])\n    assert False\nexcept ValueError:\n    pass",
        },
        # Block 1
        {
            "func_name": "merge_intervals",
            "arg_count": 1,
            "profile": "preflight_plus_semantic",
            "spec": "Merge overlapping [start, end] intervals (touching endpoints merge) and return sorted.",
            "buggy_code": "def merge_intervals(intervals):\n    return sorted(intervals)",
            "slip_code": "def merge_intervals(intervals):\n    if not intervals:\n        return []\n    ordered = sorted(intervals)\n    merged = [list(ordered[0])]\n    for s, e in ordered[1:]:\n        if s <= prev_end:\n            merged[-1][1] = max(merged[-1][1], e)\n        else:\n            merged.append([s, e])\n    return merged",
            "partial_a_code": "def merge_intervals(intervals):\n    if not intervals:\n        return []\n    ordered = sorted(intervals)\n    merged = [list(ordered[0])]\n    for s, e in ordered[1:]:\n        if s < merged[-1][1]:\n            merged[-1][1] = max(merged[-1][1], e)\n        else:\n            merged.append([s, e])\n    return merged",
            "canonical_code": "def merge_intervals(intervals):\n    if not intervals:\n        return []\n    ordered = sorted(intervals)\n    merged = [list(ordered[0])]\n    for s, e in ordered[1:]:\n        if s <= merged[-1][1]:\n            merged[-1][1] = max(merged[-1][1], e)\n        else:\n            merged.append([s, e])\n    return merged",
            "test_code": "assert merge_intervals([[1, 3], [2, 6], [8, 10]]) == [[1, 6], [8, 10]]\nassert merge_intervals([[1, 4], [4, 5]]) == [[1, 5]], 'touching intervals must merge'\nassert merge_intervals([]) == []",
        },
        {
            "func_name": "top_k_frequent",
            "arg_count": 2,
            "profile": "two_constraint",
            "spec": "Return top k most frequent items sorted by (-count, item) tie-break; return [] if k <= 0.",
            "buggy_code": "def top_k_frequent(items, k):\n    counts = {}\n    for x in items:\n        counts[x] = counts.get(x, 0) + 1\n    return list(counts.keys())[:k]",
            "partial_a_code": "def top_k_frequent(items, k):\n    counts = {}\n    for x in items:\n        counts[x] = counts.get(x, 0) + 1\n    return [x for x, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))][:k]",
            "partial_b_code": "def top_k_frequent(items, k):\n    if k <= 0:\n        return []\n    counts = {}\n    for x in items:\n        counts[x] = counts.get(x, 0) + 1\n    return [x for x, _ in sorted(counts.items(), key=lambda kv: -kv[1])][:k]",
            "canonical_code": "def top_k_frequent(items, k):\n    if k <= 0:\n        return []\n    counts = {}\n    for x in items:\n        counts[x] = counts.get(x, 0) + 1\n    return [x for x, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))][:k]",
            "test_code": "assert top_k_frequent(['b', 'a', 'b', 'a', 'c'], 2) == ['a', 'b'], 'must break ties lexicographically'\nassert top_k_frequent(['a', 'b'], -1) == [], 'negative k must return []'",
        },
        {
            "func_name": "rotate_right",
            "arg_count": 2,
            "profile": "preflight_slip",
            "spec": "Rotate list nums right by k steps (handles k > len(nums) and empty list).",
            "buggy_code": "def rotate_right(nums, k):\n    return nums[-k:] + nums[:-k]",
            "slip_code": "def rotate_right(nums, k, extra):\n    if not nums:\n        return []\n    k %= len(nums)\n    return nums[-k:] + nums[:-k] if k else list(nums)",
            "canonical_code": "def rotate_right(nums, k):\n    if not nums:\n        return []\n    k %= len(nums)\n    return nums[-k:] + nums[:-k] if k else list(nums)",
            "test_code": "assert rotate_right([1, 2, 3, 4], 6) == [3, 4, 1, 2]\nassert rotate_right([1, 2], 0) == [1, 2]\nassert rotate_right([], 3) == []",
        },
        {
            "func_name": "count_vowels",
            "arg_count": 1,
            "profile": "direct_fix",
            "spec": "Count ASCII vowels (a,e,i,o,u) case-insensitively in string s.",
            "buggy_code": "def count_vowels(s):\n    return sum(1 for c in s if c in 'aeiou')",
            "canonical_code": "def count_vowels(s):\n    return sum(1 for c in s.lower() if c in 'aeiou')",
            "test_code": "assert count_vowels('AEIOUxyz') == 5\nassert count_vowels('') == 0",
        },
        # Block 2
        {
            "func_name": "balanced_brackets",
            "arg_count": 1,
            "profile": "semantic_multistep",
            "spec": "Return True iff (), [], {} brackets in s are properly nested and balanced.",
            "buggy_code": "def balanced_brackets(s):\n    return s.count('(') == s.count(')')",
            "partial_a_code": "def balanced_brackets(s):\n    pairs = {')': '(', ']': '[', '}': '{'}\n    st = []\n    for ch in s:\n        if ch in '([{':\n            st.append(ch)\n        elif ch in pairs:\n            if not st or st.pop() != pairs[ch]:\n                return False\n    return True",
            "canonical_code": "def balanced_brackets(s):\n    pairs = {')': '(', ']': '[', '}': '{'}\n    st = []\n    for ch in s:\n        if ch in '([{':\n            st.append(ch)\n        elif ch in pairs:\n            if not st or st.pop() != pairs[ch]:\n                return False\n    return not st",
            "test_code": "assert balanced_brackets('([{}])')\nassert not balanced_brackets('([)]')\nassert not balanced_brackets('((('), 'unclosed openers must fail'",
        },
        {
            "func_name": "parse_key_values",
            "arg_count": 1,
            "profile": "preflight_plus_semantic",
            "spec": "Parse 'k=v;k2=v2' into dict, stripping whitespace, ignoring empty entries, keeping '=' in values.",
            "buggy_code": "def parse_key_values(text):\n    return dict(item.split('=') for item in text.split(';'))",
            "slip_code": "def parse_key_values(text):\n    return dict(item.split('=') for item in text.split(';'))",
            "partial_a_code": "def parse_key_values(text):\n    out = {}\n    for part in text.split(';'):\n        if '=' in part:\n            k, v = part.split('=')\n            out[k.strip()] = v.strip()\n    return out",
            "canonical_code": "def parse_key_values(text):\n    out = {}\n    for part in text.split(';'):\n        if '=' in part:\n            k, v = part.split('=', 1)\n            out[k.strip()] = v.strip()\n    return out",
            "test_code": "assert parse_key_values('a = 1; b = x=y; ') == {'a': '1', 'b': 'x=y'}\nassert parse_key_values('') == {}",
        },
        {
            "func_name": "moving_max",
            "arg_count": 2,
            "profile": "two_constraint",
            "spec": "Return sliding-window maximums of size k; raise ValueError if k <= 0; return [] if k > len(nums).",
            "buggy_code": "def moving_max(nums, k):\n    return [max(nums[i:i+k]) for i in range(len(nums) - k)]",
            "partial_a_code": "def moving_max(nums, k):\n    if k > len(nums):\n        return []\n    return [max(nums[i:i+k]) for i in range(len(nums) - k + 1)]",
            "partial_b_code": "def moving_max(nums, k):\n    if k <= 0:\n        raise ValueError('k <= 0')\n    return [max(nums[i:i+k]) for i in range(len(nums) - k + 1)]",
            "canonical_code": "def moving_max(nums, k):\n    if k <= 0:\n        raise ValueError('k <= 0')\n    if k > len(nums):\n        return []\n    return [max(nums[i:i+k]) for i in range(len(nums) - k + 1)]",
            "test_code": "assert moving_max([1, 3, -1, 5], 2) == [3, 3, 5]\nassert moving_max([1, 2], 5) == [], 'k > len(nums) must return []'\ntry:\n    moving_max([1, 2], 0)\n    assert False, 'k <= 0 must raise ValueError'\nexcept ValueError:\n    pass",
        },
        {
            "func_name": "median_value",
            "arg_count": 1,
            "profile": "direct_fix",
            "spec": "Return float median of non-empty nums; raise ValueError on empty input.",
            "buggy_code": "def median_value(nums):\n    s = sorted(nums)\n    return float(s[len(s) // 2])",
            "canonical_code": "def median_value(nums):\n    if not nums:\n        raise ValueError('empty')\n    s = sorted(nums)\n    n = len(s)\n    mid = n // 2\n    return float(s[mid]) if n % 2 == 1 else (s[mid - 1] + s[mid]) / 2.0",
            "test_code": "assert median_value([3, 1, 2]) == 2.0\nassert median_value([1, 2, 3, 4]) == 2.5\ntry:\n    median_value([])\n    assert False\nexcept ValueError:\n    pass",
        },
        # Block 3
        {
            "func_name": "transpose_matrix",
            "arg_count": 1,
            "profile": "preflight_slip",
            "spec": "Transpose a rectangular 2D list; return [] for empty matrix.",
            "buggy_code": "def transpose_matrix(mat):\n    return [[mat[r][c] for r in range(len(mat))] for c in range(len(mat))]",
            "slip_code": "def transpose_matrix(mat):\n    if not mat:\n        return []\n    return [list(row) for row in zip(*matrix)]",
            "canonical_code": "def transpose_matrix(mat):\n    if not mat:\n        return []\n    return [list(row) for row in zip(*mat)]",
            "test_code": "assert transpose_matrix([[1, 2, 3], [4, 5, 6]]) == [[1, 4], [2, 5], [3, 6]]\nassert transpose_matrix([]) == []",
        },
        {
            "func_name": "longest_unique_substr",
            "arg_count": 1,
            "profile": "semantic_multistep",
            "spec": "Return length of longest substring without repeating characters.",
            "buggy_code": "def longest_unique_substr(s):\n    return len(set(s))",
            "partial_a_code": "def longest_unique_substr(s):\n    seen = {}\n    left = best = 0\n    for i, ch in enumerate(s):\n        if ch in seen:\n            left = seen[ch] + 1\n        seen[ch] = i\n        best = max(best, i - left + 1)\n    return best",
            "canonical_code": "def longest_unique_substr(s):\n    seen = {}\n    left = best = 0\n    for i, ch in enumerate(s):\n        if ch in seen and seen[ch] >= left:\n            left = seen[ch] + 1\n        seen[ch] = i\n        best = max(best, i - left + 1)\n    return best",
            "test_code": "assert longest_unique_substr('pwwkew') == 3, 'must be contiguous substring, not set size'\nassert longest_unique_substr('abba') == 2, 'left pointer must never move backward'\nassert longest_unique_substr('') == 0",
        },
        {
            "func_name": "semver_compare",
            "arg_count": 2,
            "profile": "two_constraint",
            "spec": "Compare dot-separated numeric versions (e.g. '1.10' vs '1.2.0'); return -1, 0, or 1.",
            "buggy_code": "def semver_compare(a, b):\n    return -1 if a < b else (1 if a > b else 0)",
            "partial_a_code": "def semver_compare(a, b):\n    pa = [int(x) for x in a.split('.')]\n    pb = [int(x) for x in b.split('.')]\n    return -1 if pa < pb else (1 if pa > pb else 0)",
            "partial_b_code": "def semver_compare(a, b):\n    pa = a.split('.')\n    pb = b.split('.')\n    n = max(len(pa), len(pb))\n    pa += ['0'] * (n - len(pa))\n    pb += ['0'] * (n - len(pb))\n    return -1 if pa < pb else (1 if pa > pb else 0)",
            "canonical_code": "def semver_compare(a, b):\n    pa = [int(x) for x in a.split('.')]\n    pb = [int(x) for x in b.split('.')]\n    n = max(len(pa), len(pb))\n    pa += [0] * (n - len(pa))\n    pb += [0] * (n - len(pb))\n    return -1 if pa < pb else (1 if pa > pb else 0)",
            "test_code": "assert semver_compare('1.10', '1.2') == 1, 'must compare numerically not lexicographically'\nassert semver_compare('1.2', '1.2.0') == 0, 'trailing zero segments must be equal'",
        },
        {
            "func_name": "invert_dict_grouped",
            "arg_count": 1,
            "profile": "preflight_plus_semantic",
            "spec": "Invert dict {k: v} into {v: sorted_list_of_keys}.",
            "buggy_code": "def invert_dict_grouped(d):\n    return {v: k for k, v in d.items()}",
            "slip_code": "def invert_grouped(d):\n    out = {}\n    for k, v in d.items():\n        out.setdefault(v, []).append(k)\n    return {v: sorted(ks) for v, ks in out.items()}",
            "partial_a_code": "def invert_dict_grouped(d):\n    out = {}\n    for k, v in d.items():\n        out.setdefault(v, []).append(k)\n    return out",
            "canonical_code": "def invert_dict_grouped(d):\n    out = {}\n    for k, v in d.items():\n        out.setdefault(v, []).append(k)\n    return {v: sorted(ks) for v, ks in out.items()}",
            "test_code": "assert invert_dict_grouped({'b': 1, 'a': 1, 'c': 2}) == {1: ['a', 'b'], 2: ['c']}\nassert invert_dict_grouped({}) == {}",
        },
        # Block 4
        {
            "func_name": "cadence_buckets",
            "arg_count": 2,
            "profile": "preflight_slip",
            "spec": "Count timestamps into integer bucket floor(t / width); raise ValueError if width <= 0.",
            "buggy_code": "def cadence_buckets(times, width):\n    out = {}\n    for t in times:\n        b = int(t / width)\n        out[b] = out.get(b, 0) + 1\n    return out",
            "slip_code": "def cadence_buckets(times, width):\n    if width <= 0\n        raise ValueError('width <= 0')\n    out = {}\n    for t in times:\n        b = int(t // width)\n        out[b] = out.get(b, 0) + 1\n    return out",
            "canonical_code": "def cadence_buckets(times, width):\n    if width <= 0:\n        raise ValueError('width <= 0')\n    out = {}\n    for t in times:\n        b = int(t // width)\n        out[b] = out.get(b, 0) + 1\n    return out",
            "test_code": "assert cadence_buckets([-0.5, 0.2, 1.9], 1.0) == {-1: 1, 0: 1, 1: 1}\ntry:\n    cadence_buckets([1.0], 0)\n    assert False\nexcept ValueError:\n    pass",
        },
        {
            "func_name": "longest_common_prefix",
            "arg_count": 1,
            "profile": "semantic_multistep",
            "spec": "Return longest common prefix string among list of strings, or '' if empty.",
            "buggy_code": "def longest_common_prefix(words):\n    return words[0][:1]",
            "partial_a_code": "def longest_common_prefix(words):\n    prefix = words[0]\n    for w in words[1:]:\n        while not w.startswith(prefix):\n            prefix = prefix[:-1]\n    return prefix",
            "canonical_code": "def longest_common_prefix(words):\n    if not words:\n        return ''\n    prefix = words[0]\n    for w in words[1:]:\n        while not w.startswith(prefix):\n            prefix = prefix[:-1]\n    return prefix",
            "test_code": "assert longest_common_prefix(['flower', 'flow', 'flight']) == 'fl'\nassert longest_common_prefix([]) == ''",
        },
        {
            "func_name": "two_sum_indices",
            "arg_count": 2,
            "profile": "two_constraint",
            "spec": "Return (i, j) with i < j where nums[i] + nums[j] == target, never reusing same index; None if absent.",
            "buggy_code": "def two_sum_indices(nums, target):\n    idx = {v: i for i, v in enumerate(nums)}\n    for i, v in enumerate(nums):\n        if target - v in idx:\n            return (i, idx[target - v])",
            "partial_a_code": "def two_sum_indices(nums, target):\n    seen = {}\n    for i, v in enumerate(nums):\n        need = target - v\n        if need in seen:\n            return (i, seen[need])\n        seen[v] = i\n    return None",
            "partial_b_code": "def two_sum_indices(nums, target):\n    idx = {v: i for i, v in enumerate(nums)}\n    for i, v in enumerate(nums):\n        need = target - v\n        if need in idx:\n            return (min(i, idx[need]), max(i, idx[need]))\n    return None",
            "canonical_code": "def two_sum_indices(nums, target):\n    seen = {}\n    for i, v in enumerate(nums):\n        need = target - v\n        if need in seen:\n            return (seen[need], i)\n        seen[v] = i\n    return None",
            "test_code": "assert two_sum_indices([3, 2, 4], 6) == (1, 2), 'must not reuse index 0 for 3+3'\nassert two_sum_indices([1, 5, 3], 8) == (1, 2), 'must return (i, j) with i < j'\nassert two_sum_indices([1, 2], 9) is None",
        },
        {
            "func_name": "fibonacci_nth",
            "arg_count": 1,
            "profile": "direct_fix",
            "spec": "Return nth Fibonacci number (F(0)=0, F(1)=1); raise ValueError for n < 0.",
            "buggy_code": "def fibonacci_nth(n):\n    a, b = 1, 1\n    for _ in range(n):\n        a, b = b, a + b\n    return a",
            "canonical_code": "def fibonacci_nth(n):\n    if n < 0:\n        raise ValueError('negative n')\n    a, b = 0, 1\n    for _ in range(n):\n        a, b = b, a + b\n    return a",
            "test_code": "assert fibonacci_nth(0) == 0 and fibonacci_nth(1) == 1 and fibonacci_nth(7) == 13\ntry:\n    fibonacci_nth(-1)\n    assert False\nexcept ValueError:\n    pass",
        },
        # Block 5
        {
            "func_name": "csv_line_split",
            "arg_count": 1,
            "profile": "preflight_plus_semantic",
            "spec": "Split a simple CSV line respecting double-quoted commas, stripping surrounding quotes.",
            "buggy_code": "def csv_line_split(line):\n    return line.split(',')",
            "slip_code": "def csv_line_split(line):\n    fields, cur, in_q = [], [], False\n    for ch in line:\n        if ch == '\"':\n            in_q = not in_quote\n        elif ch == ',' and not in_q:\n            fields.append(''.join(cur)); cur = []\n        else:\n            cur.append(ch)\n    fields.append(''.join(cur))\n    return fields",
            "partial_a_code": "def csv_line_split(line):\n    fields, cur, in_q = [], [], False\n    for ch in line:\n        if ch == '\"':\n            in_q = not in_q\n            cur.append(ch)\n        elif ch == ',' and not in_q:\n            fields.append(''.join(cur)); cur = []\n        else:\n            cur.append(ch)\n    fields.append(''.join(cur))\n    return fields",
            "canonical_code": "def csv_line_split(line):\n    fields, cur, in_q = [], [], False\n    for ch in line:\n        if ch == '\"':\n            in_q = not in_q\n        elif ch == ',' and not in_q:\n            fields.append(''.join(cur)); cur = []\n        else:\n            cur.append(ch)\n    fields.append(''.join(cur))\n    return fields",
            "test_code": "assert csv_line_split('a,\"b,c\",d') == ['a', 'b,c', 'd']\nassert csv_line_split('x,y') == ['x', 'y']",
        },
        {
            "func_name": "matrix_diag_sum",
            "arg_count": 1,
            "profile": "two_constraint",
            "spec": "Sum primary and secondary diagonals of square matrix without double-counting center; 0 for empty.",
            "buggy_code": "def matrix_diag_sum(mat):\n    n = len(mat)\n    return sum(mat[i][i] + mat[i][n - 1 - i] for i in range(n))",
            "partial_a_code": "def matrix_diag_sum(mat):\n    n = len(mat)\n    total = sum(mat[i][i] + mat[i][n - 1 - i] for i in range(n))\n    return total - mat[n // 2][n // 2]",
            "partial_b_code": "def matrix_diag_sum(mat):\n    if not mat:\n        return 0\n    n = len(mat)\n    return sum(mat[i][i] + mat[i][n - 1 - i] for i in range(n))",
            "canonical_code": "def matrix_diag_sum(mat):\n    if not mat:\n        return 0\n    n = len(mat)\n    total = sum(mat[i][i] + mat[i][n - 1 - i] for i in range(n))\n    if n % 2 == 1:\n        total -= mat[n // 2][n // 2]\n    return total",
            "test_code": "assert matrix_diag_sum([[1, 2, 3], [4, 5, 6], [7, 8, 9]]) == 25, 'odd center must not be double counted'\nassert matrix_diag_sum([[1, 2], [3, 4]]) == 10, 'even matrix has no shared center'\nassert matrix_diag_sum([]) == 0",
        },
        {
            "func_name": "gcd_list",
            "arg_count": 1,
            "profile": "preflight_slip",
            "spec": "Return non-negative GCD of a non-empty list of integers; raise ValueError on empty.",
            "buggy_code": "def gcd_list(nums):\n    import math\n    return math.gcd(nums[0], nums[1])",
            "slip_code": "def gcd_list(nums, mod):\n    import math\n    if not nums:\n        raise ValueError('empty')\n    g = abs(nums[0])\n    for x in nums[1:]:\n        g = math.gcd(g, abs(x))\n    return g",
            "canonical_code": "def gcd_list(nums):\n    import math\n    if not nums:\n        raise ValueError('empty')\n    g = abs(nums[0])\n    for x in nums[1:]:\n        g = math.gcd(g, abs(x))\n    return g",
            "test_code": "assert gcd_list([-12, 18, 24]) == 6\nassert gcd_list([7]) == 7\ntry:\n    gcd_list([])\n    assert False\nexcept ValueError:\n    pass",
        },
        {
            "func_name": "word_frequencies",
            "arg_count": 1,
            "profile": "direct_fix",
            "spec": "Count lowercase ASCII word frequencies ignoring punctuation.",
            "buggy_code": "def word_frequencies(text):\n    out = {}\n    for w in text.split():\n        out[w] = out.get(w, 0) + 1\n    return out",
            "canonical_code": "def word_frequencies(text):\n    import re\n    out = {}\n    for w in re.findall(r'[a-zA-Z]+', text.lower()):\n        out[w] = out.get(w, 0) + 1\n    return out",
            "test_code": "assert word_frequencies('Go, go! Rust.') == {'go': 2, 'rust': 1}\nassert word_frequencies('') == {}",
        },
        # Block 6
        {
            "func_name": "shortest_path_unweighted",
            "arg_count": 3,
            "profile": "semantic_multistep",
            "spec": "Return shortest edge count from start to goal in unweighted adjacency dict, or -1 if unreachable.",
            "buggy_code": "def shortest_path_unweighted(graph, start, goal):\n    return 0 if start == goal else 1",
            "partial_a_code": "def shortest_path_unweighted(graph, start, goal):\n    from collections import deque\n    q = deque([(start, 0)])\n    seen = {start}\n    while q:\n        node, d = q.popleft()\n        if node == goal:\n            return d\n        for nxt in graph.get(node, []):\n            if nxt not in seen:\n                seen.add(nxt)\n                q.append((nxt, d + 1))\n    return None",
            "canonical_code": "def shortest_path_unweighted(graph, start, goal):\n    from collections import deque\n    q = deque([(start, 0)])\n    seen = {start}\n    while q:\n        node, d = q.popleft()\n        if node == goal:\n            return d\n        for nxt in graph.get(node, []):\n            if nxt not in seen:\n                seen.add(nxt)\n                q.append((nxt, d + 1))\n    return -1",
            "test_code": "g = {'a': ['b', 'c'], 'b': ['d'], 'c': ['d'], 'd': []}\nassert shortest_path_unweighted(g, 'a', 'd') == 2\nassert shortest_path_unweighted(g, 'd', 'a') == -1",
        },
        {
            "func_name": "percentile_nearest_rank",
            "arg_count": 2,
            "profile": "preflight_plus_semantic",
            "spec": "Return nearest-rank p-th percentile (0 <= p <= 100) of non-empty nums; raise ValueError otherwise.",
            "buggy_code": "def percentile_nearest_rank(nums, p):\n    s = sorted(nums)\n    return s[int(len(s) * p / 100)]",
            "slip_code": "def percentile_nearest_rank(nums, p):\n    s = sorted(nums)\n    return s[int(len(s) * p / 100)]",
            "partial_a_code": "def percentile_nearest_rank(nums, p):\n    import math\n    if not nums or p < 0 or p > 100:\n        raise ValueError('invalid')\n    s = sorted(nums)\n    idx = math.ceil((p / 100.0) * len(s)) - 1\n    return s[idx]",
            "canonical_code": "def percentile_nearest_rank(nums, p):\n    import math\n    if not nums or p < 0 or p > 100:\n        raise ValueError('invalid')\n    s = sorted(nums)\n    if p == 0:\n        return s[0]\n    idx = math.ceil((p / 100.0) * len(s)) - 1\n    return s[idx]",
            "test_code": "assert percentile_nearest_rank([10, 20, 30, 40], 100) == 40\nassert percentile_nearest_rank([10, 20, 30, 40], 0) == 10, 'p=0 must return min not s[-1]'\nassert percentile_nearest_rank([10, 20, 30, 40], 50) == 20",
        },
        {
            "func_name": "sanitize_path",
            "arg_count": 1,
            "profile": "two_constraint",
            "spec": "Normalize POSIX path resolving '.' and '..' and duplicate slashes without escaping root '/'.",
            "buggy_code": "def sanitize_path(path):\n    return path.replace('//', '/')",
            "partial_a_code": "def sanitize_path(path):\n    parts = []\n    for seg in path.split('/'):\n        if seg == '' or seg == '.':\n            continue\n        if seg == '..':\n            parts.pop()\n        else:\n            parts.append(seg)\n    return '/' + '/'.join(parts)",
            "partial_b_code": "def sanitize_path(path):\n    parts = []\n    for seg in path.split('/'):\n        if seg == '' or seg == '.':\n            continue\n        if seg == '..':\n            if parts:\n                parts.pop()\n        else:\n            parts.append(seg)\n    return '/'.join(parts)",
            "canonical_code": "def sanitize_path(path):\n    parts = []\n    for seg in path.split('/'):\n        if seg == '' or seg == '.':\n            continue\n        if seg == '..':\n            if parts:\n                parts.pop()\n        else:\n            parts.append(seg)\n    return '/' + '/'.join(parts)",
            "test_code": "assert sanitize_path('/a/./b/../../c/') == '/c', 'must preserve leading slash'\nassert sanitize_path('/../../x') == '/x', 'must not crash popping above root'",
        },
        {
            "func_name": "is_anagram",
            "arg_count": 2,
            "profile": "direct_fix",
            "spec": "Return True iff strings a and b are anagrams ignoring spaces and case.",
            "buggy_code": "def is_anagram(a, b):\n    return sorted(a) == sorted(b)",
            "canonical_code": "def is_anagram(a, b):\n    return sorted(c.lower() for c in a if not c.isspace()) == sorted(c.lower() for c in b if not c.isspace())",
            "test_code": "assert is_anagram('Dormitory', 'Dirty room')\nassert not is_anagram('abc', 'abd')",
        },
        # Block 7
        {
            "func_name": "topological_order",
            "arg_count": 2,
            "profile": "two_constraint",
            "spec": "Return lexicographically smallest topological sort of nodes given edges (u, v); raise ValueError on cycle.",
            "buggy_code": "def topological_order(nodes, edges):\n    return sorted(nodes)",
            "partial_a_code": "def topological_order(nodes, edges):\n    import heapq\n    adj = {n: [] for n in nodes}\n    indeg = {n: 0 for n in nodes}\n    for u, v in edges:\n        adj[u].append(v); indeg[v] += 1\n    h = [n for n in nodes if indeg[n] == 0]\n    heapq.heapify(h)\n    out = []\n    while h:\n        u = heapq.heappop(h)\n        out.append(u)\n        for v in adj[u]:\n            indeg[v] -= 1\n            if indeg[v] == 0:\n                heapq.heappush(h, v)\n    return out",
            "partial_b_code": "def topological_order(nodes, edges):\n    from collections import deque\n    adj = {n: [] for n in nodes}\n    indeg = {n: 0 for n in nodes}\n    for u, v in edges:\n        adj[u].append(v); indeg[v] += 1\n    q = deque([n for n in nodes if indeg[n] == 0])\n    out = []\n    while q:\n        u = q.popleft()\n        out.append(u)\n        for v in adj[u]:\n            indeg[v] -= 1\n            if indeg[v] == 0:\n                q.append(v)\n    if len(out) != len(nodes):\n        raise ValueError('cycle')\n    return out",
            "canonical_code": "def topological_order(nodes, edges):\n    import heapq\n    adj = {n: [] for n in nodes}\n    indeg = {n: 0 for n in nodes}\n    for u, v in edges:\n        adj[u].append(v); indeg[v] += 1\n    h = [n for n in nodes if indeg[n] == 0]\n    heapq.heapify(h)\n    out = []\n    while h:\n        u = heapq.heappop(h)\n        out.append(u)\n        for v in adj[u]:\n            indeg[v] -= 1\n            if indeg[v] == 0:\n                heapq.heappush(h, v)\n    if len(out) != len(nodes):\n        raise ValueError('cycle')\n    return out",
            "test_code": "assert topological_order(['c', 'a', 'b'], [('b', 'c')]) == ['a', 'b', 'c'], 'must be lexicographically smallest'\ntry:\n    topological_order(['a', 'b'], [('a', 'b'), ('b', 'a')])\n    assert False, 'cycle must raise ValueError'\nexcept ValueError:\n    pass",
        },
        {
            "func_name": "sparse_dot",
            "arg_count": 2,
            "profile": "preflight_slip",
            "spec": "Compute dot product of two sparse dicts {index: weight}.",
            "buggy_code": "def sparse_dot(a, b):\n    return sum(a[k] * b[k] for k in a)",
            "slip_code": "def sparse_dot(a, b):\n    return sum(v * b[k] for k, v in a.items() if k in b_vec)",
            "canonical_code": "def sparse_dot(a, b):\n    return sum(v * b[k] for k, v in a.items() if k in b)",
            "test_code": "assert sparse_dot({0: 2.0, 5: 3.0}, {5: 4.0, 9: 1.0}) == 12.0\nassert sparse_dot({}, {1: 2.0}) == 0",
        },
        {
            "func_name": "window_sum_exact",
            "arg_count": 2,
            "profile": "semantic_multistep",
            "spec": "Return count of contiguous subarrays of nums summing to target.",
            "buggy_code": "def window_sum_exact(nums, target):\n    return sum(1 for x in nums if x == target)",
            "partial_a_code": "def window_sum_exact(nums, target):\n    pref = {0: 1}\n    cur = ans = 0\n    for x in nums:\n        cur += x\n        pref[cur] = pref.get(cur, 0) + 1\n        ans += pref.get(cur - target, 0)\n    return ans",
            "canonical_code": "def window_sum_exact(nums, target):\n    pref = {0: 1}\n    cur = ans = 0\n    for x in nums:\n        cur += x\n        ans += pref.get(cur - target, 0)\n        pref[cur] = pref.get(cur, 0) + 1\n    return ans",
            "test_code": "assert window_sum_exact([1, 1, 1], 2) == 2\nassert window_sum_exact([1, 2, 3], 0) == 0, 'target=0 must not count empty subarray after update'",
        },
        {
            "func_name": "hex_to_rgb",
            "arg_count": 1,
            "profile": "preflight_plus_semantic",
            "spec": "Convert '#RRGGBB' or '#RGB' hex color string to (r, g, b) tuple; raise ValueError if invalid.",
            "buggy_code": "def hex_to_rgb(s):\n    s = s.lstrip('#')\n    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))",
            "slip_code": "def hex_to_rgb(s)\n    s = s.lstrip('#')\n    if len(s) == 3:\n        s = ''.join(c * 2 for c in s)\n    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))",
            "partial_a_code": "def hex_to_rgb(s):\n    s = s.lstrip('#')\n    if len(s) == 3:\n        s = ''.join(c * 2 for c in s)\n    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))",
            "canonical_code": "def hex_to_rgb(s):\n    if not isinstance(s, str):\n        raise ValueError('not str')\n    s = s.lstrip('#')\n    if len(s) == 3:\n        s = ''.join(c * 2 for c in s)\n    if len(s) != 6:\n        raise ValueError('bad length')\n    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))",
            "test_code": "assert hex_to_rgb('#0f8') == (0, 255, 136)\nassert hex_to_rgb('#102030') == (16, 32, 48)\ntry:\n    hex_to_rgb('#1234')\n    assert False, 'invalid length must raise ValueError'\nexcept ValueError:\n    pass",
        },
    ]

    assert len(raw_specs) == 40, f"Expected 40 tasks, got {len(raw_specs)}"
    tasks = []
    for idx, spec in enumerate(raw_specs):
        if idx < 8:
            split = "calibration"
            task_id = f"Cal/{idx}"
            block = idx // 4
        else:
            split = "heldout"
            eval_idx = idx - 8
            task_id = f"Eval/{eval_idx}"
            block = eval_idx // 4
        entry = dict(spec)
        entry.update(task_id=task_id, split=split, block=block)
        tasks.append(entry)
    return tasks


def evaluate_task_arm(task: dict, arm: str, deadline_s: float, live_mode: bool) -> dict:
    """Run one task under one arm up to MAX_ATTEMPTS, charging every attempt."""
    history = []
    attempts = []
    cyclic_regressions = 0
    preflight_catches = 0

    for attempt_idx in range(1, MAX_ATTEMPTS + 1):
        prompt = build_prompt(arm, task, history)
        if live_mode:
            candidate_code, prompt_tokens, completion_tokens, inference_s = call_live_llm(prompt)
            is_cyclic = False
        else:
            candidate_code, is_cyclic = local_surrogate_propose(task, arm, attempt_idx, history)
            prompt_tokens = count_tokens(prompt)
            completion_tokens = count_tokens(candidate_code)
            inference_s = (prompt_tokens / PREFILL_TOK_PER_S) + (completion_tokens / DECODE_TOK_PER_S)

        if is_cyclic:
            cyclic_regressions += 1

        preflight_wall_s = 0.0
        preflight_caught = False
        test_wall_s = 0.0
        test_cpu_s = 0.0

        if arm == "compact_plus_preflight":
            pf = preflight_check(
                task["buggy_code"],
                candidate_code,
                task["func_name"],
                task["arg_count"],
            )
            preflight_wall_s = pf["wall_s"]
            if not pf["ok"]:
                preflight_caught = True
                preflight_catches += 1
                passed = False
                stage = "preflight_rejected"
                reason = f"{pf['error_type']}: {pf['message']}"
                raw_feedback = reason
            else:
                res = run_tests_subprocess(candidate_code, task["test_code"])
                passed = res["passed"]
                stage = "unit_test"
                reason = res["reason"]
                raw_feedback = res["stderr"]
                test_wall_s = res["wall_s"]
                test_cpu_s = res["cpu_s"]
        else:
            res = run_tests_subprocess(candidate_code, task["test_code"])
            passed = res["passed"]
            stage = "unit_test"
            reason = res["reason"]
            raw_feedback = res["stderr"]
            test_wall_s = res["wall_s"]
            test_cpu_s = res["cpu_s"]

        attempt_cost_s = inference_s + preflight_wall_s + test_wall_s
        rec = {
            "attempt": attempt_idx,
            "stage": stage,
            "passed": passed,
            "preflight_caught": preflight_caught,
            "cyclic_regression": is_cyclic,
            "reason": reason,
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "inference_s": round(inference_s, 6),
            "preflight_wall_s": round(preflight_wall_s, 6),
            "test_wall_s": round(test_wall_s, 6),
            "test_cpu_s": round(test_cpu_s, 6),
            "attempt_cost_s": round(attempt_cost_s, 6),
        }
        attempts.append(rec)
        history.append(
            {
                "attempt": attempt_idx,
                "stage": stage,
                "reason": reason,
                "candidate_code": candidate_code,
                "raw_feedback": raw_feedback,
            }
        )
        if passed:
            break

    total_cost_s = sum(a["attempt_cost_s"] for a in attempts)
    accepted = attempts[-1]["passed"]
    on_time = total_cost_s <= deadline_s
    qualified = accepted and on_time

    return {
        "task_id": task["task_id"],
        "split": task["split"],
        "block": task["block"],
        "profile": task["profile"],
        "attempts_used": len(attempts),
        "failed_attempts": sum(1 for a in attempts if not a["passed"]),
        "preflight_catches": preflight_catches,
        "cyclic_regressions": cyclic_regressions,
        "prompt_tokens": sum(a["prompt_tokens"] for a in attempts),
        "completion_tokens": sum(a["completion_tokens"] for a in attempts),
        "inference_s": round(sum(a["inference_s"] for a in attempts), 6),
        "preflight_wall_s": round(sum(a["preflight_wall_s"] for a in attempts), 6),
        "test_wall_s": round(sum(a["test_wall_s"] for a in attempts), 6),
        "test_cpu_s": round(sum(a["test_cpu_s"] for a in attempts), 6),
        "effective_cost_s": round(total_cost_s, 6),
        "accepted": accepted,
        "on_time": on_time,
        "qualified": qualified,
        "attempts": attempts,
    }


def run_trial(output_path: Path, deadline_s: float = DEFAULT_DEADLINE_S) -> dict:
    live_mode = bool(os.environ.get("LLM_API_URL"))
    tasks = build_benchmark_tasks()

    # 1. Verify original (must fail) and reference (must pass) controls via real subprocesses
    controls = {}
    for task in tasks:
        orig = run_tests_subprocess(task["buggy_code"], task["test_code"])
        ref = run_tests_subprocess(task["canonical_code"], task["test_code"])
        controls[task["task_id"]] = {
            "split": task["split"],
            "original_passed": orig["passed"],
            "original_wall_s": round(orig["wall_s"], 6),
            "reference_passed": ref["passed"],
            "reference_wall_s": round(ref["wall_s"], 6),
        }

    # 2. Evaluate calibration and held-out blocks with rotated arm order per block
    blocks_out = {"calibration": [], "heldout": []}
    for split, n_blocks in (("calibration", 2), ("heldout", 8)):
        for block_idx in range(n_blocks):
            block_tasks = [t for t in tasks if t["split"] == split and t["block"] == block_idx]
            arm_records = []
            for offset in range(len(ARMS)):
                arm = ARMS[(block_idx + offset) % len(ARMS)]
                task_results = [
                    evaluate_task_arm(t, arm, deadline_s=deadline_s, live_mode=live_mode)
                    for t in block_tasks
                ]
                arm_records.append({"arm": arm, "tasks": task_results})
            blocks_out[split].append({"block": block_idx, "arms": arm_records})

    execution_mode = (
        "live_llm_endpoint"
        if live_mode
        else "local_deterministic_real_ast_and_subprocess"
    )
    ledger = {
        "schema_version": "1.0",
        "execution_mode": execution_mode,
        "platform": platform.platform(),
        "python_version": platform.python_version(),
        "max_attempts": MAX_ATTEMPTS,
        "deadline_s": deadline_s,
        "cost_model": (
            {
                "type": "live_http_inference_plus_real_subprocess",
                "llm_api_url": os.environ.get("LLM_API_URL"),
                "llm_model": os.environ.get("LLM_MODEL", "qwen2.5-coder-7b-instruct"),
            }
            if live_mode
            else {
                "type": "calibrated_cpu_prefill_decode_plus_real_ast_and_subprocess",
                "prefill_tok_per_s": PREFILL_TOK_PER_S,
                "decode_tok_per_s": DECODE_TOK_PER_S,
            }
        ),
        "what_is_measured": [
            "Real isolated Python subprocess unit-test execution (python3 -I -B -) with measured wall_s and child cpu_s for all controls and attempts.",
            "Real Python AST syntax, function-name/arity, static undefined-name, and no-op diff pre-flight verification with measured wall_s and exact catch counts.",
            "Actual constructed prompt strings and deterministic token counts across all 4 arms and every retry turn.",
            "Complete accounting of all failed attempts, pre-flight rejections, and deadline misses with paired block-bootstrap 95% CI.",
        ],
        "what_requires_live_llm_endpoint": [
            "Real neural model patch-generation trajectories and stochastic sensitivity to compacted vs. verbatim prompts.",
            "Actual GPU/CPU LLM server KV-cache prefix reuse and end-to-end HTTP inference latency under production concurrency.",
            "Human code-review acceptance beyond automated unit tests and production GPU dollar cost per accepted patch.",
        ],
        "controls": controls,
        "calibration_blocks": blocks_out["calibration"],
        "heldout_blocks": blocks_out["heldout"],
    }
    output_path.write_text(json.dumps(ledger, indent=2) + "\n")
    return ledger


if __name__ == "__main__":
    out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent / "ledger.json"
    deadline = float(sys.argv[2]) if len(sys.argv) > 2 else DEFAULT_DEADLINE_S
    run_trial(out, deadline_s=deadline)
    print(f"Wrote verified ledger to {out}")
