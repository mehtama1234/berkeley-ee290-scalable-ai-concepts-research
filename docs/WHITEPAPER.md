# From Chip Memory Walls to Verified Multi-Week Reasoning Systems

`review_status: draft_awaiting_meaning_review` · `claims_allowed: false` · `production_authorized: false`

A plain-language guide to large-scale AI training, serving, and safety in UC Berkeley EE 290/194. It spans 12 deep surveys and 13 deterministic verification labs.

## Why Raw Chip Speed Rarely Sets Real-World Training or Serving Throughput

**Why do AI clusters stall on memory wires, server cables, straggler rollouts, and proxy goals even with fast math units?**

Running AI from one chip to thousands of chips hits six physical, data, or incentive limits. Those limits are **waiting on data movement** (`waiting_or_movement`) and **hard chip or length boundaries** (`boundary_constraint`). They also include **delayed feedback from long runs or unverified steps** (`feedback_or_delay`) and **finite unique training data** (`sample_support`). The final two are **noisy gradient information** (`information`) and **proxy metrics that fight the real goal** (`incentive_or_proxy_gap`).

## 1. Fast On-Chip Scratchpad Workblocks and Hardware-Aligned Rounding Break the Memory-Movement Wall (`waiting_or_movement`)

**Why do fast matrix-multiply units sit idle during naive attention and sparse specialist routing, and how do on-chip scratchpad workblocks and aligned rounding restore throughput?**

Every graphics chip has two ceilings: peak math speed and slow main chip memory wire speed. On an H100, math units multiply numbers hundreds of times faster than main memory feeds them (`lab01`). A single-row matrix multiply (`M=1`) starves the math units, whereas large batches (`M=1024`) keep them saturated. Naive long-context attention writes a giant score table to slow main chip memory on every head. Keeping small on-chip workblocks inside the fast on-chip scratchpad with online softmax avoids repeated main-memory round trips. In specialist model parts, uneven word counts force zero-padding waste in grouped multiplies (`lab01`). Block-aligned specialist routing (`lab10`, `arXiv:2512.14080`) overlaps memory transfers and cuts activation memory. It also rounds routed counts to hardware block sizes so almost every slot carries real work.

## 2. Specialist Model Parts, Compressed Chat Notes, and Hybrid Layers Decouple Capacity From Long-Context Cost (`boundary_constraint`)

**Why do dense models force per-word math and past-word memory to grow linearly, and why do specialist model parts still demand full chip memory?**

Standard Multi-Head Attention stores full per-head saved chat notes (`lab02`). Those notes grow linearly with conversation length and quickly outgrow model weights. Grouped-Query Attention shares notes across head groups. **Compressed chat notes** project each word piece into one compact low-rank vector (`lab11`). That low-rank compression shrinks per-word storage dramatically. A **Hybrid Mamba-Attention** layout shrinks it even further so many long conversations fit on one chip. Meanwhile, a `30B-A3B` sparse specialist model activates only a fraction of weights per word piece, yet still holds every specialist's weights in chip memory (`lab02`). Skewed routing then stalls all specialists behind the single busiest one. DeepSeek-V3 (`arXiv:2412.19437`) pairs compressed chat notes with out-of-graph bias nudges (`lab11`), evening out specialist load without fighting next-word prediction.

## 3. Five-Axis Cluster Splitting Keeps Frequent Syncs Inside Fast Same-Box Cables (`waiting_or_movement`)

**Why does a 70-billion-weight model overflow an 80 GB chip, and why does crossing inter-server cables stall layer-width splitting?**

Training a `70B` model in mixed precision stores weights, gradients, and update tables (`lab03`). That static state far exceeds one `80 GiB` chip. Full-copy data parallelism overflows immediately, whereas 64-way split training state slices static state across chips so each chip fits comfortably. Across servers, fast same-box chip cables (`900 GB/s`) drop sharply to slower inter-server cables (`50–100 GB/s`). Splitting one layer across chips inside a fast same-box link stays compute-busy, whereas splitting across slower inter-server cables stalls every step waiting on partial sums. Feeding more microbatches (`M=8` → `M=64`) across `8` pipeline stages fills the pipe and shrinks startup and drain bubbles.

## 4. Serving-Aware Overtraining, Finite Unique Data, and Equalized Matrix Updates (`sample_support`, `information`)

**Why does training a smaller model far past the 20-to-1 text-to-weight ratio cut total lifecycle cost, and why do repeated samples and scalar updates stall?**

Training-only sizing rules pick a larger model (`10.0B` in `lab04`) because they ignore future serving traffic. When a model serves trillions of word pieces, every extra billion weights must be read from main memory on every generated word piece. Training a compact model (`3.0B` in `lab04`; `8B` in `lab12`) on far more text cuts lifetime compute substantially. That shift matches recent lifecycle sizing findings (`arXiv:2401.00448`, `arXiv:2604.01411v1`). However, unique high-signal data is finite, and repeating the same corpus yields shrinking marginal learning per pass (`lab04`). On ill-conditioned weight matrices, variance-reduced equalized matrix updates (`arXiv:2510.21800`) keep flat directions moving instead of stalling (`lab04`, `lab13`).

## 5. Long Reasoning Rollouts Turn Practice Training Into a Generation Bottleneck (`feedback_or_delay`)

**Why does checked practice training spend almost all of its wall-clock time generating candidate answers instead of updating weights?**

In checked practice training, each step samples long chain-of-thought answers with heavy-tailed lengths (`lab05`). Synchronous batches wait at a shared barrier for the single longest runaway reasoning trace, leaving most chips idle during answer generation. Capping runaway lengths and decoupling answer generation from weight updates eliminates that lockstep barrier stall. Furthermore, on overly hard prompts (`p = 0.05`), most `8`-try groups fail every attempt and produce zero reward contrast. Scheduling mid-difficulty prompts (`p = 0.45`) restores pass/fail contrast inside almost every group.

## 6. Split-Phase Serving, Verified Agent Harnesses, and Layered Guardrails (`waiting_or_movement`, `feedback_or_delay`, `incentive_or_proxy_gap`)

**Why do colocated prompt/reply serving, unverified 20-step agents, and static refusal scores fail in production?**

- **Split-Phase Serving (`lab06`):** Prompt reading saturates math units and freezes live reply writing whenever both workloads share a chip. Splitting read and write pools over fast `400G` inter-server cables isolates both workloads and keeps streaming smooth, whereas slow `10G Ethernet` breaks handoff. Replacing a single-thread lock Python router with a multi-core router stops CPU serialization from starving downstream chips.
- **Verified Agent Harnesses (`lab07`):** Over `20` steps, even a `0.90` per-step pass rate compounds into frequent full-run failures (`0.90^20`). That retry tax inflates spend far beyond raw word-piece prices. Step-level checks catch errors locally before they cascade, and structured log trimming stops prompt length from exploding across turns.
- **Layered Guardrails & Open-Weight Tamper Resistance (`lab08`):** A single built-in refusal filter leaks whenever phrasing, encoding, or hidden document text shifts. Multi-stage runtime checks plus tool allowlists close single-point bypasses. Tamper-resistant training (`arXiv:2408.00761`) hardens open weights against short fine-tuning attacks at a clear benign-accuracy trade-off.
- **Horizon-3 Weight Packing & Test-Time Co-Design (`lab09`):** Under illustrative scenario assumptions (`production_claims_allowed: false`), short 4-bit weight packing cuts loaded weight bytes fourfold. That raises small-batch chip utilization. Compact multi-try search beats one large try only when the checker is reliable; noisy checkers erase that gain.

## How Every Verification Lab Tests Compute, Memory, and Latency

| Lab | Topic | Limit | Core Physical Mechanism Verified |
| --- | --- | --- | --- |
| 01 | Chip Balance & Scratchpad Workblocks | `waiting_or_movement` | Math units outrun main memory by hundreds of ops/byte; fast on-chip scratchpad workblocks avoid repeated round trips |
| 02 | Specialist Parts & Compressed Notes | `boundary_constraint` | Full saved chat notes grow linearly and outgrow weights; compressed chat notes and hybrid layers fit many concurrent users |
| 03 | 5-Axis Cluster Splitting | `waiting_or_movement` | Split training state fits `70B` inside `80 GiB`; same-box chip cables stay compute-busy while cross-box layer splits stall every step |
| 04 | Lifecycle Sizing & Matrix Updates | `sample_support` | Overtraining smaller models lowers lifetime serving reads; equalized matrix updates avoid flat-slope stalls |
| 05 | Checked Practice Rollouts | `feedback_or_delay` | Lockstep batches wait on the longest trace; length caps, async workers, and mid-difficulty prompts restore utilization |
| 06 | Split-Phase Serving | `waiting_or_movement` | Prompt bursts freeze shared reply chips; fast inter-server split pools and multi-core routing isolate streaming latency |
| 07 | Agent Harness & Compaction | `feedback_or_delay` | Unchecked `20`-step reliability decays as `p^20`; local step checks and log trimming stop compounding retry spend |
| 08 | Guardrails & Tamper Resistance | `incentive_or_proxy_gap` | Single-layer refusal leaks on phrasing shifts; 4-layer runtime checks and tamper resistance close single-point bypasses |
| 09 | 4-Bit Packing & Test-Time Co-Design | `waiting_or_movement` | Short 4-bit weights quarter memory traffic and lift small-batch use; multi-try search depends on low checker noise |
| 10 | Block-Aligned Specialist Rounding | `waiting_or_movement` | Rounding routed specialist counts to hardware blocks removes dead zero-padding and trims activation memory |
| 11 | DeepSeek-V3 Notes & Bias Balancing | `incentive_or_proxy_gap` | Compressed chat notes shrink per-word storage drastically; bias-only balancing avoids fighting next-word loss |
| 12 | Beyond 20-to-1 Serving Sizing | `boundary_constraint` | High-traffic serving shifts target size down from `70B` to overtrained `8B` at matched quality |
| 13 | Variance-Reduced Matrix Updates | `information` | Variance-reduced equalized matrix updates dampen noisy gradient swings and converge cleaner than plain updates |

## Plain-English Word Key

| Plain-English Phrase | Formal Engineering Term |
| --- | --- |
| slow main chip memory | `HBM` |
| fast on-chip scratchpad | `SRAM` |
| small on-chip workblocks | `tiling` |
| chip speed-vs-memory ceiling | `Roofline` |
| saved chat notes | `KV cache` |
| compressed chat notes | `MLA` (Multi-Head Latent Attention) |
| specialist model parts | `MoE` (Mixture-of-Experts) |
| split training state | `FSDP` / `ZeRO` sharding |
| same-box chip cables | `NVLink` |
| fast inter-server cables | `RDMA` / InfiniBand |
| training-only 20-to-1 sizing rule | `Chinchilla` |
| equalized / variance-reduced matrix updates | `Muon` / `MARS-M` |
| checked practice training | `RLVR` / `GRPO` |
| prompt reading / reply writing | `Prefill` / `Decode` |
| single-thread lock | Python `GIL` |
| short 8-bit / 4-bit numbers | `FP8` / `FP4` / `INT4` quantization |
| word pieces | `tokens` |
