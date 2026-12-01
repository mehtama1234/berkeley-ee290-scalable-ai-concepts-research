# Frontier Source 01: GPU Roofline, FlashAttention & SonicMoE IO/Tile Optimizations

- **Primary URLs:**
  - SonicMoE (ICLR 2026): https://arxiv.org/abs/2512.14080 (Guo, Mishra, Cheng, Stoica, Tri Dao, Dec 2025 / Mar 2026)
  - Codebase: https://github.com/Dao-AILab/sonic-moe
  - Course Link: L2/L3 (All About Performance), L6 (FlashAttention + SonicMoE); Mayank Mishra is a GSI of UC Berkeley EE 290/194 Fall 2026.
- **Inspection Scope:** `selected_sections_read` (verified arXiv abstract and HTML excerpt)

## Verified Claims & Numbers
1. **Memory-Efficient Activation & IO Overlap:** SonicMoE computes forward and backward passes of Mixture-of-Experts (MoE) layers with minimal activation caching and overlaps HBM memory IO with tensor-core computation.
2. **Tile-Aware Token Rounding:** Minimizes wasted compute from zero-padding in Grouped GEMM kernels under high MoE sparsity.
3. **Hopper (H100) Measurements:** Reduces activation memory by **45%** and achieves **1.86x compute throughput** compared to ScatterMoE's BF16 kernel on a fine-grained 7B MoE. On **64 H100s**, SonicMoE reaches **213 billion tokens/day** (comparable to ScatterMoE's **225 billion tokens/day on 96 H100s**) using FSDP-2.
4. **Blackwell Measurements:** Achieves **25% forward** and **15% backward** relative speedup over a DeepGEMM baseline on OLMoE-sized 7B MoE models.
5. **High-Sparsity Token Rounding:** Yields an additional **1.16x kernel speedup** over vanilla top-K routing while preserving downstream quality on Hopper GPUs.
