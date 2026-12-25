# Why Modern Models Spend Math and Memory Selectively Instead of Everywhere

## Why Bigger Dense Models Hit Three Separate Walls

Standard language models apply every learned weight and every past-word comparison to every single text piece.
That uniform design is simple, yet Lectures 2 and 3 proved it triggers three distinct physical ceilings.
First, dense feed-forward blocks hold most of the learned weights, forcing every text piece to pay massive math costs.
Second, live word generation must repeatedly read a huge growing history of past keys and values from main memory.
Third, very long documents make all-pairs comparison math explode with sequence length squared, even with tiled memory kernels.

Lecture 4 shows how modern designs break each wall using one unifying idea: selectivity.
Instead of paying full cost everywhere, models select which specialist weights to wake, compress what history they store, and choose which past positions to read.
Every selective trick shrinks one dominant term while introducing a new systems tax that engineers must manage.

## How Specialist Sub-Networks Separate Total Knowledge From Per-Word Cost

In a dense gated feed-forward layer, every text piece multiplies three huge weight matrices, coupling total model capacity directly to active math.
A specialist-routing design replaces that one giant block with many smaller expert sub-networks plus a few always-on shared experts.
A small scoring gate reads each text piece, picks only the top few experts, runs those local experts, and mixes their outputs.

Consider a DeepSeek-style layer with model width 7,168, expert width 2,048, one shared expert, and 256 routed experts where eight run per word.
Each expert holds roughly 44 million weights.
Total layer capacity reaches about 11.3 billion weights, yet each text piece activates only nine experts, or 0.40 billion weights.
Kimi K2 pushes this further: 1.04 trillion total weights across 384 routed experts, activating only 32 billion weights per word.
Even smaller models use this pattern: Nemotron 3 Nano holds 31.6 billion total weights while activating only 3.2 billion per forward pass.

This huge capacity win carries two real systems taxes.
First, if experts live on different chips, every layer must send text pieces across network links to their chosen experts and back.
At width 7,168 in 16-bit format with eight active experts, worst-case traffic hits roughly 224 kilobytes per word per layer.
Nemotron 3 shrinks that travel payload by projecting into a narrower routing vector before sending data across chips.

Second, if the scoring gate sends too many words to one popular expert, that single chip becomes a slow straggler.
Every other chip sits idle waiting for the overloaded expert to finish.
Engineers fix imbalance using a simple feedback rule: subtract a small bias from overloaded experts and add a small bias to underloaded experts after each step.

## How Compressing Saved Conversation History Shrinks Live Memory Traffic

During live word generation, reading the stored history of past keys and values from main memory often dominates response time.
There are two fundamentally different architectural knobs to shrink that saved history.

The first knob is sharing across attention groups.
Query streams keep all their distinct heads, while keys and values use far fewer shared heads.
History size drops linearly with the head ratio, yet the model still stores standard head-shaped vectors.

The second knob is storing a compressed summary vector per word and rebuilding full heads on demand during math.
Instead of saving full keys and values across every head, the model projects each word down into a compact content vector plus a small position vector.
When attention runs, matrix multiplies reconstruct the head-shaped keys and values directly from that compact stored vector.

Look at the concrete savings at a 128,000-word context length across 61 layers at width 7,168 in 16-bit format.
Standard unshared attention requires roughly 208 gigabytes of history per single user conversation.
Storing a compressed vector of size 512 plus a 64-value position vector drops that same history to roughly 8.4 gigabytes.
You pay extra math to compress and rebuild vectors, trading cheap extra compute to cut expensive memory movement by more than twenty times.

## How Selective Lookup and Hybrid Layers Escape Squared Long-Document Growth

Tiled attention kernels stop writing giant square score tables to main memory, making them essential.
Yet at 100,000 to 1,000,000 words, the squared comparison math itself overwhelms everything else.
To escape squared growth, modern stacks either skip most past positions inside each layer or replace most attention layers altogether.

DeepSeek Sparse Attention acts as fast retrieval inside attention.
First, lightweight scoring heads compute cheap non-negative match scores between the current word and every past position.
Second, the layer picks only the top highest-scoring past positions and runs full attention exclusively on that small selected set.
That turns the main attention cost from squared growth into linear growth times the fixed selection budget.
However, if different query heads pick different past words, memory must fetch the union of all picks, erasing bandwidth savings.
Sharing the same selected history across query heads preserves the bandwidth win, though irregular lookups and extra index buffers add serving complexity.

Native Sparse Attention avoids missing local detail or broad context by combining three parallel paths with learned gates.
One path reads a recent local sliding window, a second selects key fine-grained blocks, and a third reads coarse compressed summaries.

Hybrid stacks take selectivity across model depth instead of within one layer.
Most layers run linear-time constant-state sequence modules that need zero growing history cache.
Only a small fraction of layers run full attention for global routing; Nemotron 3 Nano uses just six attention layers out of fifty-two total layers.
That cuts both squared math and history memory at once, though serving runtimes must manage mixed state formats together.

## Five-Step Causal Chain From Uniform Layers to Selective Architectures

1. Why do uniform dense language models become prohibitively slow as total weights and document lengths grow?
Because every single word must pay for every stored weight, stream every layer's full past history, and compare against every earlier word.

2. Why cannot faster single-chip math kernels alone solve those three scaling walls?
Because kernels cannot change the core scaling formulas.
Dense weights grow with capacity, history traffic grows with length, and exact comparison grows with length squared.

3. Why do modern models adopt specialist routing, compressed history vectors, and sparse or hybrid attention instead?
Because each architectural change directly shrinks one dominant resource term—active weights, stored history bytes, or compared position pairs.

4. Why does none of these selective designs deliver a free lunch in real serving systems?
Because each design trades one bottleneck for a new systems tax: cross-chip routing traffic, on-demand reconstruction math, irregular lookups, or mixed layer state.

5. Why does every one of these architectural trade-offs ultimately exist?
Because of `waiting_or_movement`: physical memory capacity and data-transfer wires cannot stream all weights and all past history for every single word.

**Fundamental Limit Reached:** `waiting_or_movement`

## How to Disprove This Explanation

Take a 61-layer model at 128,000-word context using compressed latent history (8.4 gigabytes) versus unshared full history (208 gigabytes).
Run live single-word generation on hardware where memory bandwidth is tightly constrained and compute units have ample headroom.
If the extra reconstruction math makes compressed latent history slower than streaming 208 gigabytes of unshared history, this explanation fails.
Similarly, if an unbalanced specialist model with one hot expert achieves full multi-chip throughput without load balancing, the straggler rule fails.

## Everyday Words Mapped to Formal Engineering Names

| Everyday Phrase Used Above | Formal Engineering Name | Plain Meaning in This Lecture |
| --- | --- | --- |
| Specialist sub-networks | Mixture of Experts (MoE) | Many expert FFNs where a router activates only top-K per word |
| Narrower routing vector | LatentMoE (Nemotron 3) | Projecting routed payloads into smaller dimension `l < D` to cut traffic |
| Routing bias feedback rule | Bias-controller load balancing | Adjusting per-expert bias `b_i` up or down each step to stop hot spots |
| Sharing across attention groups | GQA / MQA | Sharing fewer key-value heads across query heads to shrink cache bytes |
| Compressed summary vector cache | Multi-Head Latent Attention (MLA) | Caching compact `(d_c + d_h^R)` latents and rebuilding K, V on demand |
| Fast retrieval inside attention | DeepSeek Sparse Attention (DSA) | Cheap lightning indexer selects top-k past positions for full attention |
| Three-path gated sparse attention | Native Sparse Attention (NSA) | Combines sliding window, selected blocks, and compressed summaries |
| Constant-state sequence layers | Hybrid SSM / Mamba-2 stacks | Mostly O(L) constant-state layers interleaved with few attention layers |

## Evidence and Governance Boundary

- **Pinned Source:** `raw-material/auto-ingested/lecture4.txt` (UC Berkeley Fall 2026, Lecture 4, 54 pages)
- **Pinned Source SHA-256:** `c3c4c67202fe39299fed81ed5b7693bc720b22dce485c4afc88ff8d077549caa`
- **inspection_scope:** `complete_source_read`
- **claims_allowed:** `false`
- **review_status:** `draft_awaiting_meaning_review`
- **production_authorized:** `false`
- **Evidence Boundary:** All model configurations (DeepSeek-V3 671B/37B, Kimi K2 1.04T/32B, Nemotron 3 Nano 31.6B/3.2B with 6 attention layers out of 52), KV math (208 GiB vs 8.4 GiB at L=128k), and 224 KiB per-token MoE AllToAll volume come strictly from the inspected slide text.
