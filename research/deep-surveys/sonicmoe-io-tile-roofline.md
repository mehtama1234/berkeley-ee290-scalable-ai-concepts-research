# Deep Survey: SonicMoE IO-Aware Kernel Overlap & Tile-Aware Token Rounding

- **Domain:** `berkeley-ee290-scalable-ai-concepts-research`
- **Primary Local Source:** `raw-material/frontier-sources/01-sonicmoe-io-tile-roofline.md` (SHA-256: `bf99222ec5c4885b7c5659db97cd5c0e75544ecb3db57be743601238ec6f85f0`, `inspection_scope: selected_sections_read`)
- **Course Context Source:** `raw-material/auto-ingested/lecture6.txt` (Lecture 6: Attention and MoE Kernels — FlashAttention, Context Parallelism, and SonicMoE; `SOURCE_URL: https://scalable-ai.eecs.berkeley.edu/F2026/assets/lecture_slides/lecture6.pdf`)
- **External Primary References Cited in Source:**
  - SonicMoE (ICLR 2026): https://arxiv.org/abs/2512.14080 (Guo, Mishra, Cheng, Stoica, Tri Dao, Dec 2025 / Mar 2026)
  - Codebase: https://github.com/Dao-AILab/sonic-moe

---

## 1. Problem Framing: Why Sparse MoE Layers Stall on Memory & Padding

As covered in UC Berkeley EE 290/194 Lecture 6 (`raw-material/auto-ingested/lecture6.txt`), modern GPU kernels are often constrained by HBM traffic rather than raw arithmetic throughput—just as materialized attention writes and rereads an $L \times L$ score matrix ($128\text{ GiB}$ for one layer at $L = 32{,}768$ across 64 BF16 heads), naive Mixture-of-Experts (MoE) kernels suffer from two compounding hardware bottlenecks:

1. **Activation caching & HBM traffic:** Storing intermediate expert activations for backward passes consumes large amounts of GPU HBM, and un-overlapped memory loads stall tensor cores.
2. **Zero-padding waste in Grouped GEMM:** Under high MoE sparsity, routing assigns uneven, small token counts to individual experts. Grouped GEMM kernels pad each expert's token batch to hardware tile boundaries, turning sparse routing into wasted matrix-multiply cycles on zeros.

## 2. Core Design Changes in SonicMoE

From `raw-material/frontier-sources/01-sonicmoe-io-tile-roofline.md`:

1. **Memory-Efficient Activation & IO Overlap:** SonicMoE computes forward and backward passes of MoE layers with minimal activation caching and overlaps HBM memory IO with tensor-core computation.
2. **Tile-Aware Token Rounding:** Instead of padding arbitrary per-expert token counts with zeros, SonicMoE applies tile-aware token rounding to align routed token counts with hardware tile sizes, minimizing wasted compute in Grouped GEMM kernels under high MoE sparsity.

## 3. Verified Measurements & Benchmarks

From `raw-material/frontier-sources/01-sonicmoe-io-tile-roofline.md`:

- **Hopper (H100) Kernel & Cluster Throughput:**
  - Reduces activation memory by **45%** compared to ScatterMoE's BF16 kernel on a fine-grained 7B MoE.
  - Achieves **1.86x compute throughput** compared to ScatterMoE's BF16 kernel on a fine-grained 7B MoE.
  - On **64 H100s** using FSDP-2, SonicMoE reaches **213 billion tokens/day**, comparable to ScatterMoE's **225 billion tokens/day on 96 H100s**.
- **Blackwell Measurements:**
  - Achieves **25% forward** and **15% backward** relative speedup over a DeepGEMM baseline on OLMoE-sized 7B MoE models.
- **High-Sparsity Token Rounding:**
  - Yields an additional **1.16x kernel speedup** over vanilla top-K routing while preserving downstream quality on Hopper GPUs.

## 4. Fundamental Limit & Evidence Boundaries

- **Fundamental Limit:** `waiting_or_movement` — the design reduces HBM activation traffic/caching and eliminates idle waiting/wasted tile cycles on padded zeros.
- **What the inspected source does not establish:** `raw-material/frontier-sources/01-sonicmoe-io-tile-roofline.md` is a selected-sections summary of the arXiv abstract and HTML excerpt; it does not provide full layer-by-layer microbenchmarks across all sequence lengths, expert counts ($E$), or inter-node AllToAll network topologies beyond the reported 64-H100 FSDP-2 run.
