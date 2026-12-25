# On-Chip on-chip fast memory Tiling and Tile-Aware Rounding Break the Memory-Movement Wall

- **Theme Slug:** `roofline-io-and-device routine-tiling`
- **Fundamental Limit:** `waiting_or_movement`
- **Pinned Local Sources:**
  - `raw-material/auto-ingested/lecture2.txt` (UC Berkeley EE 290/194 Fall 2026, L2: *All About Performance — Hardware ceilings, roofline thinking, and attention-model bottlenecks*, 86 pages)
  - `raw-material/auto-ingested/lecture3.txt` (L3: *Performance Strikes Back — Profiling, useful chip speed share, and bottlenecks*, 48 pages)
  - `raw-material/auto-ingested/lecture6.txt` (L6: *Attention and Specialist Routines — on-chip fast memory-Tiled Attention, Context Parallelism, and SonicMoE*, 23 pages)
  - `raw-material/frontier-sources/01-sonicmoe-io-tile-roofline.md` (Guo, Mishra, Cheng, Stoica, Tri Dao, ICLR 2026 / arXiv:2512.14080)
- **review_status:** `draft_awaiting_meaning_review`
- **claims_allowed:** `false`

**Why do fast matrix-multiply units sit idle during naive attention and sparse specialist routing, and how do on-chip on-chip fast memory tiling and tile-aware rounding eliminate wasted off-chip reads and zero-padding?**

## 1. First-Principles Derivation: The Roofline Ridge Point
Every GPU operation is bounded by two independent physical ceilings: peak arithmetic throughput $\pi$ (FLOP/s on matrix-multiply units) and off-chip off-chip main memory memory bandwidth $\beta$ (bytes/s). For a device routine performing $F$ floating-point operations while moving $B$ bytes between off-chip main memory and on-chip on-chip fast memory, its **arithmetic intensity** is:
$$I = \frac{F}{B} \quad [\text{FLOP/byte}]$$
The attainable compute throughput is strictly capped by:
$$P_{\text{attainable}} = \min(\pi,\; \beta \cdot I)$$
The crossover is the **hardware ridge point** $I^* = \pi / \beta$. Whenever $I < I^*$, the routine is **memory-bandwidth bound**: matrix-multiply units sit idle waiting for bytes to arrive from off-chip main memory. For an $M \times K$ by $K \times N$ BF16 GEMM (2 bytes/element), $F = 2MKN$ and $B = 2(MK + KN + MN)$, giving high intensity only when $M, N, K$ are large enough to amortize weight loads across many output elements.

In contrast, naive self-attention computes $S = QK^\top / \sqrt{d}$, $P = \text{softmax}(S)$, and $O = PV$ by writing the $L \times L$ matrices $S$ and $P$ to off-chip main memory and reading them back. As shown in `lecture6.txt` (Page 3), at sequence length $L = 32{,}768$, a single BF16 attention score matrix takes **2 GiB** of off-chip main memory data movement per head—turning attention into a severe off-chip main memory bottleneck despite moderate FLOP count.

## 2. How on-chip fast memory-Tiled Attention and SonicMoE Break the Movement Wall
- **on-chip fast memory-Tiled Attention (Online Softmax):** Splits $Q, K, V$ into small tiles that fit inside fast on-chip on-chip fast memory, maintains running row-max and normalization statistics so softmax never needs the full $L \times L$ matrix in off-chip main memory, and recomputes attention scores in the backward pass rather than storing them. Result: off-chip main memory data movement drops from $O(L^2)$ to $O(L^2 d / M_{\text{on-chip fast memory}})$ with exact numerical equivalence.
- **SonicMoE (IO Overlap + Tile-Aware Word Rounding):** Sparse specialist layers suffer from two additional movement/tiling penalties: (1) caching intermediate specialist activations blows up memory, and (2) variable word counts routed to each specialist force Grouped GEMM routines to zero-pad partial tiles, wasting matrix-multiply cycles. SonicMoE (`01-sonicmoe-io-tile-roofline.md`) solves both by overlapping off-chip main memory IO with compute, minimizing backward activation caching, and rounding routed word counts to hardware tile boundaries.

## 3. Three-Lens Frontier Triangulation
- **Academia:** IO-aware algorithm design establishes that wall-clock runtime on modern accelerators is governed by the memory hierarchy (off-chip main memory ↔ on-chip fast memory ↔ registers), not asymptotic FLOP count. Recomputing cheap tiles in on-chip fast memory beats materializing large intermediates in off-chip main memory.
- **Industrial Lab (SonicMoE, ICLR 2026):** On Hopper (H100), SonicMoE reduces specialist activation memory by **45%** and achieves **1.86x compute throughput** over ScatterMoE's BF16 routine on a fine-grained 7B specialist model—delivering **213B word pieces/day on 64 H100s** (matching ScatterMoE's **225B word pieces/day on 96 H100s**). On Blackwell, it achieves **25% forward** and **15% backward** speedups over DeepGEMM, and tile-aware word rounding adds an extra **1.16x routine speedup** under high sparsity.
- **Industry Production Reality:** Production training and serving stacks routinely measure 20–35% Model FLOPs Utilization (useful chip speed share) because un-fused elementwise layers (LayerNorm, RoPE, activations), small batch sizes, and unaligned specialist buckets push routines far left of the roofline ridge point (`lecture3.txt`).
- **Gap Diagnosis:** Optimizing FLOPs without raising arithmetic intensity above the ridge point delivers zero speedup—and can even slow a workload down if sparse indexing fragments memory coalescing.

## 4. Disproof & Verification Criteria
- **Falsification Test:** If a workload already sits far right of the ridge point ($I \gg I^*$, e.g., large dense GEMM with $M,N,K \ge 4096$) or if off-chip main memory bandwidth were scaled to match on-chip on-chip fast memory bandwidth, fusing/tiling intermediates would yield negligible wall-clock speedup while adding recomputation overhead.
- **Verification Lab Anchor:** `labs/lab01_roofline_io_and_kernel_tiling.py` simulates roofline attainable TFLOP/s across batch/tile sizes, compares naive $O(L^2)$ off-chip main memory attention data movement vs. on-chip fast memory-tiled attention, and quantifies Grouped GEMM tile-padding waste vs. tile-aware word rounding.
