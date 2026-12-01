# Frontier Source 02: DeepSeek-V3 & V3.2 — MLA, DeepSeekMoE, FP8 & Auxiliary-Loss-Free Balancing

- **Primary URLs:**
  - DeepSeek-V3 Technical Report: https://arxiv.org/abs/2412.19437 (DeepSeek-AI, Dec 2024 / Feb 2025)
  - DeepSeek-V3 Scaling Reflections: https://arxiv.org/html/2505.09343v1 (May 2025)
  - DeepSeek-V3.2: https://arxiv.org/abs/2512.02556 (Dec 2025)
  - Course Link: L4 (MoE, Sparse & Long-Context Architectures), L5 (Parallelism Strategies).
- **Inspection Scope:** `selected_sections_read` (verified arXiv HTML excerpts)

## Verified Claims & Numbers
1. **Architecture:** Adopts Multi-head Latent Attention (MLA) to compress KV cache representation and DeepSeekMoE for sparse expert computation, plus a Multi-Token Prediction (MTP) objective usable for speculative decoding at inference time.
2. **Auxiliary-Loss-Free Load Balancing:** Introduces an auxiliary-loss-free balancing mechanism that avoids the capability degradation caused by traditional auxiliary load-balancing loss terms in MoE routing.
3. **Training Compute & Cost (DeepSeek-V3):** Pre-training requires **180K H800 GPU hours per trillion tokens** (~3.7 days on 2,048 H800 GPUs). Total official training run uses **2.664M GPU hours** (pre-training) + **119K GPU hours** (context extension) + **5K GPU hours** (post-training) = **2.788M H800 GPU hours** (~**$5.576M** at $2/GPU-hr, explicitly excluding prior R&D and ablations).
4. **Post-Training Budget Shift (DeepSeek-V3.2, Dec 2025):** Notes that post-training compute budgets have grown to **exceed 10% of pre-training cost** (compared to ~0.2% in V3), reflecting the rise of RL-heavy post-training.
