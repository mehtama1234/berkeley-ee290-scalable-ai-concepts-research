# Why does cutting math operations often leave a fast chip waiting?

> **Status:** `draft_awaiting_meaning_review` · `claims_allowed: false` · **Everyday words:** workbench, hallway, trips, chunks, padding

## Layer 1 — Everyday Puzzle & Plain Answer
**Puzzle:** Why can a fast chip sit mostly idle even when you shrink the total math work?

A fast chip finishes math far quicker than it can carry numbers down the hallway to its workbench. If you break work into small chunks that stay on the workbench and trim empty padding, you cut wasted trips. This stops helping once the hallway is no longer crowded and the workbench itself is already full.

## 5-Rung Why-Ladder (Fundamental Limit: `waiting_or_movement`)
1. **What changed:** FlashAttention tiles attention blocks inside fast on-chip SRAM with online softmax, while SonicMoE overlaps HBM memory transfers with compute and rounds routed MoE token groups to hardware tile sizes.
2. **Why it helps:** Keeping intermediate score matrices inside on-chip SRAM eliminates multi-gigabyte round-trips to off-chip HBM, and rounding expert token counts removes zero-padded empty rows from grouped matrix multiplies.
3. **Why that matters:** Removes the waiting_or_movement wall where Tensor Cores stall idle waiting for off-chip HBM bytes to arrive.
4. **Simple picture:** A chef who walks to the basement pantry for every single spice pinch instead of bringing one small tray to the counter.
5. **What would disprove it:** If a kernel already has arithmetic intensity far above the GPU roofline ridge point (such as a large 4096x4096 dense matrix multiply) or if off-chip HBM bandwidth matched SRAM bandwidth, SRAM tiling and IO overlap would deliver near-zero wall-clock speedup.

## Layer 2 — Familiar Example, Break Point & Transfer Check
- **Familiar situation:** A carpenter carrying a whole box of nails to the workbench in one trip instead of walking back to the shed for one nail per board.
- **Where the analogy breaks:** A carpenter cannot recompute a nail from wood, whereas FlashAttention deliberately recomputes intermediate attention scores during the backward pass because on-chip math is cheaper than storing and reloading bytes from HBM.
- **Boundary / counterexample:** Once arithmetic intensity exceeds the hardware ridge point (compute-bound regime), further HBM traffic reduction no longer accelerates wall-clock runtime.
- **Transfer puzzle:** A warehouse packing station has a high-speed robotic sealer that sits idle 75% of the shift because workers fetch one item at a time from distant aisles and pack half-empty standard cartons. *What happens if management buys a 2x faster sealer without changing aisle trips or carton packing, and what two changes actually lift output?*
  - *Strong answer:* Predicts near-zero gain from a faster sealer because aisle travel is the bottleneck; proposes batching aisle fetches onto a local staging cart (tiling) and filling standard cartons cleanly (removing padding).
  - *Common misconception:* Assumes doubling the robotic sealer's peak speed will roughly double warehouse output.

## Layer 3 — Technical Names & Provenance
- **Technical names:** **Roofline Ridge Point** (the exact ratio of math to hallway bytes where the workbench stops waiting on the hallway), **FlashAttention SRAM Tiling** (splitting tables into small workbench chunks so huge intermediates never cross the hallway), **SonicMoE Tile-Aware Token Rounding** (snapping uneven expert groups to clean chunk sizes to eliminate empty padding)
- **Source:** `research/deep-surveys/roofline-io-and-kernel-tiling.md` (SHA-256: `af0f642261fac65d…`)
- **What proof does not establish:** Measured speedups (SonicMoE 1.86x on H100 vs ScatterMoE, 25%/15% on Blackwell vs DeepGEMM) are specific to fine-grained MoE kernels and do not guarantee proportional end-to-end training gains if network AllReduce dominates.
