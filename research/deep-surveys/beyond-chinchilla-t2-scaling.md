# Accounting for Serving and Repeated Test-Time Attempts Shifts Optimal Training Toward Smaller, Longer-Trained Models

- **Domain:** `berkeley-ee290-scalable-ai-concepts-research`
- **Primary Local Source:** `raw-material/frontier-sources/03-beyond-chinchilla-t2-scaling.md` (SHA-256: `146c76d0fdd8d5ba59b78404a4b694dbefce643dcd7b00e227ad09036bf334fa`, `inspection_scope: selected_sections_read`)
- **Course Context Source:** `raw-material/auto-ingested/lecture8.txt` (Lecture 8: Introduction to Pre-Training — Objective, compute budgets, and training stability; `SOURCE_URL: https://scalable-ai.eecs.berkeley.edu/F2026/assets/lecture_slides/lecture8.pdf`)
- **External Primary References Cited in Source:**
  - Beyond Chinchilla-Optimal: Accounting for Inference in Language Model Scaling Laws (Sardana et al.): https://arxiv.org/abs/2401.00448 (Dec 2023 / Apr 2025)
  - Test-Time Scaling Makes Overtraining Compute-Optimal (T2 Scaling Laws): https://arxiv.org/html/2604.01411v1 (Apr 2026)
- **review_status:** `draft_awaiting_meaning_review`
- **claims_allowed:** `false`

**Why does picking model size solely to minimize pre-training compute waste total lifecycle compute once serving demand and repeated test-time sampling are included?**

## 1. Problem Framing: Why Training-Only Scaling Laws Misallocate Lifecycle Compute

Classical Chinchilla scaling (Hoffmann et al., 2022) minimizes pre-training loss under a fixed training FLOPs budget, prescribing roughly $D = 20N$ (20 training word pieces per parameter). However, as noted in `raw-material/frontier-sources/03-beyond-chinchilla-t2-scaling.md`, real-world deployments pay inference FLOPs on every served request and, increasingly, on repeated test-time sampling (`pass@k`). Optimizing training FLOPs alone ignores the dominant recurring cost of serving a larger parameter count $N$.

## 2. Core Changes: Inference-Aware Overtraining & Joint T2 Optimization

From `raw-material/frontier-sources/03-beyond-chinchilla-t2-scaling.md`:

1. **Inference-Aware Overtraining (Sardana et al.):** When accounting for high serving demand (~1B requests), total lifecycle cost (training + inference) is minimized by training **smaller models for far more word pieces** than the $D = 20N$ Chinchilla ratio. Across **47 validation runs**, model quality continues improving up to **10,000 word pieces per parameter**, though naive extrapolation from low word-per-parameter ratios overestimates gains at extreme overtraining.
2. **Test-Time Scaling Joint Optimization (T2 Scaling Laws, Apr 2026):** Extends Chinchilla to jointly optimize model size $N$, training dataset size $D$, and repeated test-time samples $k$ (`pass@k`) across **>100 models** and **12 compute levels**.

## 3. Verified Measurements & Findings

From `raw-material/frontier-sources/03-beyond-chinchilla-t2-scaling.md`:

- Under fixed training + inference budgets ($C_{\text{train}} = 2.56 \times 10^{19}$, $C_{\text{inf}} = 2 \times 10^9$ FLOPs), **Chinchilla-optimal models exhibit non-monotonic scaling** when inference-corrected.
- Smaller, overtrained models **consistently outperform** across all **8 tested tasks**, and this advantage **persists after post-training**.

## 4. Fundamental Limit & Evidence Boundaries

- **Fundamental Limit:** `boundary_constraint` — under a joint lifecycle budget constraint (training + serving + test-time sampling), shifting training steps into a smaller parameter budget relaxes the per-request inference cost wall.
- **What the inspected source does not establish:** `raw-material/frontier-sources/03-beyond-chinchilla-t2-scaling.md` is a selected-sections summary; it does not provide the exact fitted power-law exponents for every task, nor does it guarantee that quality gains continue linearly past 10,000 word pieces per parameter without data-quality saturation.
