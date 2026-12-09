# SonicMoE IO-Aware Kernel Overlap & Tile-Aware Token Rounding — Clean Companion Writeup

> **Domain:** `berkeley-ee290-scalable-ai-concepts-research` · **Fundamental Limit:** `waiting_or_movement` · **Status:** `draft_awaiting_meaning_review`

## 1. Plain-Language Takeaway
**Puzzle:** Why does sending work to only a few specialists still leave fast chips waiting on empty boxes and slow memory trips?

Fast chips work on fixed-size boxes of items at once, so small groups leave most of each box empty. Saving every intermediate note to slow memory also forces the chip to wait between steps. Rounding group sizes to fit full boxes and overlapping memory trips with math cuts both waits. This changes the answer whenever groups are small and memory is tight, not when one huge group fills every box.

## 2. 5-Rung Why-Ladder
1. **What changed:** SonicMoE minimizes intermediate activation caching, overlaps HBM memory loads with tensor-core math, and rounds per-expert token counts to hardware tile boundaries.
2. **Why it helps:** Overlapping memory transfers with compute hides memory-wait cycles, while tile-aware token rounding eliminates wasted multiply-add cycles on zero-padded entries in Grouped GEMM.
3. **Why that matters:** It removes two hardware stalls simultaneously: less HBM traffic cuts memory bandwidth pressure and activation footprint by 45%, and fewer padded zeros turn idle tile slots into real token throughput (1.86x over ScatterMoE BF16 on H100).
4. **Simple picture:** Instead of shipping half-empty pallets on a truck and stopping the assembly line to write down every intermediate measurement, you fill each pallet cleanly and hand parts to the next worker while the truck is still unloading.
5. **What would disprove it:** If replacing tile-aware rounding with exact zero-padding and disabling HBM-compute overlap on a fine-grained 7B MoE leaves H100 tokens/day and activation memory unchanged, the explanation is false.

## 3. Analogy & Where It Breaks
- **Familiar example:** A bakery only bakes trays of 12 muffins at a time. When 13 customers order blueberry and 14 order bran, the oven runs four mostly empty trays instead of two full ones.
- **Where it breaks:** In a bakery, rounding an order changes how many muffins a customer gets, whereas token rounding slightly adjusts routing capacity while keeping downstream model quality intact.

## 4. Active-Recall Transfer Check
- **Scenario:** A warehouse robot arm picks items in fixed batches of 16 bins. Orders arrive split across 32 tiny aisles with 3 items each, and the robot writes every barcode to a slow central database before moving.
- **Question:** *Why is the warehouse slow, and what two changes fix it?*
- **Strong answer:** Identifies both wasted capacity from partially filled 16-bin batches and stalls from synchronous central database writes; proposes batching/rounding aisle picks to 16 and overlapping database logging with arm movement.
- **Common misconception:** Assumes buying a faster robot arm alone fixes the bottleneck even though the arm spends most cycles waiting on database writes and carrying empty bins.
