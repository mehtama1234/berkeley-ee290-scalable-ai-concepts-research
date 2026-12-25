# Cleaning Noisy Training Steps and Balancing Every Direction Cuts Learning Cost

- **Pinned Source:** `research/deep-surveys/mars-muon-optimizers.md`
- **Pinned Source SHA-256:** `2019af5ac6b80231425bf6743be5b1a738f330521cce49e48ad40a979fcf7990`
- **Verification Lab:** `labs/lab13_mars_muon_optimizers.py`
- **Plane:** Plane 2C — Lifetime Cost, Data Limits & Updates
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Shaky Small Samples and One-by-One Weight Adjustments Slow Down Learning

Why do standard update rules waste so many steps while adjusting billions of stored numbers inside a language model?

During training, a model reads one small slice of text at a time. It then measures which direction to nudge its stored numbers to lower prediction error.

Because each small slice is only a tiny sample of all text, that error direction jumps around randomly from step to step.

Standard update rules (Adam and AdamW) adjust every stored number one by one. They ignore how numbers arranged in a shared table (matrix) pull on one another.

Random sample jitter forces cautious tiny steps. Meanwhile, ignoring table-wide coupling slows progress along directions where several numbers must move together.

## Everyday Words to Formal Engineering Names

| Everyday Words | Formal Engineering Name | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Error direction | Gradient | The slope telling each stored number whether to move up or down to cut prediction error. |
| Small text slice | Minibatch | A small sample of training text used to compute one approximate error direction per step. |
| Step-to-step sample jitter | Stochastic gradient noise | Random fluctuation in the error direction caused by drawing different small text slices. |
| One-by-one update rule | Scalar adaptive optimizer (Adam / AdamW) | An update rule that tracks moving averages for each individual stored number separately. |
| Noise-canceling momentum | Variance reduction (MARS) | A momentum rule that subtracts step-to-step sample jitter to recover a cleaner error direction. |
| Balanced table update | Matrix orthogonalization (Muon / MARS-M) | Reshaping a table of weight updates so every independent direction moves at a balanced scale. |
| Keeping one update family | Optimizer continuity | Reusing the pre-training update family during full fine-tuning to limit forgetting of earlier skills. |

## Five Whys Tracing Slow Learning Back to Noisy Sample Information

1. **Why do standard update rules need so many steps to shrink prediction error?**
   High step-to-step jitter forces small, cautious moves, while one-by-one scaling misses how numbers inside a shared weight table interact.
2. **Why does the measured error direction jump around so much between steps?**
   Each training step inspects only one small text slice rather than the full collection of training text.
3. **Why does adjusting each stored number alone miss important learning directions?**
   Model layers multiply entire rows and columns at once, so coupled directions have uneven scales that single-number averages cannot separate.
4. **Why does pairing noise-canceling momentum with balanced table updates speed up learning?**
   Subtracting past sample jitter cleans the update direction first, and balancing table directions stops steep slopes from drowning out subtle ones.
5. **Why is this a hard limit rather than a minor software bug? (Fundamental Limit: `information`)**
   Each small slice carries only a noisy estimate of the true error slope across billions of coupled numbers. Noise-canceling steps extract cleaner signal from those slices, while balanced table updates use shared structure instead of noisy single-entry guesses.

## Noise-Canceling Steps, Balanced Grid Updates, and Keeping One Update Family

Three verified findings in `research/deep-surveys/mars-muon-optimizers.md` address sample jitter, table-wide coupling, and later-stage forgetting:

- **Noise-canceling momentum (MARS, Yuan et al., arXiv:2411.10438v4):** Brings jitter-canceling momentum to large language model training. By subtracting step-to-step sample noise, it lowers prediction error faster than standard rules without noise cancellation.
- **Noise cancellation plus balanced table updates (MARS-M, arXiv:2510.21800, Oct 2025):** Pairs noise-canceling momentum with balanced table reshaping (Muon). The paper proves faster convergence to flat low-error points than balanced table updates alone, with lower language error on benchmarks.
- **Keeping one update family (arXiv:2605.06654, May 2026):** Teams should keep the same update family during full follow-up tuning as in initial training. Switching update families causes heavier forgetting of earlier skills.
- **Offline verification (`labs/lab13_mars_muon_optimizers.py`):** Runs 120 noisy steps (`noise_std = 4.0`) on a 2x2 weight table starting at error **8.0**. Plain noisy stepping ends at **0.5494**. Noise-canceling momentum with balanced table updates ends at **0.5361**, a **1.02x** lower final error.

| Update Method | Cancels Sample Jitter? | Uses Full Table Shape? | Measured Benefit | Concrete Tradeoff |
| :--- | :--- | :--- | :--- | :--- |
| One-by-one rule (Adam / AdamW) | Partial (moving average) | No (entry-by-entry) | Simple and supported across every training stack. | Misses table-wide structure; stalls under noisy slopes. |
| Noise-canceling momentum (MARS) | Yes (variance reduction) | Depends on inner rule | Cuts sample jitter; lowers error faster than standard baselines. | Uses extra chip memory to hold past error states. |
| Noise-canceling + balanced table (MARS-M) | Yes (variance reduction) | Yes (orthogonalized table) | Proven faster stationary convergence than Muon; lower language error. | Adds reshaping math; memory overhead at huge model sizes is unverified in source. |
| Keeping one update family | Not applicable (policy) | Preserves earlier geometry | Reduces forgetting of earlier skills during full fine-tuning. | Restricts teams from swapping update rules after initial training. |

## When Clean Batches, Extra Memory, or Swapping Update Rules Breaks This Advantage

Two measurable tests would disprove or erase these gains:

1. **Clean-batch or memory-pinch test:** Huge text slices can make sample jitter tiny. Extra saved states can also shrink slice size and slow total runtime, erasing the gain.
2. **Update-swap test:** Suppose switching from balanced table updates to a one-by-one rule during full follow-up tuning matches or beats keeping the same family on held-out tests. That outcome would disprove keeping one update family.

## Evidence Boundaries and Review Gates

- **Pinned Source:** `research/deep-surveys/mars-muon-optimizers.md`
- **Pinned Source SHA-256:** `2019af5ac6b80231425bf6743be5b1a738f330521cce49e48ad40a979fcf7990`
- **Verification Lab:** `labs/lab13_mars_muon_optimizers.py`
- **What the source does not prove:** The source summarizes selected sections of public research abstracts and excerpts. It omits exact memory-overhead ratios at 100-billion-plus scale and multi-server wall-clock speedups.
- **Governance Status:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. These gates stay closed until human review and external cluster runs confirm memory budgets.
