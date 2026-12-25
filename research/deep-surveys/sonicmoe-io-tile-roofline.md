# Overlapping Memory IO and Rounding Routed Counts to Tile Boundaries Cuts Sparse Specialist Waste

- **Domain:** Berkeley EE290: Large-Scale AI
- **Primary Local Source:** `raw-material/frontier-sources/01-sonicmoe-io-tile-roofline.md` (SHA-256: `bf99222ec5c4885b7c5659db97cd5c0e75544ecb3db57be743601238ec6f85f0`, `inspection_scope: selected_sections_read`)
- **Course Context Source:** `raw-material/auto-ingested/lecture6.txt` (Lecture 6: Attention and Specialist Routines — on-chip fast memory-Tiled Attention, Context Parallelism, and SonicMoE; `SOURCE_URL: https://scalable-ai.eecs.berkeley.edu/F2026/assets/lecture_slides/lecture6.pdf`)
- **External Primary References Cited in Source:**
  - SonicMoE (ICLR 2026): https://arxiv.org/abs/2512.14080 (Guo, Mishra, Cheng, Stoica, Tri Dao, Dec 2025 / Mar 2026)
  - Codebase: https://github.com/Dao-AILab/sonic-moe
- **review_status:** `draft_awaiting_meaning_review`
- **claims_allowed:** `false`

**Why do sparse specialist layers waste matrix-multiply cycles on padded zeros and stall on off-chip activation caching, and how do IO overlap and tile-aware rounding recover throughput?**

## 1. Problem Framing: Why Sparse Specialist Layers Stall on Memory & Padding

As covered in UC Berkeley EE 290/194 Lecture 6 (`raw-material/auto-ingested/lecture6.txt`), modern GPU routines are often constrained by off-chip main memory data movement rather than raw arithmetic throughput—just as materialized attention writes and rereads an $L \times L$ score matrix ($128\text{ GiB}$ for one layer at $L = 32{,}768$ across 64 BF16 heads), naive sparse-specialist routines suffer from two compounding hardware bottlenecks:

1. **Activation caching & off-chip main memory data movement:** Storing intermediate specialist activations for backward passes consumes large amounts of GPU off-chip main memory, and un-overlapped memory loads stall matrix-multiply units.
2. **Zero-padding waste in Grouped GEMM:** Under high sparsity, routing assigns uneven, small word counts to individual specialists. Grouped GEMM routines pad each specialist's batch to hardware tile boundaries, turning sparse routing into wasted matrix-multiply cycles on zeros.

## 2. Core Design Changes in SonicMoE

From `raw-material/frontier-sources/01-sonicmoe-io-tile-roofline.md`:

1. **Memory-Efficient Activation & IO Overlap:** SonicMoE computes forward and backward passes of sparse specialist layers with minimal activation caching and overlaps off-chip main memory memory IO with matrix-multiply computation.
2. **Tile-Aware Word Rounding:** Instead of padding arbitrary per-specialist word counts with zeros, SonicMoE applies tile-aware rounding to align routed counts with hardware tile sizes, minimizing wasted compute in Grouped GEMM routines under high sparsity.

## 3. Verified Measurements & Benchmarks

From `raw-material/frontier-sources/01-sonicmoe-io-tile-roofline.md`:

- **Hopper (H100) Routine & Cluster Throughput:**
  - Reduces activation memory by **45%** compared to ScatterMoE's BF16 routine on a fine-grained 7B specialist model.
  - Achieves **1.86x compute throughput** compared to ScatterMoE's BF16 routine on a fine-grained 7B specialist model.
  - On **64 H100s** using FSDP-2, SonicMoE reaches **213 billion word pieces/day**, comparable to ScatterMoE's **225 billion word pieces/day on 96 H100s**.
- **Blackwell Measurements:**
  - Achieves **25% forward** and **15% backward** relative speedup over a DeepGEMM baseline on OLMoE-sized 7B specialist models.
- **High-Sparsity Word Rounding:**
  - Yields an additional **1.16x routine speedup** over vanilla top-K routing while preserving downstream quality on Hopper GPUs.

## 4. Fundamental Limit & Evidence Boundaries

- **Fundamental Limit:** `waiting_or_movement` — the design reduces off-chip main memory activation data movement/caching and eliminates idle waiting/wasted tile cycles on padded zeros.
- **What the inspected source does not establish:** `raw-material/frontier-sources/01-sonicmoe-io-tile-roofline.md` is a selected-sections summary of the arXiv abstract and HTML excerpt; it does not provide full layer-by-layer microbenchmarks across all sequence lengths, specialist counts ($E$), or inter-node AllToAll network topologies beyond the reported 64-H100 FSDP-2 run.
