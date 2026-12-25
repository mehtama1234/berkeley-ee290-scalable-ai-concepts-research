# Compressed Latent Memory and Penalty-Free Routing Cut Serving Memory and Training Interference

- **Domain:** Berkeley EE290: Large-Scale AI
- **Primary Local Source:** `raw-material/frontier-sources/02-deepseek-v3-mla-moe-fp8.md` (SHA-256: `af85c13f2d4095ec30a4b65963d5eeaab8638dab11e82573342f0bf226f2a4fa`, `inspection_scope: selected_sections_read`)
- **Course Context Source:** `raw-material/auto-ingested/lecture4.txt` (Lecture 4: Architectures to Break Bottlenecks — Sparse Specialists, Latent key-value, and Sparse (or Hybrid) Long-Context; `SOURCE_URL: https://scalable-ai.eecs.berkeley.edu/F2026/assets/lecture_slides/lecture4.pdf`)
- **External Primary References Cited in Source:**
  - DeepSeek-V3 Technical Report: https://arxiv.org/abs/2412.19437 (DeepSeek-AI, Dec 2024 / Feb 2025)
  - DeepSeek-V3 Scaling Reflections: https://arxiv.org/html/2505.09343v1 (May 2025)
  - DeepSeek-V3.2: https://arxiv.org/abs/2512.02556 (Dec 2025)
- **review_status:** `draft_awaiting_meaning_review`
- **claims_allowed:** `false`

**Why do dense feed-forward layers, full past-word caches, and load-balancing loss penalties each stall large-model scaling—and how do compressed latent caches and out-of-graph bias nudges remove those walls?**

## 1. Problem Framing: Breaking FFN, key-value-Cache, and Specialist Routing Bottlenecks

As framed in UC Berkeley EE 290/194 Lecture 4 (`raw-material/auto-ingested/lecture4.txt`), scaling attention-based language models hits three distinct structural walls:

1. **FFN parameter & FLOPs dominance:** Dense feed-forward layers scale compute with every parameter on every word piece.
2. **key-value-cache memory & bandwidth bottleneck:** Long-context inference is bounded by the size of stored key-value arrays moved from off-chip main memory per generated word piece.
3. **Specialist load-balancing interference:** Traditional sparse-specialist training adds an auxiliary load-balancing loss to keep specialists evenly utilized, which competes with the primary language-modeling objective and degrades model capability.

## 2. Core Architectural & Training Changes

From `raw-material/frontier-sources/02-deepseek-v3-mla-moe-fp8.md`:

1. **Multi-head Latent Attention (MLA):** Compresses the key-value-cache representation into a shared low-rank latent vector, reducing key-value-cache storage and memory-bandwidth movement while preserving attention expressivity.
2. **DeepSeekMoE + Multi-Step Prediction (MTP):** Uses fine-grained sparse specialist computation (DeepSeekMoE) together with an MTP training objective that can also be repurposed for draft-and-verify decoding at inference time.
3. **Auxiliary-Loss-Free Load Balancing:** Replaces or avoids the capability-degrading auxiliary load-balancing loss term with an auxiliary-loss-free balancing mechanism for specialist routing.

## 3. Verified Compute & Budget Measurements

From `raw-material/frontier-sources/02-deepseek-v3-mla-moe-fp8.md`:

- **Pre-training efficiency (DeepSeek-V3):** **180K H800 GPU hours per trillion word pieces** (~3.7 days on 2,048 H800 GPUs).
- **Official DeepSeek-V3 training run breakdown:**
  - Pre-training: **2.664M H800 GPU hours**
  - Context extension: **119K H800 GPU hours**
  - Post-training: **5K H800 GPU hours**
  - Total: **2.788M H800 GPU hours** (~**$5.576M** at $2/GPU-hr, explicitly excluding prior R&D and ablations).
- **Post-training budget shift (DeepSeek-V3.2, Dec 2025):** Post-training compute budgets grew to **exceed 10% of pre-training cost** (up from ~0.2% in DeepSeek-V3), reflecting the rise of RL-heavy post-training.

## 4. Fundamental Limit & Evidence Boundaries

- **Fundamental Limit:** `incentive_or_proxy_gap` (for auxiliary-loss-free balancing, which removes the competing proxy penalty from the training objective) alongside `waiting_or_movement` (MLA shrinking key-value-cache data movement).
- **What the inspected source does not establish:** `raw-material/frontier-sources/02-deepseek-v3-mla-moe-fp8.md` is based on selected arXiv HTML excerpts; it does not include full ablation tables comparing MLA vs. GQA at every context length, nor does the $5.576M figure include prior R&D, architecture search, and failed ablation runs.
