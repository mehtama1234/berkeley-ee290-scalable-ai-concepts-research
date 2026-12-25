# Variance Reduction and Matrix Orthogonalization Cut Minibatch Gradient Noise

- **Domain:** `berkeley-ee290-scalable-ai-concepts-research`
- **Primary Local Source:** `raw-material/frontier-sources/04-mars-muon-optimizers.md` (SHA-256: `37f4acd753686619c3fb770dc95bc77a50dbbd227c701fc9079cf3b7442c20fa`, `inspection_scope: selected_sections_read`)
- **Course Context Source:** `raw-material/auto-ingested/syllabus-f2026.txt` (Syllabus explicitly highlights emerging optimizers including Muon and SOAP; L10 Modern Optimizers, L11 MARS Lecture)
- **External Primary References Cited in Source:**
  - MARS: Unleashing the Power of Variance Reduction for Training Large Models (Yuan et al.): https://arxiv.org/html/2411.10438v4 (Nov 2024 / Sep 2025)
  - MARS-M: When Variance Reduction Meets Matrices: https://arxiv.org/abs/2510.21800 (Oct 2025)
  - Benchmarking Optimizers for LLM Pretraining: https://arxiv.org/html/2509.01440v1 (Sep 2025)
  - Optimizer Continuity Finding: arXiv:2605.06654 (May 2026)
- **review_status:** `draft_awaiting_meaning_review`
- **claims_allowed:** `false`

**Why do coordinate-wise scalar optimizers waste steps on noisy minibatches and ill-conditioned weight matrices, and how do variance reduction and matrix orthogonalization fix both?**

## 1. Problem Framing: Why Scalar Adaptive Optimizers Stall on Minibatch Noise

Standard adaptive scalar optimizers such as Adam and AdamW estimate first and second moments coordinate-by-coordinate. As documented in `raw-material/frontier-sources/04-mars-muon-optimizers.md`, they suffer from two limitations during large-scale language model pre-training:

1. **Random-batch gradient noise across minibatches:** High gradient variance forces smaller step sizes and slows convergence.
2. **Coordinate-wise scaling ignores matrix structure:** Treating each weight entry independently misses the spectral/orthogonal structure of linear-layer weight matrices.

## 2. Core Algorithmic Changes: Variance Reduction Meets Matrix Orthogonalization

From `raw-material/frontier-sources/04-mars-muon-optimizers.md`:

1. **MARS (Yuan et al.):** Adapts variance-reduced momentum to large-scale language model pre-training, reducing random-batch gradient noise across minibatches and achieving faster loss reduction than standard non-variance-reduced baselines.
2. **MARS-M (Oct 2025):** Combines MARS-style variance reduction with **Muon**—a matrix-based preconditioned optimizer that orthogonalizes weight-matrix updates rather than scaling coordinates independently.
3. **Optimizer Continuity (May 2026, arXiv:2605.06654):** Full weight adaptation with the **same optimizer family** used during pre-training exhibits less catastrophic forgetting than switching optimizers.

## 3. Verified Claims & Theoretical Guarantees

From `raw-material/frontier-sources/04-mars-muon-optimizers.md`:

- **MARS-M convergence:** Proves an improved convergence rate to first-order stationary points over standard Muon.
- **Empirical language modeling:** Achieves lower language-modeling loss across downstream benchmarks compared to baselines.
- **Post-training stability:** Maintaining optimizer family continuity from pre-training to full weight adaptation reduces catastrophic forgetting.

## 4. Fundamental Limit & Evidence Boundaries

- **Fundamental Limit:** `information` — variance reduction extracts a cleaner gradient signal from noisy minibatches, while matrix orthogonalization uses spectral structure across weights rather than noisy per-coordinate estimates.
- **What the inspected source does not establish:** `raw-material/frontier-sources/04-mars-muon-optimizers.md` is a selected-sections summary of arXiv abstracts and excerpts; it does not report exact memory-overhead ratios of storing variance-reduction states at 100B+ parameter scales or wall-clock speedups under every distributed parallelism scheme.
