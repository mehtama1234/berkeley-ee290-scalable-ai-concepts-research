# Off-Chip Memory Bandwidth Caps Real GPU Speed Until Block Tiling Cuts Data Movement 28.6x

- **Pinned Source:** `research/deep-surveys/roofline-io-and-kernel-tiling.md`
- **Pinned Source SHA-256:** `af0f642261fac65dff4c4e8f79f27ffa0cd85e2525a9a0c73afd28215dabf0fe`
- **Verification Lab:** `labs/lab01_roofline_io_and_kernel_tiling.py`
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Fast AI Chips Sit 65% to 80% Idle Waiting for Bytes From Main Memory

Why does a fast AI chip sit idle for 65% to 80% of the time during real model runs?

A graphics processing unit (GPU) has two separate speed limits. One limit is how fast its math circuits can multiply numbers. The second limit is how fast its main memory can deliver those numbers to the math circuits.

In real training and serving stacks, teams often measure only 20% to 35% of peak math speed. The math circuits are ready to work, yet they wait for bytes to arrive from main memory.

Cutting the total number of math steps does not speed up a program that is already waiting on memory. To make the chip finish sooner, the program must move fewer bytes back and forth between main memory and the chip.

---

## Seven Everyday Silicon Terms Anchor Roofline Math and On-Chip Tiling

| Everyday Phrase | Technical Name | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Math speed ceiling | Peak arithmetic throughput ($\pi$, in FLOP/s) | Maximum floating-point math steps per second on matrix math units (Tensor Cores). |
| Memory transfer ceiling | High-bandwidth memory bandwidth (HBM $\beta$, in bytes/s) | Maximum bytes moved per second between off-chip main memory (HBM) and the compute chip. |
| Math steps per byte moved | Arithmetic intensity ($I = F / B$) | Total floating-point math steps ($F$) divided by total bytes moved from main memory ($B$). |
| Balance point | Hardware ridge point ($I^* = \pi / \beta$) | Minimum math steps per byte needed to keep math units busy instead of waiting on memory. |
| Tiny fast chip memory | Static random-access memory (SRAM) | Small memory built right beside the math units with much higher speed than main memory. |
| Block-by-block processing | Kernel tiling (FlashAttention) | Splitting large tables into small blocks that stay inside fast on-chip memory until finished. |
| Measured chip usage | Model FLOPs Utilization (MFU) | Fraction of the chip's peak math speed that real model training or serving actually achieves. |

---

## Five Whys Trace Low GPU Utilization to Off-Chip Memory Movement

1. **Why do real AI models often use only 20% to 35% of a GPU's peak math speed?**
   Many operations perform too few math steps for every byte they read from and write to main chip memory (HBM).
2. **Why does a low math-to-byte ratio force the math units to stall?**
   Attainable speed is capped by $\min(\pi, \beta \cdot I)$. Whenever math per byte ($I$) falls below the hardware ridge point ($I^*$), memory delivery finishes slower than math.
3. **Why do standard attention layers and sparse expert layers have such low math per byte?**
   Standard attention writes a full sequence-by-sequence score table to main memory and reads it back. At 32,768 text pieces (tokens) in 16-bit format (BF16), one attention head writes 2.0 GiB of scores.
4. **Why do sparse Mixture-of-Experts (MoE) layers stall even when they run fewer math steps?**
   They save large intermediate outputs for the backward training pass and pad uneven expert groups with zeros to match hardware block sizes.
5. **Why does this bottleneck persist even as new GPU generations add faster math circuits?**
   Math circuits grow faster than off-chip memory wires, hitting the fundamental limit of `waiting_or_movement`: time spent moving bytes across the memory hierarchy dominates runtime.

---

## FlashAttention Cuts Memory Traffic 28.6x While Tile-Aligned MoE Kernels Cut Padding Waste 1.77x

### Three Verified Hardware-Aware Mechanisms Keep Tensor Cores Fed

- **Roofline Sizing:** On an H100 GPU modeled in `labs/lab01_roofline_io_and_kernel_tiling.py`, the hardware ridge point is **295.2 math steps per byte**. A 16-bit matrix multiply (BF16 GEMM) at batch size 1 reaches only **0.3%** of peak speed. Raising batch size to 1,024 reaches **100.0%** because each weight load serves many outputs.
- **On-Chip Block Attention (FlashAttention):** The kernel never writes the $L \times L$ attention score table to main memory. Instead, it splits inputs into small blocks inside fast on-chip memory (SRAM). It tracks running row maximums and sums (online softmax) and recomputes scores during the backward pass. Main memory traffic drops from $O(L^2)$ to $O(L^2 d / M_{\text{SRAM}})$ with exact numerical match. In `labs/lab01_roofline_io_and_kernel_tiling.py`, this cuts main memory traffic by **28.6x** at 32,768 tokens.
- **SonicMoE IO Overlap and Tile Rounding:** Sparse Mixture-of-Experts (MoE) layers need both memory overlap and block-aligned routing. SonicMoE overlaps main memory reads with math and minimizes saved backward activations. It also rounds routed token counts to hardware block boundaries. On H100 GPUs for a 7B MoE, it cuts activation memory by **45%**. It also reaches **1.86x** compute throughput over ScatterMoE's BF16 kernel. On 64 H100s, it trains **213B tokens/day**, matching ScatterMoE's **225B tokens/day** on 96 H100s. On Blackwell GPUs, it adds **25% forward** and **15% backward** speedups over DeepGEMM. Under high sparsity, token rounding adds **1.16x** extra kernel speedup. In `labs/lab01_roofline_io_and_kernel_tiling.py`, naive padding wastes **43.3%** of compute. Tile-aware rounding cuts that compute by **1.77x**.

### Each Silicon Optimization Trades Extra Recomputation or Custom Kernels Against Memory Waits

| Mechanism | Primary Measurable Gain | Concrete Cost or Failure Mode |
| :--- | :--- | :--- |
| Large batch / fused matrix multiply | Raises H100 GEMM utilization from 0.3% (batch 1) to 100.0% (batch 1,024) | Interactive single-user serving cannot easily form large batches without waiting. |
| On-chip tiled attention (FlashAttention) | Cuts attention HBM traffic by 28.6x at 32,768 tokens; exact math match | Adds extra recomputation math during the backward pass to avoid storing scores. |
| SonicMoE IO overlap + tile rounding | Cuts activation memory 45%; 1.86x H100 throughput; 1.16x extra rounding speedup | Requires custom tile-aligned kernels and routing adjustments for sparse expert buckets. |

---

## Compute-Bound Dense Multiplies or Equal-Speed Memory Falsify Tiling Speedups

Measure wall-clock runtime on two controlled cases:

1. Run a large dense matrix multiply with $M, N, K \ge 4096$, where math per byte already sits far above the ridge point ($I \gg I^*$).
2. Simulate or run hardware where off-chip main memory bandwidth matches on-chip SRAM bandwidth.

If fusing operations, tiling in SRAM, or recomputing scores still cuts wall-clock runtime in either case, the movement-wall explanation is wrong. Under those conditions, tiling and recomputation should add math overhead with negligible wall-clock gain.

---

## Pinned Source Hashes and Offline Roofline Models Gate Every Hardware Claim

- **Pinned Source Path:** `research/deep-surveys/roofline-io-and-kernel-tiling.md`
- **Pinned Source SHA-256:** `af0f642261fac65dff4c4e8f79f27ffa0cd85e2525a9a0c73afd28215dabf0fe`
- **Deterministic Lab Anchor:** `labs/lab01_roofline_io_and_kernel_tiling.py`
- **Governance Status:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. These gates remain false until a human completes Meaning Review and validates all claims against external held-out production telemetry.
