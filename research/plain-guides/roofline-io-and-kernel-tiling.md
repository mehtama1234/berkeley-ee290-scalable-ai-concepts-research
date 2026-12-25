# Why Fast AI Chips Spend Most of Their Time Waiting on Memory Wires, Not Doing Math

- **Pinned Source:** `research/deep-surveys/roofline-io-and-kernel-tiling.md`
- **Pinned Source SHA-256:** `a9cb358a838f9e4a335862c46d55af1be7edfb6dc19b2820f164aecae6d80928`
- **Verification Lab:** `labs/lab01_roofline_io_and_kernel_tiling.py`
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Fast Chips Sit Mostly Idle While Waiting for Data From Slow Main Memory

Why does a fast AI chip spend 65% to 80% of a real run doing nothing?

Every AI chip (GPU) has two separate speed limits. One limit is how fast its math circuits multiply numbers. The second limit is how fast its slow main chip memory can deliver those numbers.

In real training and live serving, teams often measure only 20% to 35% of peak math speed. The math circuits are ready, yet they wait for bytes to cross the memory wires.

Doing fewer math steps does not speed up a job that is already waiting on memory. To finish sooner, the program must make fewer round trips to slow main chip memory.

---

## Everyday Words Mapped to Formal Engineering Names

| Everyday Words | Formal Engineering Name | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Top math speed | Peak arithmetic throughput (FLOP/s) | Maximum multiply-add steps per second on the chip's matrix math units (Tensor Cores). |
| Memory wire speed | High-bandwidth memory bandwidth (HBM bytes/s) | Maximum bytes moved per second between slow main chip memory and the processor. |
| Math per byte moved | Arithmetic intensity ($I = F / B$) | Total math steps divided by total bytes read from and written to main memory. |
| Balance point | Hardware ridge point ($I^* = \pi / \beta$) | Minimum math steps per byte needed to keep math circuits busy instead of waiting. |
| Tiny fast on-chip scratchpad | Static random-access memory (SRAM) | Small, very fast memory built directly beside the math circuits on the same chip. |
| Small on-chip workblocks | Kernel tiling (FlashAttention) | Splitting large number tables into small blocks that finish inside the fast on-chip scratchpad. |
| Real chip usage | Model FLOPs Utilization (MFU) | Share of peak math speed that a real training or serving run actually reaches. |

---

## Five Whys: Why Faster Math Circuits Still Wait on Slow Memory Wires

1. **Why do real AI runs use only 20% to 35% of a chip's top math speed?**
   Many steps do too few math operations for each byte they move to and from slow main chip memory.
2. **Why does doing too little math per byte force the math circuits to sit idle?**
   Real speed is capped by whichever finishes slower: the math circuits or the memory wires. Below the chip's balance point, memory delivery always finishes last.
3. **Why do standard word-matching layers move so many bytes to slow main memory?**
   They compare every short word piece against every other word piece and write the full score table to main memory. At 32,768 word pieces in 16-bit numbers, one matching group writes 2.0 GiB of scores.
4. **Why do specialist model layers also stall even though they skip most stored numbers?**
   They save large middle results to main memory for the later learning pass. They also pad uneven specialist groups with zeros to fill fixed hardware blocks.
5. **Why does this waiting problem get worse even when newer chips add faster math circuits?**
   Math circuits grow faster than off-chip memory wires, hitting the physical limit of `waiting_or_movement`. Moving bytes across the memory gap takes longer than multiplying them.

---

## Keeping Small Workblocks Inside Fast On-Chip Memory Ends Repeated Main-Memory Trips

### Three Real Changes That Keep Chip Math Circuits Fed

- **Reuse Loaded Numbers:** In `labs/lab01_roofline_io_and_kernel_tiling.py`, an H100 chip needs **295.2** math steps per byte to stay busy. Running a 16-bit number-grid multiply on 1 request reaches only **0.3%** of peak speed. Grouping 1,024 requests together reaches **100.0%** because each loaded weight serves 1,024 answers.
- **On-Chip Word Matching (FlashAttention):** The program splits score tables into small on-chip workblocks instead of writing them to slow main memory. It updates running row highs and totals on the fly, then recomputes scores during the learning pass. The math result matches exactly. In `labs/lab01_roofline_io_and_kernel_tiling.py`, keeping quadratic 32,768-piece score tables on chip removes repeated trips across slow main memory wires.
- **Overlapped Reads and Clean Counts (SonicMoE):** Specialist layers (Mixture-of-Experts) overlap memory reads with math to avoid pauses and save fewer middle results. Rounding each specialist's word-piece count to a hardware block size removes zero-padding waste. On H100 chips for a 7-billion-number specialist model, this cuts saved middle results by **45%** and reaches **1.86x** speed over ScatterMoE. On 64 H100 chips, it trains **213 billion** word pieces per day, matching **225 billion** on 96 H100 chips. On Blackwell chips, it adds **25%** forward and **15%** backward speedups over DeepGEMM. Under high sparsity, count rounding adds **1.16x** extra speedup. In `labs/lab01_roofline_io_and_kernel_tiling.py`, naive zero-padding wastes **43.3%** of grouped math, and block-aligned rounding eliminates those empty padded tiles.

### What Each Speedup Costs in Extra Work or Custom Code

| Change Made | Measured Gain | Real Cost or Limit |
| :--- | :--- | :--- |
| Group many requests together | Lifts H100 usage from 0.3% (1 request) to 100.0% (1,024 requests) | Live single-user chat cannot wait to collect 1,024 requests without adding delay. |
| Small on-chip workblocks (FlashAttention) | Keeps quadratic 32,768-piece score tables on chip with exact math | Repeats score math during the learning pass instead of saving the big table. |
| Overlapped reads and block rounding (SonicMoE) | Cuts saved middle data 45%; 1.86x H100 speed; 1.16x extra rounding gain | Requires custom chip programs and small routing adjustments for specialist groups. |

---

## How to Prove This Explanation Wrong

Test total runtime under two clean conditions:

1. Run a huge dense number-grid multiply (4,096 or more on every side) that already does far more math per byte than the balance point.
2. Run or simulate a chip where slow main memory wires match the speed of the tiny fast on-chip scratchpad.

If splitting into small workblocks or recomputing scores still speeds up either test, the memory-wire explanation is wrong. In both tests, extra workblock steps should add math work with almost zero time saved.

---

## Pinned Sources, Verification Scripts, and Review Limits

- **Pinned Source Path:** `research/deep-surveys/roofline-io-and-kernel-tiling.md`
- **Pinned Source SHA-256:** `a9cb358a838f9e4a335862c46d55af1be7edfb6dc19b2820f164aecae6d80928`
- **Deterministic Lab Anchor:** `labs/lab01_roofline_io_and_kernel_tiling.py`
- **Governance Status:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. These gates stay closed until a human completes Meaning Review and checks every claim on live hardware telemetry.
