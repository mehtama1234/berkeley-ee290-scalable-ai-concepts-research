# Why Splitting Large Models Across Many Chips Turns Communication Into the Boss

## Why Moving Across Multiple Chips Adds a Third Speed Limit

On one compute chip, runtime is bounded by either math speed or local memory transfer speed.
The moment a workload spans multiple chips, a third unavoidable wall enters: chip-to-chip communication time.
Every network message pays two distinct costs: a fixed startup wait plus a per-byte travel time.

Hardware speed drops steeply as messages travel farther.
Inside an eight-chip H100 server box, fast local links start in under one microsecond and move roughly 900 gigabytes per second total.
Across servers over InfiniBand cables, startup jumps to two to five microseconds and link speed drops to about 50 gigabytes per second.
Over Ethernet, startup climbs to five to twenty microseconds.

Tiny messages get trapped by fixed startup waits, so engineers bundle them or choose tree-shaped exchanges with fewer hops.
Huge messages get trapped by wire speed, so engineers compress payloads or use ring-shaped exchanges that keep every cable busy.

## Why Parallel Splitting Serves Three Competing Goals

Engineers split models across many chips to chase three separate goals.
Capacity asks whether the model and its working state fit in chip memory at all.
Throughput asks how many total text pieces the whole cluster finishes each second.
Latency asks how fast one single live user request finishes.

Capacity is mostly a memory problem, throughput is mostly a utilization problem, and latency is mostly a critical-path communication problem.
Training and live serving weight those three goals oppositely.
Training optimizes total throughput while storing weights, gradients, saved activations, and optimizer state—roughly 16 bytes per weight under mixed-precision AdamW.
Live serving drops gradients and optimizer state, stores only weights plus growing conversation history, and guards single-request reply speed fiercely.
Consequently, a splitting trick that speeds up training can wreck live reply latency.

## How Five Different Cuts Trade Memory Space Against Network Chatter

Every parallel strategy simply chooses one seam along which to slice the model or data.
Where you cut determines what each chip stores and how often chips must talk.

1. **Splitting the batch across full copies:** Every chip holds the full model and processes its own slice of training examples.
At the end of each step, chips average their updates together in large buckets so backward math hides the network transfer.
This buys pure throughput but zero extra memory space.
In live serving, independent full copies handle more users in parallel with zero chatter, especially when routing repeats to warm history caches.

2. **Splitting specialist sub-networks across chips:** In routed specialist models, different chips hold different expert weight groups.
Every specialist layer sends text pieces to the chips holding their chosen experts and gathers results back.
This buys massive total weight capacity at fixed active math, but cross-server routing and overloaded straggler experts can crush speed.

3. **Splitting stored training state across chips:** Each chip holds only one slice of optimizer state, gradients, and weights instead of full duplicate copies.
Before running a layer, chips quickly assemble the full weights, compute, drop the extras, and reduce-scatter updated gradients so each chip keeps its own slice.
In training, fetching the next layer while computing the current layer hides network traffic cleanly.
In live single-word serving, assembling weights layer by layer lands right on the user's wait clock and hurts latency.

4. **Splitting inside every single layer:** Each chip owns a vertical or horizontal stripe of every matrix and a subset of attention heads.
In a transformer block, expanding to the wide hidden layer stays split across chips.
Contracting back sums partial results on the smaller boundary tensor.
This buys both memory capacity and faster single-layer latency, because multiple chips cooperate on one math step.
However, chips must synchronize inside every single layer—twice forward and twice backward in training—making this viable only over fast intra-server links.

5. **Splitting along model depth into ordered stages:** Contiguous groups of layers live on different chips, handing activations point-to-point from one stage to the next.
Because only narrow boundary activations cross between neighbors, depth splitting works smoothly across slower inter-server cables.
The catch is idle startup and drain bubbles unless many small microbatches stay in flight at once.
Alternating one forward step and one backward step caps stored activations per stage to the stage count instead of all microbatches.
Still, any uneven slow stage stalls the whole chain, and in live serving, passing sequentially through stages worsens single-request reply time.

One sixth seam—splitting long text sequences across chips—helps when a single document's activations or history outgrow one chip.
Token-wise steps split effortlessly, while attention must pass key-value blocks around a ring, which the next lecture examines at the kernel level.

## How Engineers Map Multi-Dimensional Splits Onto Real Server Clusters

Large clusters combine these cuts into a multi-dimensional grid whose product equals total chip count.
The placement rule is brutally simple: match communication heat to wire speed.

Hot chatter that fires inside every single layer—intra-layer matrix splits and specialist routing—must stay inside one eight-chip server over fast local links.
Warm chatter that fires per microbatch—depth stage handoffs—can cross slower inter-server cables cleanly.
Cold chatter that fires once per training step—batch-replica gradient averaging—can span the entire cluster, ideally hierarchically inside each server first.

For training, engineers pick cuts to fit memory first and keep microbatches large enough for busy matrix math.
They pin hot chatter inside servers and verify overlap in real traces.
For live serving, engineers fit weights and conversation history while minimizing per-layer chatter during sequential word generation.
They separate prompt reading from word generation if needed and scale total capacity with independent replicas.

## Five-Step Causal Chain From Multi-Chip Scaling to Wire Topology

1. Why does doubling the number of compute chips rarely double training speed or cut live reply wait time in half?
Because splitting work forces chips to exchange partial sums, weights, or routed text pieces over physical cables before the next step can proceed.

2. Why do some splits hurt live reply speed even when they scale training throughput smoothly?
Because training hides network transfers behind backward math and large batches, whereas live word generation is strictly sequential with tiny messages trapped by fixed startup waits.

3. Why must intra-layer matrix splits and specialist routing stay inside one server box while depth splits and batch copies can cross servers?
Because per-layer synchronization fires constantly on the critical path, whereas inter-server cables carry roughly eighteen times less bandwidth and higher startup delay than intra-server links.

4. Why does adding more pipeline stages or tiny microbatches fail to eliminate all multi-chip waste?
Because pipeline schedules trade idle startup bubbles against stored activation memory and skinny, under-utilized matrix shapes, while any single slow stage stalls every neighbor.

5. Why does every distributed design ultimately reduce to choosing where to place communication seams?
Because of `waiting_or_movement`: startup waits and finite wire speed across chips force every split to trade local memory against waiting for remote bytes.

**Fundamental Limit Reached:** `waiting_or_movement`

## How to Disprove This Explanation

Deploy a large model for single-word live reply generation using intra-layer matrix splitting across multiple servers connected only by 50-gigabyte-per-second inter-server links.
Compare its per-word reply delay against keeping the same intra-layer split inside one server over 900-gigabyte-per-second local links.
If stretching per-layer synchronization across slower inter-server cables produces equal or lower per-word delay, this explanation fails.
Similarly, if training gradient averaging never slows step time even when transfer time exceeds backward compute time, the overlap model fails.

## Everyday Words Mapped to Formal Engineering Names

| Everyday Phrase Used Above | Formal Engineering Name | Plain Meaning in This Lecture |
| --- | --- | --- |
| Startup wait and wire speed | Alpha-beta model (`alpha + beta * n`) | Fixed message overhead plus inverse bandwidth times payload bytes |
| Splitting the batch across copies | Data Parallelism (DP / DDP) | Full model copy per chip averaging gradients via AllReduce |
| Splitting specialist sub-networks | Expert Parallelism (EP) | Different chips hold different MoE experts communicating via AllToAll |
| Splitting stored training state | ZeRO / FSDP / HSDP | Sharding optimizer, gradients, and weights; AllGather on demand |
| Splitting inside every layer | Tensor Parallelism (TP) | Column- and row-sharded matrices synchronizing on narrow `D` boundary |
| Splitting along model depth | Pipeline Parallelism (PP) | Ordered layer stages passing activations via point-to-point SendRecv |
| Alternating forward and backward | 1F1B schedule | Interleaving passes to cap stored microbatch activations per stage |
| Splitting long text sequences | Context / Sequence Parallelism (CP / SP) | Slicing sequence length across ranks for extreme context memory |

## Evidence and Governance Boundary

- **Pinned Source:** `raw-material/auto-ingested/lecture5.txt` (UC Berkeley Fall 2026, Lecture 5, 117 pages)
- **Pinned Source SHA-256:** `b6d0c4854d85abd4082790e8e1fa8a23cff15f1cc8edc36615894c76b98ab2fd`
- **inspection_scope:** `complete_source_read`
- **claims_allowed:** `false`
- **review_status:** `draft_awaiting_meaning_review`
- **production_authorized:** `false`
- **Evidence Boundary:** All interconnect parameters (NVLink <1 us and ~900 GB/s, InfiniBand 2-5 us and ~50 GB/s, RoCE 5-20 us), memory rule-of-thumb (~16 bytes/param for AdamW mixed precision), collective patterns (AllReduce, AllToAll, ReduceScatter, AllGather, SendRecv), and 3D-to-6D mesh recipes come strictly from the inspected slide text.
