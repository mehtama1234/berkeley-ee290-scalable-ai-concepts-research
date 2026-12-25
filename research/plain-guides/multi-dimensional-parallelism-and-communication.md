# Why Splitting a Large Model Across Slow Cables Leaves Expensive Chips Sitting Idle

- **Pinned Source:** `research/deep-surveys/multi-dimensional-parallelism-and-communication.md`
- **Pinned Source SHA-256:** `070771a11d39b2428f7ed61544062bd1e05f9ea5dd0e609e0c7d7b2f499573e5`
- **Verification Lab:** `labs/lab03_multi_dimensional_parallelism_and_communication.py`
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Why Frequent Sync Steps Across Slower Box-to-Box Cables Freeze Large Chip Fleets

Why does adding more chips to train a giant AI model often leave expensive chips waiting on cables instead of doing math?

Training a 70-billion-number model in standard mixed precision needs roughly **16 bytes per stored number** for its permanent training records. That totals **1,043.1 GiB** before saving any middle work, which cannot fit inside one 80 GB chip.

Splitting the model across many chips solves the memory cap, yet every split forces chips to mail numbers back and forth. Slower box-to-box cables between separate server boxes move data roughly **10x slower** than fast same-box cables inside one box. Putting frequent, must-wait exchanges across slow box-to-box cables stalls the entire fleet.

---

## Everyday Words Mapped to Formal Engineering Names

| Everyday Words | Formal Engineering Name | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Copy model, split data | Data Parallelism (DP) | Keeps a full weight copy on every chip, splits text groups, and averages learning updates via AllReduce. |
| Split stored training records | Fully Sharded Data Parallelism (FSDP / ZeRO) | Splits weights, learning signals, and optimizer records across chips; gathers weights right before use. |
| Split math inside each layer | Tensor Parallelism (TP) | Splits number grids inside one layer across chips; requires two stopping AllReduce syncs per layer. |
| Split layers into assembly stages | Pipeline Parallelism (PP) | Places consecutive layers on different chips; passes only small layer outputs but creates startup and drain gaps. |
| Split specialists across chips | Expert Parallelism (EP) | Places different specialist sub-networks on different chips and swaps word pieces via AllToAll messages. |
| Fast same-box cables | Intra-node NVLink | High-speed direct links between chips inside one server box (about 900 GB/s two-way per H100). |
| Slower box-to-box cables | Inter-node InfiniBand / RoCE | Network cables linking separate server boxes (about 50 to 100 GB/s per chip, roughly 10x slower). |

---

## Five Whys: Why Multi-Chip Clusters Stall When Splits Cross the Cable Speed Cliff

1. **Why can one 80 GB chip not train a 70-billion-number model by itself?**
   Permanent records take 16 bytes per number. That covers 2 bytes for weights, 2 for learning signals, 4 for master copies, and 8 for optimizer averages.
2. **Why does copying the model onto 64 chips with plain data splitting still fail?**
   Plain data splitting keeps all 1,043.1 GiB of permanent records on every single chip. Every chip still runs out of memory immediately.
3. **Why does splitting math inside every layer across separate server boxes crush training speed?**
   Inside-layer splitting requires two stopping syncs per layer on both forward and learning passes. Crossing 50 to 100 GB/s box-to-box cables turns math time into cable waiting.
4. **Why do stage-by-stage layer splits and 1,000-chip fleets still lose speed even with small messages?**
   Early and late stages sit idle during startup and finish gaps. Across 1,000 or more chips, one slow or failed chip pauses every lockstep check-in.
5. **Why do physical cables dictate model splitting instead of software preference?**
   It hits the fundamental limit of `waiting_or_movement`. The 10x speed cliff between same-box and box-to-box cables forces stopping exchanges to stall on slow wires.

---

## Split Records, Same-Box Layer Splits, and Deep Work Streams Keep Chip Fleets Busy

### Four Wiring Rules Match Each Model Split to Physical Cable Speed

- **Split Stored Training Records Across Chips (FSDP / ZeRO-3):** Dividing working numbers, learning signals, and optimizer records across 64 chips slashes per-chip memory. In `labs/lab03_multi_dimensional_parallelism_and_communication.py`, permanent records drop from **1,043.1 GiB** to **16.3 GiB** per chip. That fits comfortably inside one 80 GiB H100 chip.
- **Keep Stopping Splits Inside One Box:** Keep inside-layer splitting (Tensor Parallelism) inside one server box on 900 GB/s same-box cables. Place stage splits, specialist splits, and record splits across boxes with hidden overlap. In `labs/lab03_multi_dimensional_parallelism_and_communication.py`, one layer takes **7.17 ms** of math. An 8-way split takes **2.09 ms** over fast same-box cables, yet jumps to **18.79 ms** over slower box-to-box cables. Cable wait then exceeds math time.
- **Shrink Stage Gaps:** In stage-by-stage splitting, feeding far more small work chunks (microbatches) than stages shrinks idle startup and drain gaps. In `labs/lab03_multi_dimensional_parallelism_and_communication.py`, raising 8-stage work chunks from **8** to **64** drops idle gap time from **46.7%** to **9.9%**.
- **Hide Box-to-Box Messages:** DeepSeek-V3 hits **180,000 H800 chip-hours per trillion word pieces** (3.7 days on **2,048 H800** chips). It reaches that speed by overlapping box-to-box transfers with 8-bit math. NVIDIA NeMo AutoModel unifies PyTorch DTensor and FSDP2 with custom chip programs to avoid maintaining separate training codebases.

### What Each Splitting Rule Saves and What It Costs

| Splitting Choice | Verified Gain | Concrete Cost or Failure Mode |
| :--- | :--- | :--- |
| Split stored records across 64 chips (FSDP / ZeRO-3) | Cuts 70B permanent records from 1,043.1 GiB to 16.3 GiB/chip (lab03) | Adds gather and scatter traffic that must stay hidden behind active math. |
| Split math inside each layer (8-way TP) | Divides layer math; only 2.09 ms cable time on same-box links (lab03) | Jumps to 18.79 ms over slower box-to-box cables, stalling chips past layer math time. |
| Split layers into 8 stages (PP) | Tiny boundary messages; 9.9% idle gap at 64 work chunks | Wastes 46.7% of chip time at 8 work chunks; demands large total text batches. |
| 1,000+ chip fleet runs | Supports giant runs (such as 2,048 H800 chips) | Slow chips, heat throttling, silent bit errors, and restarts pause lockstep syncs. |

---

## How to Prove This Explanation Wrong

Run 8-way inside-layer splitting across separate server boxes whose box-to-box cables match same-box cable speed (about 900 GB/s). Keep hardware failures at zero and feed far more work chunks than pipeline stages.

Under those conditions, cross-box layer splitting and deep stage pipelines should show tiny cable waits and idle gaps. If cross-box layer splitting still stalls heavily despite matched cable speed, the cable-cliff explanation is incomplete.

---

## Pinned Sources, Verification Scripts, and Review Limits

- **Pinned Source Path:** `research/deep-surveys/multi-dimensional-parallelism-and-communication.md`
- **Pinned Source SHA-256:** `070771a11d39b2428f7ed61544062bd1e05f9ea5dd0e609e0c7d7b2f499573e5`
- **Deterministic Lab Anchor:** `labs/lab03_multi_dimensional_parallelism_and_communication.py`
- **Governance Status:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. These gates stay closed until human Meaning Review and external held-out cluster telemetry confirm every operational assumption.
