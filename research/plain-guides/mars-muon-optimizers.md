# Variance Reduction and Matrix Orthogonalization Clean Noisy Training Updates in MARS and Muon

- **Pinned Source:** `research/deep-surveys/mars-muon-optimizers.md`
- **Pinned Source SHA-256:** `b4372df8983ff01a51d04eebcbea28ea7df409d16b145beed4552780508c36c8`
- **Verification Lab:** `labs/lab13_mars_muon_optimizers.py`
- **Plane:** Plane 2C — Lifetime Cost, Data Limits & Updates
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Minibatch Jitter and Entry-by-Entry Scaling Slow Down Standard Model Optimizers

Why do standard training update rules waste steps when adjusting billions of numbers in a large language model?

During training, the model reads one small batch of text at a time and computes which direction should lower its prediction error. Because each batch is only a tiny sample of all text, that error direction jumps around with random noise.

Standard rules such as Adam and AdamW treat every single stored number on its own. They scale each entry one by one without looking at the rows and columns of the full weight grid (matrix). Random batch noise forces smaller step sizes, and ignoring grid structure slows progress across linked weights.

## Seven Everyday Optimization Terms Ground Variance Reduction and Matrix Updates

| Everyday Words | Technical Term | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Error direction | Gradient | The slope telling each stored number whether to move up or down to cut prediction error. |
| Small text sample | Minibatch | A small slice of training text used to compute one approximate error direction per step. |
| Random sample jitter | Stochastic gradient noise | Step-to-step fluctuation in the error direction caused by sampling different small batches. |
| One-by-one update rule | Scalar adaptive optimizer (Adam / AdamW) | An update rule that tracks moving averages for each individual stored number separately. |
| Noise-canceling momentum | Variance reduction (MARS) | A momentum update that subtracts step-to-step batch jitter to extract a cleaner error direction. |
| Balanced grid step | Matrix orthogonalization (Muon / MARS-M) | Reshaping a weight-grid update so all independent directions in the matrix move at balanced scales. |
| Keeping the same update family | Optimizer continuity | Using the same optimizer family in full fine-tuning as in pre-training to limit forgetting. |

## Five Whys Trace Slow Convergence to Noisy Minibatch Information

1. **Why do standard optimizers need so many training steps to lower language-modeling loss?**
   Because high batch-to-batch error jitter forces cautious step sizes, while per-entry scaling ignores how weight grids act together.
2. **Why does error jitter stay high during large-model pre-training?**
   Because each update sees only one minibatch of text rather than the full training set.
3. **Why does scaling each weight coordinate alone miss important structure?**
   Because linear layers multiply whole matrices, so directions across rows and columns have coupled scales that single-entry averages cannot separate.
4. **Why does combining MARS with Muon speed up convergence?**
   Because MARS cancels batch-to-batch noise in the momentum signal, and Muon orthogonalizes the resulting matrix update across spectral directions.
5. **Why is this a hard mathematical limit? (Fundamental Limit: `information`)**
   Each minibatch carries a noisy estimate of the true error slope across billions of coupled weights. Variance reduction extracts cleaner signal from noisy batches, while matrix orthogonalization uses spectral structure instead of noisy per-coordinate estimates.

## MARS-M Combines Noise-Canceling Momentum With Spectral Updates While Continuity Limits Forgetting

Three verified findings in `research/deep-surveys/mars-muon-optimizers.md` address minibatch noise, matrix structure, and post-training stability:

- **Variance-reduced pre-training (MARS, Yuan et al., arXiv:2411.10438v4):** Adapts variance-reduced momentum to large language model pre-training. By canceling stochastic gradient jitter across minibatches, it lowers loss faster than non-variance-reduced baselines.
- **Variance reduction plus matrix orthogonalization (MARS-M, arXiv:2510.21800, Oct 2025):** Combines MARS variance reduction with Muon matrix preconditioning. The paper proves a faster convergence rate to first-order stationary points than standard Muon and achieves lower language-modeling loss on downstream benchmarks.
- **Optimizer continuity (arXiv:2605.06654, May 2026):** Keep the pre-training optimizer family during full fine-tuning. Switching optimizers causes more catastrophic forgetting.
- **Zero-GPU lab (`labs/lab13_mars_muon_optimizers.py`):** Runs 120 noisy steps (`noise_std = 4.0`) on a 2×2 matrix starting at loss **8.0**. Plain noisy stochastic gradient descent ends at loss **0.5494**. Variance-reduced momentum with matrix orthogonalization (MARS-M style) ends at **0.5361**, a **1.02x** lower final loss.

| Optimizer Method | Handles Batch Noise? | Uses Matrix Structure? | Key Benefit | Key Tradeoff |
| :--- | :--- | :--- | :--- | :--- |
| Adam / AdamW | Partial (moving average) | No (entry-by-entry) | Simple, widely supported across training stacks. | Misses matrix spectral structure; stalls under noisy slopes. |
| MARS | Yes (variance reduction) | Depends on inner rule | Cuts minibatch jitter; drops loss faster than standard baselines. | Adds extra memory to store previous gradient states. |
| MARS-M (MARS + Muon) | Yes (variance reduction) | Yes (orthogonalized matrix) | Proven faster stationary convergence than Muon; lower LM loss. | Extra compute for orthogonalization; memory overhead at 100B+ scale unverified in source. |
| Optimizer continuity | N/A (policy choice) | Preserves pre-train geometry | Reduces catastrophic forgetting during full fine-tuning. | Restricts teams from freely swapping optimizers after pre-training. |

## Low-Noise Batches, Memory Overhead, or Fine-Tuning Swaps Can Falsify MARS-M Gains

Two measurable tests would falsify or limit the MARS-M advantage:

1. **Low-noise or memory-bound test:** Huge batches can make gradient noise tiny. Extra variance-reduction states can also shrink batch size and slow wall-clock time, erasing MARS-M gains.
2. **Fine-tuning swap test:** Suppose swapping from Muon to AdamW during full fine-tuning matches or beats keeping the same family on held-out tasks. That result would disprove optimizer continuity.

## Pinned Source Hashes and Unverified 100B+ Memory Bounds Gate Every Claim

- **Pinned Source:** `research/deep-surveys/mars-muon-optimizers.md`
- **Pinned Source SHA-256:** `b4372df8983ff01a51d04eebcbea28ea7df409d16b145beed4552780508c36c8`
- **Verification Lab:** `labs/lab13_mars_muon_optimizers.py`
- **What the source does not prove:** The source summarizes selected sections of arXiv abstracts and excerpts. It omits exact 100B+ memory-overhead ratios and distributed wall-clock speedups.
- **Governance Status:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. These gates stay closed until human review and external cluster runs confirm memory budgets.
