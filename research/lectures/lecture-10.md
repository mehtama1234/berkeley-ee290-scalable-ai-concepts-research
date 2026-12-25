# Lecture 10: Moving Whole Grids, Bounding Scale, and Placing Tables Across Memory Tiers

## Why Grid-Level Weight Updates Change Cluster Communication Even When Their Math Is Tiny

Standard training updates each weight independently from its own gradient and two running averages.
Per weight, AdamW moves 28 bytes and runs 15 operations — 0.5 operations per byte on a chip balanced at 300.
Because no weight looks at any other weight, slicing parameters arbitrarily across chips requires zero extra communication during the update.

Muon changes that rule for hidden two-dimensional weight grids.
Gradients of weight grids are usually dominated by a few common directions.
Muon replaces each momentum grid with its nearest orthogonal grid, setting every singular value toward 1.
That rescaling gives rare directions the same step size as common ones.
Embeddings, output heads, normalizations, and biases remain on AdamW.

Instead of computing a slow singular value decomposition, Muon runs a short sequence of 16-bit matrix multiplies called Newton-Schulz iterations.
Dividing the grid by its norm first keeps all singular values below the 1.26 blow-up boundary.
Each step runs three matrix multiplies that apply an odd polynomial to every singular value at once.
Five tuned quintic steps leave singular values between 0.5 and 1.2.
DeepSeek-V4 uses 8 quintic plus 2 flat-fixed-point steps to land within 0.001 of 1.
Polar Express solves a minimax problem offline to choose aggressive early polynomials and gentle final polynomials at the same three-multiply cost per step.

Computed once on a whole grid, Newton-Schulz adds less than 1% of training math: 0.7% on 124-million NanoGPT and 0.5% on Llama 3 405B.
Yet naive distributed runs break three hidden assumptions.
First, flat sharded buffers slice individual matrices across multiple chips, so no single chip holds the whole grid needed to multiply a grid by its transpose.
Second, if every chip gathers the grid and repeats Newton-Schulz, optimizer cost multiplies by chip count.
Across 128 ranks on a 405-billion model, that repetition jumps to roughly 64% of step time.
Third, plain PyTorch matrix multiplies under-use chip math units on small shapes.

## How Ownership, Symmetric Math Programs, and Low-Rank Updates Restore Speed

Assigning one owner chip to each whole weight grid fixes the communication and repetition trap.
Each owner orthogonalizes its assigned grids once and shares results through one all-gather.
DeepSeek-V4 uses a knapsack solver to pack uneven grid sizes onto owners with under 10% padding and batches same-shaped grids together.
In an 8-chip 2-billion test, moving whole grids to owners dropped Muon's share of step time from 43% replicated and 26% sharded-multiply down to 10%.
On Kimi K2 across 256 GB300 chips, this engineering ran within 2% of AdamW: 1,029 versus 1,051 trillion model operations per second per chip.

Custom kernels further double Newton-Schulz speed by computing only half of the symmetric product tiles or iterating on the smaller square Gram product.
Those kernels matter most in small-batch fine-tuning, where Newton-Schulz reached 17% of Llama 3 70B's step time compared to 2% in large-batch pre-training.
Dion adapts to existing sharded layouts by maintaining a warm low-rank factorization with error feedback.
That approach shrinks communication traffic from $O(mn)$ to $O((m+n)r)$.
Other matrix methods like Shampoo and SOAP amortize slow eigendecompositions by refreshing them every 20 to 100 steps or computing them asynchronously on idle host processors.

## Why Normalized Updates Need Explicit Bounds on Weights, Scores, and Activations

Both AdamW and Muon normalize their updates, so step sizes do not shrink when gradients shrink.
Without weight decay, weights and activations grow continuously until they leave the accurate range of 16-bit numbers.
Muon pushes along every singular direction at once, making attention-score blow-ups more frequent.

Recent large runs combine explicit bounds to stay flat.
Kimi K2 applied QK-Clip, rescaling a head's query and key weights whenever its largest score exceeded 100.
Only 12.7% of heads triggered early, and none triggered afterward.
Adding a learned sigmoid gate after attention lets inactive heads output zero instead of dumping weight onto the first word piece.
That gate cut first-token attention from 46.7% to 4.8% and maximum activation from 1,053 to 94.
DeepSeek-V4 clamps SwiGLU outputs to $[-10, 10]$ for the same reason.

Decoupled weight decay controls weight size only indirectly through the product of learning rate and decay, and takes long to reach equilibrium.
MuonH and AdamH remove weight decay entirely by projecting every weight grid back onto its starting sphere radius after each step.
The learning rate then directly equals the relative angular step size.
Across depths from 4 to 512 layers, optimal learning rates drifted only 1.4 times under fixed-norm projection versus 3 to 4 times with weight decay.

## Why Evaluating Weight-Update Speedups Requires Tuned Baselines and Full Schedules

Many published optimizer claims collapse under controlled testing.
On 130-million models, merely raising AdamW's learning rate from $6 \times 10^{-4}$ to $8 \times 10^{-3}$ halved the steps to a target loss.
Copying one optimizer's settings to another is equally unfair: optimal weight decay was 0.1 for AdamW and 0.6 for Lion.
Loss curves also cross during final learning-rate decay, so mid-run leads cannot predict final winners.

In a controlled 11-optimizer benchmark with coordinate-descent tuning at every scale, no optimizer beat tuned AdamW by more than 1.4 times.
Muon and SOAP shrank from roughly 1.4 times at 130 million parameters to roughly 1.1 times at 1.2 billion parameters.
Winners also shifted with data ratio: Muon led from 1 to 4 times Chinchilla, while SOAP and Kron passed it at 8 times and beyond.
Using fixed-norm projection in MuonH raised the controlled speedup at 1.2 billion parameters from 10% back up to 20% to 30%, growing with data budget.

## Why Lookup Addresses Decide Which Parameters Can Leave Fast Chip Memory

Modern servers hold three memory tiers: fast chip memory, larger host memory, and solid-state storage.
Chip memory holds 80 to 288 gigabytes at 3 to 8 terabytes per second.
Host memory holds 1 to 2 terabytes at roughly 64 gigabytes per second per chip.
Solid-state storage holds tens of terabytes at a few gigabytes per second.
Host memory is about 10 times larger than chip memory and about 50 times slower to reach.
A parameter table can live in host memory only when the chip knows which rows it needs early enough to copy them while earlier layers run.

Dense weights and learned expert routing fail that test because router choices depend on hidden states computed inside that very layer.
Engram passes the test by hashing input word-piece pairs and triples directly into large lookup tables inserted at early layers.
Because lookup addresses depend solely on input IDs, copies over the host bus overlap earlier layers.
Offloading a 100-billion-parameter table entirely to host memory slowed 4-billion and 8-billion dense models by only 1.9% and 2.8%.
Allocating 20% to 25% of sparse parameters to Engram lifted MMLU from 57.4 to 60.4 and needle retrieval from 84.2 to 97.0.
Production systems now deploy offloaded tables, including DeepSeek-V4.1-Flash with 196 billion 8-bit table parameters and Qwen3.8-Flash-Next with 51 billion parameters at layer 2.

Widening the main residual path into multiple parallel streams creates the opposite memory-traffic trade-off.
Unconstrained mixing across 60 layers can amplify signals up to 3,000 times.
Manifold-constrained hyper-connections project each mixing grid onto doubly stochastic grids via 20 Sinkhorn-Knopp steps, keeping signal gain below 1.6.
However, 4 streams raise per-layer memory reads from $2C$ to roughly $21C$, writes from $C$ to $13C$, and pipeline transfers fourfold.
Fusing mixing steps, recomputing streams per pipeline block, and overlapping pipeline sends held total extra time to 6.7%.

## Five Whys Down to the Physical Limit of Waiting and Moving Data

1. Why do matrix optimizers and wider residual streams require heavy systems engineering even when they add under 1% extra arithmetic?
Because their cost comes from gathering sliced weight grids across chips and moving wide activation streams across chip memory, not from raw multiply counts.

2. Why cannot flat sharded optimizers run Muon cleanly without changing how weights are placed?
Because multiplying a weight grid by its transpose couples every row, forcing either costly repeated work on every chip or extra gathers before every update.

3. Why can giant n-gram lookup tables live in 50-times-slower host memory with under 3% slowdown while learned MoE experts cannot?
Because n-gram addresses come directly from input IDs known before the forward pass begins, hiding copies behind earlier layers, whereas expert choices wait on hidden states.

4. Why does widening a residual path to 4 streams cost 6.7% extra time even after fusion and recomputation?
Because tiny mixing multiplies perform almost no arithmetic per byte read and written, making them strictly bound by main-memory and pipeline bandwidth.

5. Why do matrix-owner assignment, asynchronous CPU preconditioning, host-memory prefetching, and fused stream recomputation share one design principle?
Because modern chips compute far faster than memory tiers and network links can deliver data, hitting the fundamental limit of `waiting_or_movement`.

**Fundamental Limit:** `waiting_or_movement`

## Everyday Words Mapped to Formal Engineering Names

| Everyday Phrase Used Above | Formal Engineering Name |
| :--- | :--- |
| Orthogonalizing a momentum grid via matrix multiplies | Muon / Newton-Schulz iteration |
| Step-specific minimax polynomials for orthogonalization | Polar Express |
| Assigning one chip to own each whole weight grid | Layer sharding / layer-wise optimizer |
| Warm low-rank orthogonal update with error feedback | Dion |
| Projecting weights onto a fixed sphere radius each step | Hyperball optimization (MuonH / AdamH) |
| Rescaling query and key weights when max scores exceed 100 | QK-Clip |
| Hashed word-piece lookup tables prefetched from host memory | Engram (conditional memory) |
| Parallel residual streams with doubly stochastic mixing | Manifold-Constrained Hyper-Connections (mHC) |
| Slowest tier / middle tier / fastest tier of server memory | NVMe / Host DRAM / GPU HBM |

## A Concrete Test That Could Disprove This Explanation

Move a 100-billion-parameter Engram table in host memory from layer 2 to layer 1, and make its address depend on layer-1 hidden states.
If inference speed still drops by less than 3% without prefetch overlap, then the address-timing explanation for `waiting_or_movement` is disproved.
For MuonH, run a controlled 1.2-billion-parameter comparison against coordinate-descent-tuned AdamW through full learning-rate decay.
If MuonH fails to beat tuned AdamW by more than 10% in equivalent tokens, the fixed-norm speedup claim fails.

## Source Record and Review Boundary

- **Pinned Source:** `raw-material/auto-ingested/lecture10.txt`
- **Pinned Source SHA-256:** `53a4892a1adc197f699da68f73327d87782b01ae55ff7b2323cd3ed5da28c838`
- **inspection_scope:** `complete_source_read`
- **claims_allowed:** `false`
- **review_status:** `draft_awaiting_meaning_review`
- **production_authorized:** `false`
