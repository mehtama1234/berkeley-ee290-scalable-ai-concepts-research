# Plane 5 Empirical Trial: Context Compaction & Step-Verification Harness

## 1. Scope and Pre-Registered Hypothesis

Context compaction and pre-flight step verification alter the prompt seen by a coding agent across multi-step repair turns. Unlike serving-only KV cache policies, compaction can change downstream trajectories: dropping prior failure history can trigger cyclic regressions, while keeping verbatim tracebacks inflates prompt prefill cost on every retry. This protocol defines an unconfounded 4-arm comparison on a multi-step Python bug-repair benchmark.

## 2. Dataset Split and Controls

- **Calibration split (`Cal/0`–`Cal/7`, 8 tasks, 2 blocks of 4):** Used to freeze the compaction state-card schema, deterministic AST pre-flight checks, and task deadline budget before scoring the held-out cohort.
- **Held-out evaluation cohort (`Eval/0`–`Eval/31`, 32 tasks, 8 disjoint blocks of 4):** Evaluated once per arm across all 4 arms in rotated arm order by block. Every task is retained in the ledger.
- **Per-task controls:** Before arm evaluation, every task runs two real Python subprocess controls (`python3 -I -B -`):
  1. `original`: the buggy function MUST fail the unit test suite.
  2. `reference`: the canonical fix MUST pass the unit test suite.
  Any failed control is recorded in `controls_failed` and blocks policy advancement without removing the task from the ledger.

## 3. Four Unconfounded Arms

All arms share the identical task corpus, `max_attempts = 4`, identical isolated subprocess unit-test harness, and identical per-task hard deadline (`deadline_s = 12.0` s in local CPU-calibrated mode; configurable via `--deadline-s` for live LLM endpoints).

1. **`raw_append` (Incumbent):** Appends the full prior candidate patch, full raw stdout/stderr traceback, and full test output verbatim to the conversation prompt after every failed attempt.
2. **`window_last1` (Sliding-Window Baseline):** Retains only the system instructions, task specification, and the single most recent failed attempt and error message, discarding earlier failure history.
3. **`structured_compact` (Structured State Compaction):** Replaces verbatim multi-turn logs with a bounded structured state card (`failed_hypotheses`, `failing_assertion_summary`, `last_patch_diff_lines`), preserving prior-attempt memory without unbounded prompt growth.
4. **`compact_plus_preflight` (Structured Compaction + AST Pre-Flight):** Uses the exact same structured compaction prompt as `structured_compact`, plus a deterministic pre-flight static verifier (`ast.parse`, expected function name and parameter arity check, static undefined-name check, and no-op diff check) before spawning the isolated test subprocess. If pre-flight rejects a patch, the harness skips subprocess execution and returns a compact diagnostic immediately.

## 4. Accounting Discipline (No Silent Retries)

- **Every attempt is charged:** Failed unit-test attempts, AST pre-flight rejections, syntax errors, and timed-out attempts are all counted toward `attempts_used` (up to `max_attempts = 4`), `prompt_tokens`, `completion_tokens`, `preflight_wall_s`, `test_wall_s`, and `effective_cost_s`.
- **Qualifying patch definition:** A task is `accepted` iff its final attempt passes the isolated unit-test suite with a verified completion marker. A task is `on_time` iff its cumulative `effective_cost_s <= deadline_s`. A task is `qualified` iff `accepted AND on_time`.
- **Primary resource endpoint:** `effective_cost_s_per_qualified = sum(effective_cost_s) / sum(qualified)` across all 32 held-out tasks, where `effective_cost_s` sums inference time (measured HTTP latency in live mode, or calibrated CPU prefill+decode time from actual prompt/completion tokens in local mode) plus real measured pre-flight wall time and real measured subprocess test wall time.
- **Secondary metrics:** `qualified` count, `preflight_catches` and `preflight_catch_rate`, `total_prompt_tokens`, `measured_test_wall_s`, `measured_test_cpu_s`, and `cyclic_regressions`.

## 5. Statistical Analysis and Advance vs. Stop Criteria

- **Paired block-bootstrap 95% CI:** Draw 10,000 resamples of the 8 complete 4-task held-out blocks with replacement (`seed = 290`). For each candidate arm `c` against reference arm `r` (`raw_append` primary; `window_last1` secondary), compute the fractional unit-cost difference:
  `delta = (cost_c / qual_c) / (cost_r / qual_r) - 1`
  Report the 2.5th and 97.5th percentiles (`interval`) and the count of `undefined` resamples where either denominator is zero.
- **Pre-declared Advance Gate (vs. `raw_append`):** Advance a candidate arm to live-endpoint replication ONLY if ALL of the following hold:
  1. `controls_failed` is empty.
  2. `qualified[candidate] >= qualified[raw_append]`.
  3. Point estimate `fraction_difference <= -0.15` (at least 15% lower effective cost per qualifying patch).
  4. `undefined == 0` across all 10,000 bootstrap draws AND the upper bound of the 95% CI is strictly below zero (`interval[1] < 0`).
- **Stop Rule:** If no candidate clears all four criteria, retain `raw_append` (or stop expansion) pending stronger live-model evidence.

## 6. Execution Mode & Evidence Boundary

`evaluate.py` supports two explicit modes recorded in `ledger.json` and `score.json`:

- **`local_deterministic_real_ast_and_subprocess` (default when `LLM_API_URL` is unset):**
  - **What is measured directly:** Real isolated Python subprocess unit-test execution (`test_wall_s`, `test_cpu_s`, real stdout/stderr tracebacks), real Python AST/signature/scope/no-op pre-flight verification (`preflight_wall_s`, `preflight_catches`), actual constructed prompt strings and token counts for all 4 arms, and exact accounting/bootstrap reconciliation.
  - **What is modeled / requires a live LLM endpoint:** Candidate patch trajectories are generated by a deterministic local surrogate repair model (encoding syntax/signature slips, multi-constraint edge cases, and window-loss regressions), and inference latency is computed from actual token counts using fixed CPU serving rates (`120 tok/s` prefill, `22 tok/s` decode). Real neural model sensitivity to compacted prompts, stochastic trajectory divergence, and GPU serving $/patch require running `evaluate.py` with `LLM_API_URL` pointed at a live OpenAI-compatible or `llama.cpp` server.
- **`live_llm_endpoint` (when `LLM_API_URL` is set):**
  - Queries the live model endpoint for every attempt under all 4 arms and measures end-to-end HTTP inference latency and server-reported token counts alongside real AST pre-flight and real subprocess tests.
