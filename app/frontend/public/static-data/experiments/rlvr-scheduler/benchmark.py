#!/usr/bin/env python3
"""Plane 3: Async Rollout-Native RLVR Scheduler Benchmark.

Hybrid measured-verifier / modeled-inference discrete-event benchmark comparing
four RLVR rollout-scheduling policies across 12 matched heavy-tailed prompt
batches (G=8 rollouts/prompt, W=8 workers).

- Measured components: real Python programmatic math & code verifier execution
  across all 6,144 rollouts (timed with time.perf_counter()) + reference/broken
  verifier control suite.
- Modeled components: per-rollout prefill/decode wall-clock durations (grounded
  in lab05_posttraining_rlvr_and_reasoning_inference.py at 60 tok/s decode and
  12,000 tok/s prefill), backward update wall-clock, and W=8 discrete-event
  synchronous-barrier vs. asynchronous-refill worker schedules.
"""
from __future__ import annotations

import heapq
import json
import math
import random
import time
from fractions import Fraction
from pathlib import Path
from typing import Any, Callable

SEED = 290
NUM_BLOCKS = 12
PROMPTS_PER_BLOCK = 16
GROUP_SIZE = 8
NUM_WORKERS = 8
DECODE_TOK_PER_S = 60.0
PREFILL_TOK_PER_S = 12000.0
CAP_TOKENS = 4096

POLICIES = (
    "sync_grpo",
    "capped_4k_sync",
    "async_refill",
    "async_plus_curriculum",
)

# ---------------------------------------------------------------------------
# Real Python Programmatic Verifiers (Math + Isolated Code Execution)
# ---------------------------------------------------------------------------

def _exec_func(code: str, func_name: str) -> Callable[..., Any] | None:
    ns: dict[str, Any] = {}
    try:
        exec(compile(code, "<candidate>", "exec"), {"__builtins__": __builtins__}, ns)
    except Exception:
        return None
    fn = ns.get(func_name)
    return fn if callable(fn) else None


def verify_mod_linear(candidate: str, params: dict[str, Any]) -> bool:
    try:
        x = int(candidate.strip())
    except ValueError:
        return False
    a, b, m = params["a"], params["b"], params["m"]
    return 0 <= x < m and (a * x - b) % m == 0


def verify_diophantine(candidate: str, params: dict[str, Any]) -> bool:
    try:
        parts = candidate.strip().split(",")
        if len(parts) != 2:
            return False
        x, y = int(parts[0]), int(parts[1])
    except ValueError:
        return False
    return x > 0 and y > 0 and params["a"] * x + params["b"] * y == params["c"]


def verify_combinatorics(candidate: str, params: dict[str, Any]) -> bool:
    try:
        val = int(candidate.strip())
    except ValueError:
        return False
    expected = math.comb(params["n"], params["k"])
    return val == expected


def verify_rational_eq(candidate: str, params: dict[str, Any]) -> bool:
    try:
        val = Fraction(candidate.strip())
    except (ValueError, ZeroDivisionError):
        return False
    expected = Fraction(params["num"], params["den"])
    return val == expected


def verify_merge_intervals(candidate: str, _params: dict[str, Any]) -> bool:
    fn = _exec_func(candidate, "merge_intervals")
    if fn is None:
        return False
    cases = [
        ([], []),
        ([[1, 3], [2, 6], [8, 10], [15, 18]], [[1, 6], [8, 10], [15, 18]]),
        ([[1, 4], [4, 5]], [[1, 5]]),
        ([[5, 7], [1, 3], [2, 6]], [[1, 7]]),
        ([[-3, -1], [-2, 2], [4, 5]], [[-3, 2], [4, 5]]),
    ]
    try:
        return all(fn([list(x) for x in inp]) == exp for inp, exp in cases)
    except Exception:
        return False


def verify_rle_encode(candidate: str, _params: dict[str, Any]) -> bool:
    fn = _exec_func(candidate, "rle_encode")
    if fn is None:
        return False
    cases = [
        ("", ""),
        ("aaabbc", "a3b2c1"),
        ("abcd", "a1b1c1d1"),
        ("zzzzz", "z5"),
        ("aabaa", "a2b1a2"),
    ]
    try:
        return all(fn(inp) == exp for inp, exp in cases)
    except Exception:
        return False


def verify_is_balanced(candidate: str, _params: dict[str, Any]) -> bool:
    fn = _exec_func(candidate, "is_balanced")
    if fn is None:
        return False
    cases = [
        ("", True),
        ("()[]{}", True),
        ("([{}])", True),
        ("(]", False),
        ("([)]", False),
        ("((()", False),
    ]
    try:
        return all(bool(fn(inp)) is exp for inp, exp in cases)
    except Exception:
        return False


def verify_lis_length(candidate: str, _params: dict[str, Any]) -> bool:
    fn = _exec_func(candidate, "lis_length")
    if fn is None:
        return False
    cases = [
        ([], 0),
        ([10, 9, 2, 5, 3, 7, 101, 18], 4),
        ([0, 1, 0, 3, 2, 3], 4),
        ([7, 7, 7, 7], 1),
        ([1, 2, 3, 4, 5], 5),
    ]
    try:
        return all(fn(list(inp)) == exp for inp, exp in cases)
    except Exception:
        return False


def verify_min_coins(candidate: str, _params: dict[str, Any]) -> bool:
    fn = _exec_func(candidate, "min_coins")
    if fn is None:
        return False
    cases = [
        (([1, 2, 5], 11), 3),
        (([2], 3), -1),
        (([1], 0), 0),
        (([1, 3, 4], 6), 2),
        (([2, 5, 10], 27), 4),
    ]
    try:
        return all(fn(list(c), amt) == exp for (c, amt), exp in cases)
    except Exception:
        return False


def verify_can_finish(candidate: str, _params: dict[str, Any]) -> bool:
    fn = _exec_func(candidate, "can_finish")
    if fn is None:
        return False
    cases = [
        ((2, [[1, 0]]), True),
        ((2, [[1, 0], [0, 1]]), False),
        ((4, [[1, 0], [2, 1], [3, 2]]), True),
        ((4, [[1, 0], [2, 0], [3, 1], [3, 2]]), True),
        ((3, [[0, 1], [1, 0]]), False),
        ((3, [[0, 1], [1, 2], [2, 0]]), False),
        ((1, []), True),
    ]
    try:
        return all(bool(fn(n, [list(e) for e in edges])) is exp for (n, edges), exp in cases)
    except Exception:
        return False


VERIFIER_REGISTRY: dict[str, Callable[[str, dict[str, Any]], bool]] = {
    "mod_linear": verify_mod_linear,
    "diophantine": verify_diophantine,
    "combinatorics": verify_combinatorics,
    "rational_eq": verify_rational_eq,
    "merge_intervals": verify_merge_intervals,
    "rle_encode": verify_rle_encode,
    "is_balanced": verify_is_balanced,
    "lis_length": verify_lis_length,
    "min_coins": verify_min_coins,
    "can_finish": verify_can_finish,
}

# Reference (good), subtle-bug (bad), and truncated (incomplete) payloads for code verifiers
CODE_PAYLOADS: dict[str, tuple[str, str, str]] = {
    "merge_intervals": (
        "def merge_intervals(iv):\n"
        "    if not iv: return []\n"
        "    iv.sort()\n"
        "    out = [iv[0]]\n"
        "    for s, e in iv[1:]:\n"
        "        if s <= out[-1][1]: out[-1][1] = max(out[-1][1], e)\n"
        "        else: out.append([s, e])\n"
        "    return out\n",
        "def merge_intervals(iv):\n"
        "    if not iv: return []\n"
        "    out = [iv[0]]\n"
        "    for s, e in iv[1:]:\n"
        "        if s < out[-1][1]: out[-1][1] = e\n"
        "        else: out.append([s, e])\n"
        "    return out\n",
        "def merge_intervals(iv):\n    if not iv: return [\n",
    ),
    "rle_encode": (
        "def rle_encode(s):\n"
        "    if not s: return ''\n"
        "    out, ch, cnt = [], s[0], 1\n"
        "    for c in s[1:]:\n"
        "        if c == ch: cnt += 1\n"
        "        else: out.append(f'{ch}{cnt}'); ch, cnt = c, 1\n"
        "    out.append(f'{ch}{cnt}')\n"
        "    return ''.join(out)\n",
        "def rle_encode(s):\n"
        "    return ''.join(f'{c}1' for c in s)\n",
        "def rle_encode(s):\n    out = [\n",
    ),
    "is_balanced": (
        "def is_balanced(s):\n"
        "    m, st = {')':'(', ']':'[', '}':'{'}, []\n"
        "    for c in s:\n"
        "        if c in m:\n"
        "            if not st or st.pop() != m[c]: return False\n"
        "        else: st.append(c)\n"
        "    return not st\n",
        "def is_balanced(s):\n"
        "    return s.count('(') == s.count(')')\n",
        "def is_balanced(s):\n    st = [\n",
    ),
    "lis_length": (
        "def lis_length(nums):\n"
        "    import bisect\n"
        "    tails = []\n"
        "    for x in nums:\n"
        "        i = bisect.bisect_left(tails, x)\n"
        "        if i == len(tails): tails.append(x)\n"
        "        else: tails[i] = x\n"
        "    return len(tails)\n",
        "def lis_length(nums):\n"
        "    return len(set(nums))\n",
        "def lis_length(nums):\n    tails = [\n",
    ),
    "min_coins": (
        "def min_coins(coins, amount):\n"
        "    dp = [amount + 1] * (amount + 1)\n"
        "    dp[0] = 0\n"
        "    for a in range(1, amount + 1):\n"
        "        for c in coins:\n"
        "            if c <= a and dp[a - c] + 1 < dp[a]: dp[a] = dp[a - c] + 1\n"
        "    return dp[amount] if dp[amount] <= amount else -1\n",
        "def min_coins(coins, amount):\n"
        "    cnt = 0\n"
        "    for c in sorted(coins, reverse=True):\n"
        "        cnt += amount // c; amount %= c\n"
        "    return cnt if amount == 0 else -1\n",
        "def min_coins(coins, amount):\n    dp = [\n",
    ),
    "can_finish": (
        "def can_finish(n, edges):\n"
        "    from collections import deque\n"
        "    g = [[] for _ in range(n)]\n"
        "    ind = [0] * n\n"
        "    for a, b in edges: g[b].append(a); ind[a] += 1\n"
        "    q = deque(i for i in range(n) if ind[i] == 0)\n"
        "    seen = 0\n"
        "    while q:\n"
        "        u = q.popleft(); seen += 1\n"
        "        for v in g[u]:\n"
        "            ind[v] -= 1\n"
        "            if ind[v] == 0: q.append(v)\n"
        "    return seen == n\n",
        "def can_finish(n, edges):\n"
        "    return len(edges) < n\n",
        "def can_finish(n, edges):\n    g = [\n",
    ),
}


def _make_task(rng: random.Random, tier: str, task_idx: int) -> dict[str, Any]:
    if tier == "easy":
        family = rng.choice(["mod_linear", "combinatorics", "rle_encode", "is_balanced"])
        p_true = round(rng.uniform(0.91, 0.97), 3)
        p_hat = round(min(0.99, max(0.01, p_true + rng.uniform(-0.05, 0.04))), 3)
    elif tier == "mid":
        family = rng.choice(["diophantine", "rational_eq", "merge_intervals", "lis_length", "min_coins", "can_finish"])
        p_true = round(rng.uniform(0.35, 0.65), 3)
        p_hat = round(min(0.79, max(0.21, p_true + rng.uniform(-0.08, 0.08))), 3)
    else:
        family = rng.choice(["diophantine", "min_coins", "can_finish", "lis_length"])
        p_true = round(rng.uniform(0.03, 0.09), 3)
        p_hat = round(min(0.99, max(0.01, p_true + rng.uniform(-0.03, 0.05))), 3)

    params: dict[str, Any] = {}
    if family == "mod_linear":
        m = rng.choice([17, 19, 23, 29, 31, 37, 41])
        a = rng.randint(2, m - 2)
        x_ans = rng.randint(1, m - 1)
        b = (a * x_ans) % m
        params = {"a": a, "b": b, "m": m}
        good, bad, trunc = str(x_ans), str((x_ans + 1) % m), "incomplete..."
    elif family == "diophantine":
        a = rng.randint(3, 11)
        b = rng.randint(4, 13)
        x_ans = rng.randint(2, 12)
        y_ans = rng.randint(2, 12)
        c = a * x_ans + b * y_ans
        params = {"a": a, "b": b, "c": c}
        good, bad, trunc = f"{x_ans},{y_ans}", f"{x_ans + 1},{y_ans}", f"{x_ans},"
    elif family == "combinatorics":
        n = rng.randint(8, 16)
        k = rng.randint(2, n - 2)
        ans = math.comb(n, k)
        params = {"n": n, "k": k}
        good, bad, trunc = str(ans), str(ans + 1), ""
    elif family == "rational_eq":
        num = rng.randint(3, 29)
        den = rng.randint(2, 19)
        params = {"num": num, "den": den}
        good, bad, trunc = f"{num}/{den}", f"{num + 1}/{den}", f"{num}/"
    else:
        good, bad, trunc = CODE_PAYLOADS[family]

    prefill_tokens = rng.randint(240, 520)

    # Heavy-tailed reasoning trace lengths grounded in lab05 (median ~1500-2200, tail up to ~16000)
    rollouts = []
    for r in range(GROUP_SIZE):
        if tier == "easy":
            base_len = int(math.exp(rng.gauss(math.log(1250), 0.42)))
        elif tier == "mid":
            base_len = int(math.exp(rng.gauss(math.log(2050), 0.62)))
        else:
            base_len = int(math.exp(rng.gauss(math.log(2550), 0.72)))
        # Heavy Pareto-like straggler injection (~8% of rollouts hit deep reasoning tail)
        if rng.random() < (0.04 if tier == "easy" else 0.10):
            base_len = int(rng.uniform(6200, 16000))
        decode_tokens = max(320, min(16000, base_len))
        u_pass = rng.random()
        rollouts.append({
            "rollout_idx": r,
            "prefill_tokens": prefill_tokens,
            "raw_decode_tokens": decode_tokens,
            "will_pass_uncapped": u_pass < p_true,
        })

    return {
        "task_id": f"t{task_idx:03d}_{family}",
        "tier": tier,
        "family": family,
        "p_true": p_true,
        "p_hat": p_hat,
        "params": params,
        "good": good,
        "bad": bad,
        "trunc": trunc,
        "rollouts": rollouts,
    }


def run_controls() -> list[str]:
    """Verify every real Python verifier accepts its reference and rejects broken/truncated inputs."""
    failed: list[str] = []
    math_controls = {
        "mod_linear": ({"a": 5, "b": 3, "m": 17}, "4", "5", "inc"),
        "diophantine": ({"a": 3, "b": 5, "c": 23}, "1,4", "2,4", "1,"),
        "combinatorics": ({"n": 10, "k": 3}, "120", "121", ""),
        "rational_eq": ({"num": 7, "den": 4}, "7/4", "8/4", "7/"),
    }
    for fam, fn in VERIFIER_REGISTRY.items():
        if fam in math_controls:
            params, good, bad, trunc = math_controls[fam]
        else:
            params = {}
            good, bad, trunc = CODE_PAYLOADS[fam]
        if not fn(good, params):
            failed.append(f"{fam}:reference_failed")
        if fn(bad, params):
            failed.append(f"{fam}:bad_passed")
        if fn(trunc, params):
            failed.append(f"{fam}:truncated_passed")
    return failed


def _select_block_prompts(pool: list[dict[str, Any]], policy: str) -> list[dict[str, Any]]:
    if policy == "async_plus_curriculum":
        # Curriculum router selects 14 mid-band (0.2 <= p_hat <= 0.8) + 2 miscalibrated spillover prompts
        mid = [t for t in pool if 0.2 <= t["p_hat"] <= 0.8][:14]
        easy = [t for t in pool if t["p_hat"] > 0.8][:1]
        hard = [t for t in pool if t["p_hat"] < 0.2][:1]
        return mid + easy + hard
    # Uniform prompt sampling (5 easy, 6 mid, 5 hard) shared identically across sync_grpo, capped_4k_sync, async_refill
    easy = [t for t in pool if t["tier"] == "easy"][:5]
    mid = [t for t in pool if t["tier"] == "mid"][:6]
    hard = [t for t in pool if t["tier"] == "hard"][:5]
    # Interleave deterministically so waves mix tiers realistically
    interleaved: list[dict[str, Any]] = []
    for i in range(6):
        if i < len(easy):
            interleaved.append(easy[i])
        if i < len(mid):
            interleaved.append(mid[i])
        if i < len(hard):
            interleaved.append(hard[i])
    return interleaved


def _evaluate_policy_block(tasks: list[dict[str, Any]], policy: str) -> dict[str, Any]:
    capped = policy == "capped_4k_sync"
    is_async = policy in ("async_refill", "async_plus_curriculum")

    verifier_cpu_s = 0.0
    total_prefill_tokens = 0
    total_decode_tokens = 0
    max_straggler_tokens = 0
    truncated_rollouts = 0
    total_passes = 0
    effective_groups = 0
    zero_advantage_groups = 0
    zero_adv_all_fail = 0
    zero_adv_all_pass = 0

    worker_busy_s = 0.0
    worker_idle_s = 0.0
    rollout_wall_s = 0.0
    worker_free = [0.0] * NUM_WORKERS
    heapq.heapify(worker_free)

    for task in tasks:
        fn = VERIFIER_REGISTRY[task["family"]]
        params = task["params"]
        wave_services: list[float] = []
        passes_in_group = 0

        for r in task["rollouts"]:
            raw_dec = r["raw_decode_tokens"]
            was_truncated = capped and raw_dec > CAP_TOKENS
            dec = min(raw_dec, CAP_TOKENS) if capped else raw_dec
            if was_truncated:
                truncated_rollouts += 1
                payload = task["trunc"]
            else:
                payload = task["good"] if r["will_pass_uncapped"] else task["bad"]

            # Real measured Python programmatic verifier execution
            t0 = time.perf_counter()
            passed = bool(fn(payload, params))
            v_dt = time.perf_counter() - t0
            verifier_cpu_s += v_dt

            if passed:
                passes_in_group += 1
                total_passes += 1

            pref = r["prefill_tokens"]
            total_prefill_tokens += pref
            total_decode_tokens += dec
            if dec > max_straggler_tokens:
                max_straggler_tokens = dec

            # Modeled decode + prefill time + real measured verifier time
            service_s = (pref / PREFILL_TOK_PER_S) + (dec / DECODE_TOK_PER_S) + v_dt
            wave_services.append(service_s)

        if 0 < passes_in_group < GROUP_SIZE:
            effective_groups += 1
        else:
            zero_advantage_groups += 1
            if passes_in_group == 0:
                zero_adv_all_fail += 1
            else:
                zero_adv_all_pass += 1

        if is_async:
            for s in wave_services:
                start_t = heapq.heappop(worker_free)
                heapq.heappush(worker_free, start_t + s)
                worker_busy_s += s
        else:
            wave_max = max(wave_services)
            rollout_wall_s += wave_max
            worker_busy_s += sum(wave_services)
            worker_idle_s += sum(wave_max - s for s in wave_services)

    if is_async:
        rollout_wall_s = max(worker_free)
        worker_idle_s = NUM_WORKERS * rollout_wall_s - worker_busy_s

    total_tokens = total_prefill_tokens + total_decode_tokens
    update_wall_s = total_tokens / (PREFILL_TOK_PER_S * NUM_WORKERS)
    total_wall_s = rollout_wall_s + update_wall_s
    gpu_hours = (NUM_WORKERS * total_wall_s) / 3600.0
    rollouts_generated = len(tasks) * GROUP_SIZE

    return {
        "policy": policy,
        "prompts_evaluated": len(tasks),
        "rollouts_generated": rollouts_generated,
        "effective_groups": effective_groups,
        "zero_advantage_groups": zero_advantage_groups,
        "zero_adv_all_fail": zero_adv_all_fail,
        "zero_adv_all_pass": zero_adv_all_pass,
        "zero_advantage_waste_pct": round(100.0 * zero_advantage_groups / len(tasks), 4),
        "total_passes": total_passes,
        "mean_pass_rate": round(total_passes / rollouts_generated, 4),
        "truncated_rollouts": truncated_rollouts,
        "total_prefill_tokens": total_prefill_tokens,
        "total_decode_tokens": total_decode_tokens,
        "mean_rollout_tokens": round(total_decode_tokens / rollouts_generated, 2),
        "max_straggler_tokens": max_straggler_tokens,
        "verifier_cpu_s": round(verifier_cpu_s, 6),
        "worker_busy_s": round(worker_busy_s, 6),
        "worker_idle_s": round(worker_idle_s, 6),
        "worker_idle_pct": round(100.0 * worker_idle_s / (worker_busy_s + worker_idle_s), 4),
        "rollout_wall_s": round(rollout_wall_s, 6),
        "update_wall_s": round(update_wall_s, 6),
        "total_wall_s": round(total_wall_s, 6),
        "gpu_hours": round(gpu_hours, 6),
        "effective_updates_per_gpu_hour": round(effective_groups / gpu_hours, 4),
    }


def run_benchmark(seed: int = SEED) -> dict[str, Any]:
    rng = random.Random(seed)
    controls_failed = run_controls()
    blocks: list[dict[str, Any]] = []

    for b in range(NUM_BLOCKS):
        # Build matched 32-prompt candidate pool per block: 8 easy, 16 mid, 8 hard
        pool: list[dict[str, Any]] = []
        idx = 0
        for tier, count in (("easy", 8), ("mid", 16), ("hard", 8)):
            for _ in range(count):
                pool.append(_make_task(rng, tier, b * 100 + idx))
                idx += 1

        arms = {}
        for policy in POLICIES:
            selected = _select_block_prompts(pool, policy)
            arms[policy] = _evaluate_policy_block(selected, policy)

        blocks.append({
            "block_id": b,
            "arms": arms,
        })

    return {
        "experiment_id": "plane3_rlvr_scheduler",
        "seed": seed,
        "execution_mode": "hybrid_measured_verifier_modeled_inference",
        "measured_components": [
            "Real Python programmatic math verifiers (modular linear, Diophantine, combinatorics, rational equations) executed on all rollouts",
            "Real Python algorithmic code verifiers compiled and executed in isolated namespaces against unit test suites (merge_intervals, rle_encode, is_balanced, lis_length, min_coins, can_finish)",
            "Exact verifier CPU/wall runtime (verifier_cpu_s via time.perf_counter()) across 6,144 rollouts",
            "Reference, broken, and truncated verifier control checks (controls_failed)",
        ],
        "modeled_components": [
            "Per-rollout decode (60 tok/s) and prefill (12,000 tok/s) durations from heavy-tailed token distributions grounded in lab05",
            "Backward/optimizer update wall-clock time (total_tokens / (12,000 * 8))",
            "Multi-worker (W=8) discrete-event synchronous-barrier vs. asynchronous-refill queueing schedules",
            "GPU-hours computed from modeled wall-clock occupancy (W * total_wall_s / 3600); no live GPU cluster billing or off-policy weight-staleness degradation measured",
        ],
        "config": {
            "num_blocks": NUM_BLOCKS,
            "prompts_per_block": PROMPTS_PER_BLOCK,
            "group_size": GROUP_SIZE,
            "num_workers": NUM_WORKERS,
            "decode_tok_per_s": DECODE_TOK_PER_S,
            "prefill_tok_per_s": PREFILL_TOK_PER_S,
            "cap_tokens": CAP_TOKENS,
        },
        "controls_failed": controls_failed,
        "blocks": blocks,
    }


def main() -> None:
    out_dir = Path(__file__).resolve().parent
    ledger = run_benchmark(SEED)
    (out_dir / "ledger.json").write_text(json.dumps(ledger, indent=2) + "\n")
    print(f"Wrote {out_dir / 'ledger.json'} ({len(ledger['blocks'])} blocks, controls_failed={ledger['controls_failed']})")


if __name__ == "__main__":
    main()
