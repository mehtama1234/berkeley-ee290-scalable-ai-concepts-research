# berkeley-ee290-scalable-ai-concepts-research — MARS & MARS-M Variance Reduction + Matrix Preconditioning

# Deep Survey: Pre-Training Optimizers — MARS & MARS-M Variance Reduction + Matrix Preconditioning

- **Domain:** `berkeley-ee290-scalable-ai-concepts-research`
- **Primary Local Source:** `raw-material/frontier-sources/04-mars-muon-optimizers.md` (SHA-256: `37f4acd753686619c3fb770dc95bc77a50dbbd227c701fc9079cf3b7442c20fa`, `inspection_scope: selected_sections_read`)
- **Course Context Source:** `raw-material/auto-ingested/syllabus-f2026.txt` (Syllabus explicitly highlights emerging optimizers including Muon and SOAP; L10 Modern Optimizers, L11 MARS Lecture)
- **External Primary References Cited in Source:**
  - MARS: Unleashing the Power of Variance Reduction for Training Large Models (Yuan et al.): https://arxiv.org/html/2411.10438v4 (Nov 2024 / Sep 2025)
  - MARS-M: When Variance Reduction Meets Matrices: https://arxiv.org/abs/2510.21800 (Oct 2025)
  - Benchmarking Optimizers for LLM Pretraining: https://arxiv.org/html/2509.01440v1 (Sep 2025)
  - Optimizer Continuity Finding: arXiv:2605.06654 (May 2026)

---

## 1. Problem Framing: Why Scalar Adaptive Optimizers Stall on Minibatch Noise

Standard adaptive scalar optimizers such as Adam and AdamW estimate first and second moments coordinate-by-coordinate. As documented in `raw-material/frontier-sources/04-mars-muon-optimizers.md`, they suffer from two limitations during large-scale language model pre-training:

1. **Stochastic gradient noise across minibatches:** High gradient variance forces smaller step sizes and slows convergence.
2. **Coordinate-wise scaling ignores matrix structure:** Treating each weight entry independently misses the spectral/orthogonal structure of linear-layer weight matrices.

## 2. Core Algorithmic Changes: Variance Reduction Meets Matrix Orthogonalization

From `raw-material/frontier-sources/04-mars-muon-optimizers.md`:

1. **MARS (Yuan et al.):** Adapts variance-reduced momentum to large-scale language model pre-training, reducing stochastic gradient noise across minibatches and achieving faster loss reduction than standard non-variance-reduced baselines.
2. **MARS-M (Oct 2025):** Combines MARS-style variance reduction with **Muon**—a matrix-based preconditioned optimizer that orthogonalizes weight-matrix updates rather than scaling coordinates independently.
3. **Optimizer Continuity (May 2026, arXiv:2605.06654):** Full fine-tuning with the **same optimizer family** used during pre-training exhibits less catastrophic forgetting than switching optimizers.

## 3. Verified Claims & Theoretical Guarantees

From `raw-material/frontier-sources/04-mars-muon-optimizers.md`:

- **MARS-M convergence:** Proves an improved convergence rate to first-order stationary points over standard Muon.
- **Empirical language modeling:** Achieves lower language-modeling loss across downstream benchmarks compared to baselines.
- **Post-training stability:** Maintaining optimizer family continuity from pre-training to full fine-tuning reduces catastrophic forgetting.

## 4. Fundamental Limit & Evidence Boundaries

- **Fundamental Limit:** `information` — variance reduction extracts a cleaner gradient signal from noisy minibatches, while matrix orthogonalization uses spectral structure across weights rather than noisy per-coordinate estimates.
- **What the inspected source does not establish:** `raw-material/frontier-sources/04-mars-muon-optimizers.md` is a selected-sections summary of arXiv abstracts and excerpts; it does not report exact memory-overhead ratios of storing variance-reduction states at 100B+ parameter scales or wall-clock speedups under every distributed parallelism scheme.

---

# MARS & MARS-M Variance Reduction + Matrix Preconditioning

> **Status:** `draft_awaiting_meaning_review` · `claims_allowed: false` · **Everyday words:** noise, clue, step, table, steady

## Layer 1 — Everyday Puzzle & Plain Answer
**Puzzle:** Why does adjusting every knob one by one on noisy clues waste steps compared to cleaning the clues and steering whole tables together?

Small data batches give noisy clues about which way to adjust weights, forcing careful, slow steps. Cleaning out batch-to-batch noise keeps the signal steady, and steering a whole weight table together respects how rows and columns interact. Combining both reaches lower error in fewer steps. This changes the answer whenever batch noise is high and layers act as coupled tables, not tiny single numbers.

## 5-Rung Why-Ladder (Fundamental Limit: `information`)
1. **What changed:** MARS introduces variance-reduced momentum to LLM pre-training, and MARS-M combines that variance reduction with Muon's matrix orthogonalization of weight updates.
2. **Why it helps:** Variance reduction cancels minibatch gradient noise across consecutive steps so step directions carry cleaner signal, while matrix orthogonalization preconditions updates across the full 2D weight matrix rather than scaling each scalar coordinate independently.
3. **Why that matters:** It extracts higher signal-to-noise information from each minibatch, yielding a provably faster convergence rate to first-order stationary points over standard Muon and lower language-modeling loss.
4. **Simple picture:** Instead of steering a sailboat by jerking each rope separately every time a random wave hits, you average out the wave jitter and turn the whole sail frame smoothly together.
5. **What would disprove it:** If removing variance reduction or replacing matrix orthogonalization with coordinate-wise Adam scaling matches MARS-M's convergence rate and validation loss at equal step budgets, the explanation is false.

## Layer 2 — Familiar Example, Break Point & Transfer Check
- **Familiar situation:** A sound engineer adjusts 100 individual sliders blindly after hearing one noisy 2-second clip, versus averaging several clips first and adjusting linked channel groups together.
- **Where the analogy breaks:** An audio mixer's channel groups are chosen by a human for acoustics, whereas Muon orthogonalizes updates mathematically using the singular-value structure of the weight matrix.
- **Boundary / counterexample:** Variance reduction adds optimizer state overhead, and switching to a different optimizer family during full fine-tuning increases catastrophic forgetting compared to keeping pre-training optimizer continuity.
- **Transfer puzzle:** A robotics team trains a walking controller on bumpy simulated terrain using small noisy batches, then fine-tunes it on flat indoor floors with a completely different update rule. *Why does variance-reduced matrix steering help during initial training, and what risk arises from switching update rules during fine-tuning?*
  - *Strong answer:* Explains that variance reduction filters out bumpy batch noise and matrix steering coordinates coupled joints/weights, while switching optimizer families during fine-tuning increases forgetting of earlier skills.
  - *Common misconception:* Assumes any optimizer can be swapped freely after pre-training with no effect on retained capabilities.

## Layer 3 — Technical Names & Provenance
- **Technical names:** **Variance-Reduced Momentum (MARS)** (cleaning out batch-to-batch noise so update clues stay steady), **Matrix Orthogonalization (Muon)** (steering a whole weight table together instead of one entry at a time), **Optimizer Continuity** (using the same steering rule in fine-tuning as in pre-training)
- **Source:** `raw-material/frontier-sources/04-mars-muon-optimizers.md` (SHA-256: `37f4acd753686619…`)
- **What proof does not establish:** Selected-sections summary does not report exact memory-overhead ratios at 100B+ scale or wall-clock speedups across all distributed parallelism topologies.
