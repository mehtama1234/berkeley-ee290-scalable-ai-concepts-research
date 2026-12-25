# From Chip Memory Walls to Verified Multi-Week Reasoning Systems

`review_status: draft_awaiting_meaning_review` · `claims_allowed: false`

A plain-language guide to large-scale AI training, serving, and safety in UC Berkeley EE 290/194. It spans 12 deep surveys and 13 deterministic verification labs.

## Why Raw Chip Speed Rarely Sets Real-World Training or Serving Throughput

**Why do AI clusters stall on memory wires, server cables, straggler rollouts, and proxy goals even with fast math units?**

Scaling AI from one chip to thousands of chips hits six physical, data, or incentive limits. Those limits are **waiting on data movement** (`waiting_or_movement`) and **hard chip or length boundaries** (`boundary_constraint`). They also include **delayed feedback from long runs or unverified steps** (`feedback_or_delay`) and **finite unique training data** (`sample_support`). The final two are **noisy gradient information** (`information`) and **proxy metrics that fight the real goal** (`incentive_or_proxy_gap`).

## 1. On-Chip on-chip fast memory Tiling and Tile-Aware Rounding Break the Memory-Movement Wall (`waiting_or_movement`)

**Why do fast matrix-multiply units sit idle during naive attention and sparse specialist routing, and how do on-chip fast memory tiling and tile-aware rounding restore throughput?**

Every graphics chip has two ceilings: peak math speed and off-chip memory (`HBM`) wire speed. On an H100, math units multiply numbers hundreds of times faster than main memory feeds them (`lab01_roofline_io_and_kernel_tiling`). A single-row matrix multiply (`M=1`) starves the math units, whereas large batches (`M=1024`) keep them saturated. Naive long-context attention writes a giant score table to main memory on every head. Keeping small workblocks inside fast on-chip `SRAM` with online softmax avoids repeated main-memory round trips. In sparse specialist layers, uneven word counts force zero-padding waste in grouped multiplies (`lab01`). **SonicMoE** (`lab10_sonicmoe_io_tile_roofline`, `arXiv:2512.14080`) overlaps memory transfers and cuts activation memory. It also rounds routed counts to hardware tiles so almost every slot carries real work.

## 2. Sparse Specialists, Latent Caches, and Hybrid Layers Decouple Capacity From Long-Context Cost (`boundary_constraint`)

**Why do dense models force per-word math and past-word memory to grow linearly, and why do sparse specialists still demand full chip memory?**

Standard Multi-Head Attention (`MHA`) stores full per-head chat notes (`lab02_moe_latent_kv_and_sparse_long_context`). Those notes grow linearly with conversation length and quickly outgrow model weights. Grouped-Query Attention (`GQA-8`) shares notes across head groups. **Multi-Head Latent Attention (`MLA`)** projects each word into a compact low-rank vector (`lab11_deepseek_v3_mla_moe_fp8`). That low-rank compression shrinks per-word storage dramatically, and a **Hybrid Mamba-Attention** layout shrinks it even further so many long conversations fit on one chip. Meanwhile, a `30B-A3B` sparse specialist model activates only a fraction of weights per word, yet still holds every specialist's weights in chip memory (`lab02`). Skewed routing then stalls all specialists behind the single busiest one. DeepSeek-V3 (`arXiv:2412.19437`) pairs `MLA` with out-of-graph bias nudges (`lab11`), evening out specialist load without fighting next-word prediction.

## 3. Five-Axis Cluster Splitting Keeps Frequent Syncs Inside Fast Box Wires (`waiting_or_movement`)

**Why does a 70-billion-weight model overflow an 80 GB chip, and why does crossing inter-box cables stall layer-width splitting?**

Training a `70B` model in mixed precision with AdamW stores weights, gradients, and optimizer tables (`lab03_multi_dimensional_parallelism_and_communication`). That static state far exceeds one `80 GiB` chip. Full-copy Data Parallelism (`DP`) overflows immediately, whereas 64-way sharded `FSDP` splits static state across chips so each chip fits comfortably. Across servers, fast intra-box `NVLink` (`900 GB/s`) drops sharply to slower inter-box `InfiniBand` cables (`50–100 GB/s`). Splitting one layer across chips inside a fast intra-box link stays compute-busy, whereas splitting across slower box-to-box cables stalls every step waiting on partial sums. Feeding more microbatches (`M=8` → `M=64`) across `PP=8` pipeline stages fills the pipe and shrinks startup and drain bubbles.

## 4. Inference-Aware Overtraining, Finite Unique Data, and Matrix Updates (`sample_support`, `information`)

**Why does training a smaller model far past Chinchilla's 20-to-1 ratio cut total lifecycle cost, and why do repeated samples and scalar optimizers stall?**

Training-only Chinchilla scaling picks a larger model (`10.0B` in `lab04_pretraining_data_scaling_and_matrix_optimizers`) because it ignores future serving traffic. When a model serves trillions of words, every extra billion weights must be read from main memory on every generated word. Training a compact model (`3.0B` in `lab04`; `8B` in `lab12`) on far more text cuts lifetime compute substantially. That shift matches recent lifecycle scaling findings (`arXiv:2401.00448`, `arXiv:2604.01411v1`). However, unique high-signal data is finite, and repeating the same corpus yields shrinking marginal learning per pass (`lab04`). On ill-conditioned weight matrices, equalized matrix updates (`Muon` / `MARS-M`, `arXiv:2510.21800`) keep flat directions moving instead of stalling (`lab04`, `lab13_mars_muon_optimizers`).

## 5. Long Reasoning Rollouts Turn Reinforcement Learning Into an Inference Bottleneck (`feedback_or_delay`)

**Why does reasoning reinforcement learning spend almost all of its wall-clock time generating candidate answers instead of updating weights?**

In reasoning reinforcement learning (`RLVR` / `GRPO`), each step samples long chain-of-thought answers with heavy-tailed lengths (`lab05_posttraining_rlvr_and_reasoning_inference`). Synchronous batches wait at a shared barrier for the single longest runaway reasoning trace, leaving most chips idle during answer generation. Capping runaway lengths and decoupling answer generation from weight updates eliminates that lockstep barrier stall. Furthermore, on overly hard prompts (`p = 0.05`), most `G = 8` groups fail every attempt and produce zero reward contrast. Scheduling mid-difficulty prompts (`p = 0.45`) restores pass/fail contrast inside almost every group.

## 6. Disaggregated Serving, Verified Agent Harnesses, and Layered Guardrails (`waiting_or_movement`, `feedback_or_delay`, `incentive_or_proxy_gap`)

**Why do colocated prompt/reply serving, unverified 20-step agents, and static refusal scores fail in production?**

- **Disaggregated Serving (`lab06_disaggregated_inference_and_kv_serving`):** Prompt reading saturates math units and freezes live reply writing whenever both workloads share a chip. Splitting read and write pools over fast `400G RDMA` isolates both workloads and keeps streaming smooth, whereas slow `10G Ethernet` breaks handoff. Replacing a single-core Python GIL router with a multi-core router stops CPU serialization from starving downstream chips.
- **Verified Agent Harnesses (`lab07`):** Over `20` steps, even a `0.90` per-step pass rate compounds into frequent full-run failures (`0.90^20`). That retry tax inflates spend far beyond raw word prices. Step-level checks catch errors locally before they cascade, and structured log trimming stops prompt length from exploding across turns.
- **Layered Guardrails & Open-Weight Tamper Resistance (`lab08_deployment_guardrails_and_open_weight_safety`):** A single built-in refusal filter leaks whenever phrasing, encoding, or hidden document text shifts. Multi-stage runtime checks plus tool allowlists close single-point bypasses. Tamper-resistant training (`TAR`, `arXiv:2408.00761`) hardens open weights against short fine-tuning attacks at a clear benign-accuracy trade-off.
- **Horizon-3 Weight Packing & Test-Time Co-Design (`lab09_horizon3_hardware_testtime_codesign`):** Under illustrative scenario assumptions (`production_claims_allowed: false`), `W4A16` weight packing cuts loaded weight bytes fourfold. That raises small-batch chip utilization. Compact multi-try search beats one large try only when the checker is reliable; noisy checkers erase that gain.

## How Every Scaling Experiment Tests Compute, Memory, and Latency

| Lab | Topic | Limit | Core Physical Mechanism Verified |
| --- | --- | --- | --- |
| 01 | Roofline & SRAM Tiling | `waiting_or_movement` | Math units outrun main memory by hundreds of ops/byte; on-chip `SRAM` workblocks avoid repeated round trips |
| 02 | Sparse Specialists & Latent KV | `boundary_constraint` | Full chat notes grow linearly and outgrow weights; low-rank `MLA` and hybrid layers fit many concurrent users |
| 03 | 5-Axis Parallelism | `waiting_or_movement` | `FSDP` shards `70B` state to fit `80 GiB`; intra-box `NVLink` stays compute-busy while cross-box `TP` stalls every step |
| 04 | Lifecycle Scaling & Matrix Updates | `sample_support` | Overtraining smaller models lowers lifetime serving reads; equalized matrix updates avoid flat-slope stalls |
| 05 | Reasoning RL Rollouts | `feedback_or_delay` | Lockstep batches wait on the longest trace; length caps, async workers, and mid-difficulty prompts restore utilization |
| 06 | Disaggregated Serving | `waiting_or_movement` | Prompt bursts freeze shared reply chips; fast-RDMA split pools and multi-core routing isolate streaming latency |
| 07 | Agent Harness & Compaction | `feedback_or_delay` | Unchecked `20`-step reliability decays as `p^20`; local step checks and log trimming stop compounding retry spend |
| 08 | Guardrails & Tamper Resistance | `incentive_or_proxy_gap` | Single-layer refusal leaks on phrasing shifts; 4-layer runtime checks and `TAR` close single-point bypasses |
| 09 | W4A16 & Test-Time Co-Design | `waiting_or_movement` | 4-bit weights quarter memory traffic and lift small-batch use; multi-try search depends on low checker noise |
| 10 | SonicMoE Tile Rounding | `waiting_or_movement` | Rounding routed specialist counts to hardware tiles removes dead zero-padding and trims activation memory |
| 11 | DeepSeek-V3 MLA & Aux-Free | `incentive_or_proxy_gap` | Low-rank latent notes shrink per-word cache drastically; bias-only balancing avoids fighting next-word loss |
| 12 | Beyond Chinchilla T2 Scaling | `boundary_constraint` | High-traffic serving shifts optimal size down from `70B` to overtrained `8B` at matched quality |
| 13 | MARS-M Variance Reduction | `information` | Variance-reduced matrix updates dampen noisy gradient swings and converge cleaner than plain SGD |
