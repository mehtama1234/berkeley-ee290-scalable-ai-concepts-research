# Why Specialist Models Still Stall — And How Overlapped Memory Reads and Clean Workblock Counts Fix It

- **Pinned Source:** `research/deep-surveys/sonicmoe-io-tile-roofline.md`
- **Pinned Source SHA-256:** `41b515df63c9e3bbfbd85e71bbae3532c888fe900f2af7993ca1fd36bf6b3c98`
- **Verification Lab:** `labs/lab10_sonicmoe_io_tile_roofline.py`
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Unhidden Memory Waits and Blank Filler Rows Wipe Out Specialist Math Savings

Why do specialist AI models often run slowly on fast chips even though they skip most of their stored numbers?

In a specialist model (Mixture-of-Experts), each short word piece wakes up only a few small specialist parts instead of the whole network. On paper, doing far less math should finish much sooner.

In reality, two hardware bottlenecks erase those savings. First, saving middle results for the later learning pass fills slow main chip memory, and unhidden memory reads stall the math circuits. Second, each specialist receives an uneven count of word pieces, so the chip pads half-full workblocks with zeros and multiplies those zeros anyway.

---

## Everyday Words Mapped to Formal Engineering Names

| Everyday Words | Formal Engineering Name | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Specialist model layer | Mixture-of-Experts (MoE) | A layer split into many small sub-networks where a router picks only a few per word piece. |
| Slow main chip memory | High-bandwidth memory (HBM) | Large memory stacks sitting beside the processor that store model numbers and middle results. |
| Saved middle results | Activation caching | Keeping forward-pass outputs in main memory so the backward learning pass can reuse them. |
| Multi-specialist grid multiply | Grouped GEMM | One chip program that runs separate number-grid multiplies for many specialists in parallel. |
| Fixed-size workblock | Hardware tile | Fixed rectangle of numbers that chip math units (Tensor Cores) always process together. |
| Blank filler rows | Zero-padding waste | Extra zero rows added to a specialist's word-piece group to fill an incomplete workblock. |
| Block-aligned counts | Tile-aware token rounding | Rounding each specialist's assigned word-piece count to an exact workblock multiple. |

---

## Five Whys: Why Skipping Most Model Numbers Still Leaves Fast Chips Waiting

1. **Why do specialist layers fail to turn lower math counts into matching wall-clock speedups?**
   Two hardware wastes strike together: heavy memory trips from saved middle results and empty math cycles spent multiplying blank filler rows.
2. **Why does saving middle results stall the math circuits?**
   Writing large specialist outputs fills slow main chip memory. Reading them back without overlapping those reads behind active math leaves math circuits sitting idle.
3. **Why does a multi-specialist multiply waste math cycles on blank zeros?**
   Chip math units operate only on fixed-size workblocks. Whenever a specialist gets an uneven count of word pieces, the program pads the leftover space with zeros.
4. **Why does blank filler waste grow worse as specialist models skip even more numbers?**
   Higher selectivity sends fewer word pieces to each individual specialist. One half-empty workblock is a much larger share of a small group than of a large group.
5. **Why is this a hard physical wall instead of a minor coding bug?**
   It hits the fundamental limit of `waiting_or_movement`. Unhidden memory trips force math circuits to wait, and zero-padded workblocks haul and multiply empty numbers.

---

## Overlapped Reads Cut Saved Memory 45% and Clean Workblock Counts Lift Usage From 90.14% to 98.46%

### Three Verified Chip Changes Lift 64-Chip Training to 213 Billion Word Pieces per Day

- **Hidden Memory Trips (SonicMoE):** This program runs forward and learning passes while storing far fewer middle results in slow main chip memory. It overlaps memory reads and writes with active math so math units stay fed. On H100 chips for a fine-grained 7-billion-number specialist model, this cuts saved middle memory by **45%** versus ScatterMoE's 16-bit program. In `labs/lab10_sonicmoe_io_tile_roofline.py`, a 1,000 MB baseline drops to **550.0 MB**.
- **Clean Workblock Counts:** The router rounds each specialist's word-piece count to an exact hardware workblock size instead of padding uneven groups with blank zeros. On Hopper chips under high selectivity, this adds an extra **1.16x** program speedup over standard routing while preserving answer quality. In `labs/lab10_sonicmoe_io_tile_roofline.py`, **16,384** useful word pieces expand to **18,176** naive padded pieces (**9.86%** waste, **90.14%** block usage). Rounding brings the total down to **16,640** (**98.46%** block usage, **1.092x** block math ratio).
- **Cluster-Scale Speed Gains:** On H100 chips for a 7-billion-number specialist model, SonicMoE reaches **1.86x** math speed over ScatterMoE's 16-bit program. On **64 H100 chips** with sharded data splitting (FSDP-2), it trains **213 billion** word pieces per day. That matches ScatterMoE's **225 billion** word pieces per day on **96 H100 chips**. On Blackwell chips for 7-billion-number OLMoE-sized models, it delivers **25%** forward and **15%** backward speedups over DeepGEMM.

### What Each Speedup Costs in Custom Code and Routing Checks

| Change Made | Verified Measurement | Concrete Cost or Scope Limit |
| :--- | :--- | :--- |
| Fewer saved middle results + hidden reads | 45% less saved memory; 1.86x H100 speed vs ScatterMoE | Requires specialized fused forward and learning programs tuned closely to chip memory pipes. |
| Block-aligned count rounding | Extra 1.16x Hopper speedup; lab usage rises from 90.14% to 98.46% | Slightly shifts each specialist's exact word-piece count; must be tested for answer quality. |
| 64-chip sharded training run | 213 billion word pieces/day on 64 H100s (matching 225B on 96 H100s) | Source omits cross-box exchange tests across every specialist count and text length. |

---

## How to Prove This Explanation Wrong

Run a specialist-model benchmark under two controlled setups:

1. Send exact workblock multiples of word pieces to every specialist using large groups. This eliminates partial workblocks completely.
2. Turn off middle-result recomputation when all data fits in main memory and memory wire speed exceeds math demand.

If count rounding still beats standard grouped math in test 1, the filler-row explanation fails. If cutting saved memory still speeds up test 2, the memory-wait explanation fails.

---

## Pinned Sources, Verification Scripts, and Review Limits

- **Pinned Source Path:** `research/deep-surveys/sonicmoe-io-tile-roofline.md`
- **Pinned Source SHA-256:** `41b515df63c9e3bbfbd85e71bbae3532c888fe900f2af7993ca1fd36bf6b3c98`
- **Deterministic Lab Anchor:** `labs/lab10_sonicmoe_io_tile_roofline.py`
- **Evidence Boundary:** The pinned survey covers selected sections of arXiv:2512.14080 and Lecture 6. It omits full layer-by-layer tests across every text length, specialist count, and server network layout.
- **Governance Status:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. These gates remain closed until human Meaning Review and external held-out verification complete.
