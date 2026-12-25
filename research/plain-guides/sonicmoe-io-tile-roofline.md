# Overlapped Memory Transfers and Tile-Aware Rounding Stop Sparse MoE Stalls in SonicMoE

- **Pinned Source:** `research/deep-surveys/sonicmoe-io-tile-roofline.md`
- **Pinned Source SHA-256:** `41b515df63c9e3bbfbd85e71bbae3532c888fe900f2af7993ca1fd36bf6b3c98`
- **Verification Lab:** `labs/lab10_sonicmoe_io_tile_roofline.py`
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Un-Overlapped Memory Reads and Zero-Padded Tiles Erase Sparse Expert Math Savings

Why do sparse Mixture-of-Experts (MoE) layers often run slowly on fast GPUs even though they skip most of the network's weights?

In a sparse expert layer, each piece of text (token) only uses a small subset of specialized sub-networks (experts). On paper, activating fewer weights should cut runtime sharply.

In practice, two hardware problems eat away those savings. First, saving intermediate results for the backward training pass fills main GPU memory (HBM), and un-overlapped memory reads stall the math circuits. Second, each expert receives an uneven number of tokens, so the GPU pads partial hardware blocks with zeros and multiplies those zeros anyway.

---

## Seven Everyday Kernel Terms Anchor Grouped Matrix Math and Tile Alignment

| Everyday Phrase | Technical Name | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Selective sub-network layer | Mixture-of-Experts (MoE) | A layer split into many smaller neural networks where a router picks only a few per token. |
| Off-chip main GPU memory | High-bandwidth memory (HBM) | Large memory chips mounted beside the GPU processor that store weights and activations. |
| Saved training values | Activation caching | Storing intermediate layer outputs in HBM during forward passes so backward gradients can reuse them. |
| Batch-of-experts multiply | Grouped GEMM | One GPU kernel that runs separate matrix multiplications for many experts in parallel. |
| Fixed hardware math block | Hardware tile | Fixed-size rectangle of numbers processed together by GPU matrix math units (Tensor Cores). |
| Dummy filler rows | Zero-padding waste | Extra zero rows appended to an expert's token group to fill an incomplete hardware tile. |
| Block-aligned token counts | Tile-aware token rounding | Rounding each expert's routed token count to an exact hardware tile multiple instead of padding zeros. |

---

## Five Whys Trace Sparse Kernel Slowdowns to Memory Movement and Partial Tiles

1. **Why do sparse MoE kernels fail to convert lower math counts into proportional wall-clock speedups?**
   Two bottlenecks occur together: heavy HBM memory traffic from cached activations and wasted math cycles on zero-padded blocks.
2. **Why does saving expert activations slow down the GPU?**
   Writing large intermediate expert outputs to off-chip HBM consumes memory capacity, and reading them back without overlap leaves matrix math units idle.
3. **Why do grouped matrix multiplications waste compute on zeros?**
   GPU matrix math units execute on fixed-size hardware tiles. When an expert receives an uneven token count, the kernel pads the leftover space with zeros.
4. **Why does padding waste grow worse as MoE models become sparser?**
   Higher sparsity sends fewer tokens to each individual expert. A partial tile represents a larger fraction of a small group than of a large group.
5. **Why does this problem hit a physical wall rather than a minor coding bug?**
   It hits the fundamental limit of `waiting_or_movement`: un-overlapped HBM transfers force math circuits to wait, and zero-padded tiles move and multiply empty data.

---

## SonicMoE Cuts Activation Memory 45% and Raises Tile Utilization From 90.14% to 98.46%

### Three Verified Kernel Techniques Lift 64-H100 Throughput to 213 Billion Tokens per Day

- **Minimal Activation Caching with Overlapped Memory Transfers (SonicMoE):** SonicMoE executes forward and backward MoE passes while caching far fewer intermediate activations. It overlaps HBM reads and writes with Tensor Core matrix math so math units do not stall waiting for data. On Hopper (H100) GPUs for a fine-grained 7B MoE, this reduces activation memory by **45%** compared to ScatterMoE's 16-bit (BF16) kernel. In `labs/lab10_sonicmoe_io_tile_roofline.py`, a 1,000 MB baseline drops to **550.0 MB**.
- **Tile-Aware Token Rounding:** Instead of padding arbitrary per-expert token counts with zeros, SonicMoE rounds routed token counts to match hardware tile sizes. On Hopper GPUs under high sparsity, this yields an extra **1.16x kernel speedup** over vanilla top-K routing while preserving downstream quality. In `labs/lab10_sonicmoe_io_tile_roofline.py`, **16,384** useful tokens expand to **18,176** naive padded tokens (**9.86%** waste, **0.9014** tile utilization). Tile-aware rounding brings total tokens to **16,640** (**0.9846** tile utilization, **1.092x** tile compute ratio).
- **Cluster-Scale Throughput Gains:** On H100 GPUs for a fine-grained 7B MoE, SonicMoE reaches **1.86x** compute throughput over ScatterMoE's BF16 kernel. On **64 H100s** using Fully Sharded Data Parallelism v2 (FSDP-2), SonicMoE reaches **213 billion tokens/day**, comparable to ScatterMoE's **225 billion tokens/day on 96 H100s**. On Blackwell GPUs for OLMoE-sized 7B MoE models, SonicMoE achieves **25% forward** and **15% backward** speedups over DeepGEMM.

### Verified Kernel Gains Trade Against Custom Pipeline Complexity and Routing Quality Checks

| Mechanism | Verified Measurement | Concrete Cost or Scope Limit |
| :--- | :--- | :--- |
| Minimal caching + IO overlap | 45% less activation memory; 1.86x H100 throughput vs ScatterMoE BF16 | Requires specialized fused forward/backward MoE kernels tightly tuned to GPU memory pipelines. |
| Tile-aware token rounding | Extra 1.16x Hopper kernel speedup; lab tile utilization rises from 0.9014 to 0.9846 | Modifies exact per-expert token counts; must be verified not to hurt downstream model quality. |
| 64-H100 FSDP-2 deployment | 213B tokens/day on 64 H100s (matching 225B on 96 H100s) | Source does not measure cross-node AllToAll topologies across arbitrary expert counts or sequence lengths. |

---

## Exact Tile Multiples and Excess Bandwidth Can Falsify Padding and Memory Claims

Run an MoE benchmark under two controlled conditions:

1. Route exact hardware tile multiples to every expert with large batches. This removes partial tiles completely.
2. Disable activation recomputation when total memory fits in HBM and memory bandwidth exceeds math demand.

If tile rounding still beats Grouped GEMM in test 1, the padding explanation fails. If lower activation memory still speeds up test 2, the memory explanation fails.

---

## Pinned Source Hashes and Selected-Section Scope Gate Every Kernel Claim

- **Pinned Source Path:** `research/deep-surveys/sonicmoe-io-tile-roofline.md`
- **Pinned Source SHA-256:** `41b515df63c9e3bbfbd85e71bbae3532c888fe900f2af7993ca1fd36bf6b3c98`
- **Deterministic Lab Anchor:** `labs/lab10_sonicmoe_io_tile_roofline.py`
- **Evidence Boundary:** The pinned survey summarizes selected sections of arXiv:2512.14080 and Lecture 6. It omits full layer-by-layer microbenchmarks across every sequence length, expert count, and network topology.
- **Governance Status:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. These gates remain false until human Meaning Review and external held-out verification are complete.
