# Frontier Source 04: Pre-Training Optimizers — MARS & MARS-M Variance Reduction + Matrix Preconditioning

- **Primary URLs:**
  - MARS: Unleashing the Power of Variance Reduction for Training Large Models (Yuan et al.): https://arxiv.org/html/2411.10438v4 (Nov 2024 / Sep 2025)
  - MARS-M: When Variance Reduction Meets Matrices: https://arxiv.org/abs/2510.21800 (Oct 2025)
  - Benchmarking Optimizers for LLM Pretraining: https://arxiv.org/html/2509.01440v1 (Sep 2025)
  - Course Link: L10 (Modern Optimizers), L11 (MARS Lecture).
- **Inspection Scope:** `selected_sections_read` (verified arXiv abstracts and excerpts)

## Verified Claims & Numbers
1. **Why Variance Reduction Matters:** Standard adaptive scalar optimizers (Adam/AdamW) suffer from high stochastic gradient noise across minibatches, limiting step sizes and convergence speed during LLM pre-training.
2. **MARS (Yuan et al.):** Adapts variance-reduced momentum to large-scale language model pre-training, demonstrating faster loss reduction than standard non-variance-reduced baselines.
3. **MARS-M (Oct 2025):** Combines MARS-style variance reduction with **Muon** (a matrix-based preconditioned optimizer that orthogonalizes weight-matrix updates rather than scaling coordinates independently). Proves an improved convergence rate to first-order stationary points over standard Muon and achieves lower language-modeling loss across downstream benchmarks.
4. **Optimizer Continuity Finding (May 2026, arXiv:2605.06654):** Full fine-tuning with the same optimizer family used during pre-training exhibits less catastrophic forgetting than switching optimizers.
