# Deep Survey 01: Roofline Ceilings, FlashAttention Tiling & SonicMoE IO Optimization

- **Theme Slug:** `roofline-io-and-kernel-tiling`
- **Fundamental Limit:** `waiting_or_movement`
- **Pinned Local Sources:**
  - `raw-material/auto-ingested/lecture2.txt` (UC Berkeley EE 290/194 Fall 2026, L2: *All About Performance — Hardware ceilings, roofline thinking, and transformer bottlenecks*, 86 pages)
  - `raw-material/auto-ingested/lecture3.txt` (L3: *Performance Strikes Back — Profiling, MFU, and bottlenecks*, 48 pages)
  - `raw-material/auto-ingested/lecture6.txt` (L6: *Attention and MoE Kernels — FlashAttention, Context Parallelism, and SonicMoE*, 23 pages)
  - `raw-material/frontier-sources/01-sonicmoe-io-tile-roofline.md` (Guo, Mishra, Cheng, Stoica, Tri Dao, ICLR 2026 / arXiv:2512.14080)

---

## 1. First-Principles Derivation: The Roofline Ridge Point
Every GPU operation is bounded by two independent physical ceilings: peak arithmetic throughput $\pi$ (FLOP/s on Tensor Cores) and off-chip HBM memory bandwidth $\beta$ (bytes/s). For a kernel performing $F$ floating-point operations while moving $B$ bytes between HBM and on-chip SRAM, its **arithmetic intensity** is:
$$I = \frac{F}{B} \quad [\text{FLOP/byte}]$$
The attainable compute throughput is strictly capped by:
$$P_{\text{attainable}} = \min(\pi,\; \beta \cdot I)$$
The crossover is the **hardware ridge point** $I^* = \pi / \beta$. Whenever $I < I^*$, the kernel is **memory-bandwidth bound**: Tensor Cores sit idle waiting for bytes to arrive from HBM. For an $M \times K$ by $K \times N$ BF16 GEMM (2 bytes/element), $F = 2MKN$ and $B = 2(MK + KN + MN)$, giving high intensity only when $M, N, K$ are large enough to amortize weight loads across many output elements.

In contrast, naive self-attention computes $S = QK^\top / \sqrt{d}$, $P = \text{softmax}(S)$, and $O = PV$ by writing the $L \times L$ matrices $S$ and $P$ to HBM and reading them back. As shown in `lecture6.txt` (Page 3), at sequence length $L = 32{,}768$, a single BF16 attention score matrix takes **2 GiB** of HBM traffic per head—turning attention into a severe HBM bottleneck despite moderate FLOP count.

## 2. How FlashAttention and SonicMoE Break the Movement Wall
- **FlashAttention (SRAM Tiling + Online Softmax):** Splits $Q, K, V$ into small tiles that fit inside fast on-chip SRAM, maintains running row-max and normalization statistics so softmax never needs the full $L \times L$ matrix in HBM, and recomputes attention scores in the backward pass rather than storing them. Result: HBM traffic drops from $O(L^2)$ to $O(L^2 d / M_{\text{SRAM}})$ with exact numerical equivalence.
- **SonicMoE (IO Overlap + Tile-Aware Token Rounding):** Mixture-of-Experts layers suffer from two additional movement/tiling penalties: (1) caching intermediate expert activations blows up memory, and (2) variable token counts routed to each expert force Grouped GEMM kernels to zero-pad partial tiles, wasting Tensor Core cycles. SonicMoE (`01-sonicmoe-io-tile-roofline.md`) solves both by overlapping HBM IO with compute, minimizing backward activation caching, and rounding routed token counts to hardware tile boundaries.

## 3. Three-Lens Frontier Triangulation
- **Academia:** IO-aware algorithm design establishes that wall-clock runtime on modern accelerators is governed by the memory hierarchy (HBM ↔ SRAM ↔ registers), not asymptotic FLOP count. Recomputing cheap tiles in SRAM beats materializing large intermediates in HBM.
- **Industrial Lab (SonicMoE, ICLR 2026):** On Hopper (H100), SonicMoE reduces MoE activation memory by **45%** and achieves **1.86x compute throughput** over ScatterMoE's BF16 kernel on a fine-grained 7B MoE—delivering **213B tokens/day on 64 H100s** (matching ScatterMoE's **225B tokens/day on 96 H100s**). On Blackwell, it achieves **25% forward** and **15% backward** speedups over DeepGEMM, and tile-aware token rounding adds an extra **1.16x kernel speedup** under high sparsity.
- **Industry Production Reality:** Production training and serving stacks routinely measure 20–35% Model FLOPs Utilization (MFU) because un-fused elementwise layers (LayerNorm, RoPE, activations), small batch sizes, and unaligned MoE buckets push kernels far left of the roofline ridge point (`lecture3.txt`).
- **Gap Diagnosis:** Optimizing FLOPs without raising arithmetic intensity above the ridge point delivers zero speedup—and can even slow a workload down if sparse indexing fragments memory coalescing.

## 4. Disproof & Verification Criteria
- **Falsification Test:** If a workload already sits far right of the ridge point ($I \gg I^*$, e.g., large dense GEMM with $M,N,K \ge 4096$) or if HBM bandwidth were scaled to match on-chip SRAM bandwidth, fusing/tiling intermediates would yield negligible wall-clock speedup while adding recomputation overhead.
- **Zero-GPU Lab Anchor:** `labs/lab01_roofline_io_and_kernel_tiling.py` simulates roofline attainable TFLOP/s across batch/tile sizes, compares naive $O(L^2)$ HBM attention traffic vs. SRAM-tiled FlashAttention, and quantifies Grouped GEMM tile-padding waste vs. tile-aware token rounding.
