# Frontier Source 03: Inference-Optimal & Test-Time Scaling Laws (Beyond Chinchilla)

- **Primary URLs:**
  - Beyond Chinchilla-Optimal: Accounting for Inference in Language Model Scaling Laws (Sardana et al.): https://arxiv.org/abs/2401.00448 (Dec 2023 / Apr 2025)
  - Test-Time Scaling Makes Overtraining Compute-Optimal (T2 Scaling Laws): https://arxiv.org/html/2604.01411v1 (Apr 2026)
  - Course Link: L1 (Chinchilla), L8 (Pre-Training Scaling), L18 (Inference Economics).
- **Inspection Scope:** `selected_sections_read` (verified arXiv abstract and HTML excerpts)

## Verified Claims & Numbers
1. **Chinchilla Training-Only Optimum:** Hoffmann et al. (2022) prescribes roughly **D = 20N** (20 training tokens per parameter) to minimize loss under a fixed training FLOPs budget.
2. **Inference-Aware Overtraining (Sardana et al.):** When accounting for high serving demand (~1B requests), total lifecycle cost is minimized by training **smaller models for far more tokens** than Chinchilla-optimal; 47 validation runs confirm quality continues improving up to **10,000 tokens per parameter**, though naive extrapolation from low token/parameter ratios overestimates gains at extreme overtraining.
3. **Test-Time Scaling Joint Optimization (T2, Apr 2026):** Extends Chinchilla to jointly optimize model size `N`, dataset size `D`, and repeated test-time samples `k` (`pass@k`) across >100 models and 12 compute levels. Under fixed training + inference budgets (`C_train = 2.56e19`, `C_inf = 2e9` FLOPs), Chinchilla-optimal models exhibit non-monotonic scaling when inference-corrected, whereas smaller overtrained models consistently outperform across all 8 tested tasks and persist after post-training.
