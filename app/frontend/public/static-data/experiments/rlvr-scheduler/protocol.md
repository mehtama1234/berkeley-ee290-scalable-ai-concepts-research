# Plane 3 Pre-Registered Protocol: Async Rollout-Native RLVR Scheduler Benchmark

## 1. Decision Question
Under heavy-tailed reasoning rollout lengths (`G = 8` rollouts per prompt, `W = 8` parallel rollout workers), does replacing synchronous batch barriers and uniform prompt sampling with **asynchronous worker refill plus mid-difficulty curriculum routing (`0.2 <= p <= 0.8`)** increase **effective GRPO gradient updates per GPU-hour** compared with synchronous GRPO (`sync_grpo`), 4,096-token capped synchronous GRPO (`capped_4k_sync`), and asynchronous refill alone (`async_refill`)?

## 2. Execution Mode and Evidence Boundaries
This benchmark is a **hybrid measured-verifier / modeled-inference discrete-event evaluation** (`execution_mode: "hybrid_measured_verifier_modeled_inference"`). To prevent any ambiguity between measured CPU work and modeled GPU timing:

- **Measured components (`measured_components`):**
  - Real Python programmatic verifier execution across all `6,144` rollouts (`12 blocks × 4 policies × 16 prompts × 8 rollouts`), running exact mathematical equation/modular/combinatorial checkers and compiling/executing candidate Python functions against unit test suites in isolated namespaces.
  - Exact verifier CPU/wall time (`verifier_cpu_s`) measured via `time.perf_counter()`.
  - Verifier control suite (`controls_failed`): every reference solution must pass its verifier and every broken/truncated control must fail.
- **Modeled components (`modeled_components`):**
  - Per-rollout prefill and decode wall-clock durations modeled from deterministic heavy-tailed rollout token lengths (grounded in `labs/lab05_posttraining_rlvr_and_reasoning_inference.py` at `60 tok/s` decode and `12,000 tok/s` prefill per worker) and backward/optimizer update time (`total_tokens / (12,000 * W)`).
  - Multi-worker (`W = 8`) discrete-event queueing, barrier synchronization, and asynchronous worker refill schedules.
  - GPU-hours computed from modeled wall-clock time (`W * total_wall_s / 3600`). No real GPU cluster charges, KV-cache OOM evictions, or weight-sync staleness degradation are measured in this Zero-GPU benchmark.

## 3. Matched Experimental Design
- **Blocks:** `12` disjoint matched blocks (`block_id = 0..11`), generated deterministically with seed `290`.
- **Per-block workload:** `16` prompts per policy × `G = 8` rollouts per prompt = `128` rollouts per policy per block (`1,536` rollouts per policy across all 12 blocks; `6,144` total rollouts).
- **Prompt difficulty tiers:**
  - **Easy (`p_true ≈ 0.94`):** high pass probability, prone to `8/8` all-pass zero-advantage collapse.
  - **Mid (`0.20 <= p_true <= 0.80`):** rich reward variance (`0 < passes < 8`), productive GRPO gradient signal.
  - **Hard (`p_true ≈ 0.06`):** low pass probability, prone to `0/8` all-fail zero-advantage collapse.
- **Heavy-tailed rollout lengths:** Log-normal + Pareto-tail reasoning traces (median ~1,500–2,000 tokens, straggler tail up to ~16,000 tokens). All four policies share matched deterministic prompt/rollout draws within each block.

## 4. Policies Compared
1. **`sync_grpo` (Incumbent):** Synchronous barrier per `G = 8` rollout wave across 8 workers; uncapped rollout length; uniform prompt sampling across easy/mid/hard tiers.
2. **`capped_4k_sync`:** Synchronous barrier per `G = 8` rollout wave across 8 workers; hard rollout cap at `4,096` tokens (rollouts exceeding `4,096` tokens are truncated and fail verification); uniform prompt sampling.
3. **`async_refill`:** Continuous asynchronous worker pool (`W = 8`); workers immediately pull the next rollout upon completion + verification, eliminating per-wave straggler barriers; uncapped rollout length; uniform prompt sampling.
4. **`async_plus_curriculum` (Plane 3 Candidate):** Continuous asynchronous worker pool (`W = 8`) + mid-difficulty curriculum router targeting prompts with calibrated pass rate `0.2 <= p <= 0.8` (including realistic ~12% estimator drift spillover into easy/hard tiers).

## 5. Primary Endpoint and Accounting Invariants
- **Primary endpoint:** `effective_updates_per_gpu_hour = effective_groups / gpu_hours`, where an **effective group** is a `G = 8` prompt group with non-zero reward variance (`0 < passes < 8`), and `gpu_hours = W * total_wall_s / 3600`.
- **Secondary endpoints:**
  - `worker_idle_pct = 100 * worker_idle_s / (worker_busy_s + worker_idle_s)` (straggler/barrier idle share).
  - `zero_advantage_waste_pct = 100 * zero_advantage_groups / prompts_evaluated`.
  - `verifier_cpu_s` (real measured Python verifier runtime).
- **Accounting invariants (enforced by pytest):**
  - `effective_groups + zero_advantage_groups == prompts_evaluated`.
  - `worker_busy_s + worker_idle_s == W * rollout_wall_s` (conservation of worker-seconds).
  - `decode_tokens <= 4096` for every rollout under `capped_4k_sync`.
  - `verifier_cpu_s > 0` and `controls_failed == []`.

## 6. Pre-Registered Decision Rule
Bootstrap `10,000` paired draws of `12` complete blocks with replacement (seed `290`), recomputing the ratio of totals for each resample. Advance a candidate policy to GPU replication **only if** all conditions hold:
1. All verifier controls pass (`controls_failed == []`).
2. `effective_updates_per_gpu_hour` exceeds `sync_grpo` by at least `+50%` with paired 95% block-bootstrap lower bound `> 0%` (and `0` undefined draws).
3. `effective_updates_per_gpu_hour` exceeds `capped_4k_sync` with paired 95% block-bootstrap lower bound `> 0%`.
4. `worker_idle_pct <= 10.0%` and `zero_advantage_waste_pct <= 25.0%`.

## 7. What Would Reverse This Decision
- **Off-policy staleness:** If asynchronous refill introduces policy lag (`> 2` gradient steps stale) that degrades KL-regularized reward convergence on real GPU training, the effective-update throughput gain can be offset by lower sample efficiency per update.
- **Short uniform reasoning traces:** If rollout lengths are short and tightly clustered (`max / mean < 1.3`), synchronous barrier idle shrinks and `sync_grpo` approaches `async_refill`.
- **Well-curated offline datasets:** If the prompt pool is already filtered to `0.2 <= p <= 0.8`, the curriculum router adds negligible incremental gain over `async_refill`.
