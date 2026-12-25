# From Chip Memory Walls to Verified Multi-Week Reasoning Systems

`review_status: draft_awaiting_meaning_review` · `claims_allowed: false`

A plain-language guide to what governs large-scale AI training, serving, and safety in UC Berkeley EE 290/194—connecting off-chip main memory memory walls, latent key-value compression, multi-axis parallelism, reasoning RL stragglers, and verified agent harnesses.

## Why Raw Chip Speed Rarely Sets Real-World Training or Serving Throughput

**Why do frontier AI clusters stall on memory wires, cross-box cables, straggler rollouts, and unverified proxy goals even when graphics chips pack thousands of fast math units?**

Scaling an AI system from one chip to thousands of chips—and from pre-training to reasoning and production serving—hits six physical, data, or incentive limits: **waiting on data movement** (`waiting_or_movement`), **hard chip or length boundaries** (`boundary_constraint`), **delayed feedback from long runs or unverified steps** (`feedback_or_delay`), **finite unique training data** (`sample_support`), **noisy gradient information** (`information`), and **proxy metrics that fight the real goal** (`incentive_or_proxy_gap`).

## 1. On-Chip on-chip fast memory Tiling and Tile-Aware Rounding Break the Memory-Movement Wall (`waiting_or_movement`)

**Why do fast matrix-multiply units sit idle during naive attention and sparse specialist routing, and how do on-chip fast memory tiling and tile-aware rounding restore throughput?**

Every graphics chip has two ceilings: peak math speed and off-chip memory (`off-chip main memory`) wire speed. On an H100, math units balance memory wires at `295.2` math steps per byte (`lab01_roofline_io_and_kernel_tiling`). A single-row matrix multiply (`M=1`) hits only `0.3%` of peak math speed, whereas `M=1024` reaches `100.0%`. Naive attention at `32,768` words writes a `2.0 GiB` score matrix per head to off-chip memory; tiling inside fast on-chip `on-chip fast memory` with online softmax cuts off-chip memory movement by **28.6x**. In sparse specialist layers, uneven word counts force `43.3%` zero-padding waste in grouped matrix multiplies (`lab01`), while **SonicMoE** (`lab10_sonicmoe_io_tile_roofline`, `arXiv:2512.14080`) overlaps memory IO, trims `45.0%` activation memory, and rounds routed counts to hardware tiles (`16,384` useful words in `16,640` rounded slots, raising tile use from `0.9014` to `0.9846`).

## 2. Sparse Specialists, Latent Caches, and Hybrid Layers Decouple Capacity From Long-Context Cost (`boundary_constraint`)

**Why do dense models force per-word math and past-word memory to grow linearly, and why do sparse specialists still demand full chip memory?**

At `128K` context, standard Multi-Head Attention (`MHA`) needs `240.0 GiB` per request—fitting `0` requests in a `40 GiB` budget (`lab02_moe_latent_kv_and_sparse_long_context`). Grouped-Query Attention (`GQA-8`) drops this to `30.0 GiB`, **Multi-Head Latent Attention (`MLA`)** compresses past-word notes **28.4x** to `8.44 GiB` (`4` concurrent requests; `56.89x` at `32K` in `lab11_deepseek_v3_mla_moe_fp8`), and a **Hybrid Mamba-Attention** layout drops it to `3.05 GiB` (`13` requests). Meanwhile, a `30B-A3B` sparse specialist model cuts active math **10.0x** (`3B` active per word) yet still holds `55.9 GiB` of weights in chip memory and suffers a **2.31x** straggler slowdown under skewed routing (`lab02`). DeepSeek-V3 (`arXiv:2412.19437`) pairs `MLA` with out-of-graph bias nudges (`lab11`), cutting routing residual error from `0.16` (penalty loss) to `3e-6` without fighting word accuracy.

## 3. Five-Axis Cluster Splitting Keeps Frequent Syncs Inside Fast Box Wires (`waiting_or_movement`)

**Why does a 70-billion-weight model overflow an 80 GB chip by 13x, and why does crossing inter-box cables stall layer-width splitting?**

Training a `70B` model in mixed precision with AdamW requires `1,043.1 GiB` of static state (`lab03_multi_dimensional_parallelism_and_communication`)—impossible under full-copy Data Parallelism (`DP`) on `80 GiB` chips, but shrinking to `16.3 GiB/chip` under 64-way sharded `FSDP`. Across nodes, fast intra-box `NVLink` (`900 GB/s`) drops sharply to inter-box `InfiniBand` (`50–100 GB/s`): `TP=8` layer-width syncs take `2.09 ms` inside a box versus `18.79 ms` across boxes (`2.62x` slower than the `7.17 ms` layer compute itself). Raising pipeline microbatches from `M=8` to `M=64` on `PP=8` stages cuts pipeline idle bubbles from `46.7%` to `9.9%`.

## 4. Inference-Aware Overtraining, Finite Unique Data, and Matrix Updates (`sample_support`, `information`)

**Why does training a smaller model far past Chinchilla's 20-to-1 ratio cut total lifecycle cost, and why do repeated samples and scalar optimizers stall?**

At target loss `2.05`, training-only Chinchilla scaling picks a `10.0B` model (`69.9` word pieces per weight, `lab04_pretraining_data_scaling_and_matrix_optimizers`). Accounting for `20T` served word pieces shifts the lifecycle optimum to a `3.0B` model overtrained to `1,560.2` word pieces per weight—cutting total lifecycle compute **2.16x** (`1.15x` in `lab12_beyond_chinchilla_t2_scaling` comparing `70B` at `20N` vs. `8B` at `15T`, `arXiv:2401.00448`, `arXiv:2604.01411v1`). However, unique high-signal data is finite: repeating `1T` unique word pieces for `8` epochs yields only `6.59` effective units (`0.82` repetition efficiency, `lab04`). On ill-conditioned weight matrices, equalized matrix updates (`Muon` / `MARS-M`, `arXiv:2510.21800`) reach `0.0083` loss vs. `0.1492` for scalar updates (`lab04`), and variance-reduced `MARS-M` beats noisy SGD (`0.5361` vs. `0.5494`, `lab13_mars_muon_optimizers`).

## 5. Long Reasoning Rollouts Turn Reinforcement Learning Into an Inference Bottleneck (`feedback_or_delay`)

**Why does reasoning reinforcement learning spend 99.2% of its wall-clock time generating candidate answers instead of updating weights?**

In reasoning reinforcement learning (`verified-reward training` / `group-scored policy updates`), each step samples long chain-of-thought answers (`mean = 3,172.5`, `max = 16,000` word pieces, `lab05_posttraining_rlvr_and_reasoning_inference`). Synchronous batches wait for the single longest straggler, leaving chips **80.2% idle**, with rollout generation consuming **99.2%** of step wall-clock time (`3.91x` speedup from `4K` capping). Furthermore, on overly hard prompts (`p = 0.05` pass rate), **66.3%** of `G = 8` groups produce zero reward variance (wasted updates) versus `1.0%` at `p = 0.45`.

## 6. Disaggregated Serving, Verified Agent Harnesses, and Layered Guardrails (`waiting_or_movement`, `feedback_or_delay`, `incentive_or_proxy_gap`)

**Why do colocated prompt/reply serving, unverified 20-step agents, and static refusal scores fail in production?**

- **Disaggregated Serving (`lab06_disaggregated_inference_and_kv_serving`):** Splitting prompt reading from reply writing over `400G RDMA` (`80.5 ms` to transfer a `4.03 GB` `16K` cache) slashes `p99` inter-word latency **18.8x** (`338.0 ms` → `18.0 ms`), whereas `10G Ethernet` (`3,221.2 ms`) breaks disaggregation. Meanwhile, a single-core Python GIL router starves `62.5%` of GPU capacity (`2.43x` multicore speedup).
- **Verified Agent Harnesses (`lab07_context_engineering_and_harness_design`):** Over `20` steps at `90%` per-step reliability, an open-loop agent succeeds only **12.2%** of the time. Adding step-level verification and local retries lifts success to **88.0%** (**7.24x**), and compacting context (`325,000` → `50,000` word pieces, `6.5x`) cuts cost per success **40.9x**.
- **Layered Guardrails & Open-Weight Tamper Resistance (`lab08_deployment_guardrails_and_open_weight_safety`):** Base-model refusal alone leaves a `37.5%` average bypass rate across `4` attack vectors; layering runtime guardrails and tool sandboxing cuts bypass **20.6x** to `1.8%`. For open weights, standard refusal drops to `3.6%` survival after `50` adaptation steps, while tamper-resistant training (`TAR`, `arXiv:2408.00761`) holds `64.1%` at `200` steps at a `10.6%` benign retain-accuracy cost.
- **Horizon-3 Weight Packing & Test-Time Co-Design (`lab09_horizon3_hardware_testtime_codesign`):** Under illustrative scenario assumptions (`production_claims_allowed: false`), `W4A16` weight packing lowers the H100 critical batch `4x` (`295.2` → `73.8`), lifting `B=64` utilization from `21.7%` to `86.7%`, while `k=8` compact-model samples reach `92.8%` `pass@k` vs. `62.0%` for one large-model sample (`60.3%` under a `35%` verifier-noise proxy).

## How Every Scaling Experiment Tests Compute, Memory, and Latency

| Lab | Topic | Limit | Key Verified Metric |
| --- | --- | --- | --- |
| 01 | Roofline & on-chip fast memory Tiling | `waiting_or_movement` | H100 ridge `295.2`; `M=1` `0.3%` util; on-chip fast memory tiling `28.6x` off-chip main memory cut |
| 02 | Sparse Specialists & Latent key-value | `boundary_constraint` | `128K` key-value: MHA `240 GiB` vs MLA `8.44` (`28.4x`) vs Hybrid `3.05` |
| 03 | 5-Axis Parallelism | `waiting_or_movement` | `70B` `1043.1 GiB` → `16.3 GiB` (`FSDP64`); `TP8` IB `2.62x` compute |
| 04 | Lifecycle Scaling & Matrix Updates | `sample_support` | Lifecycle opt `3.0B` vs `10.0B` (`2.16x` save); `0.0083` vs `0.1492` loss |
| 05 | Reasoning RL Rollouts | `feedback_or_delay` | `80.2%` sync idle; `99.2%` rollout time; `66.3%` zero-var at `p=0.05` |
| 06 | Disaggregated Serving | `waiting_or_movement` | `p99` ITL `338 → 18 ms` (`18.8x`); `400G RDMA` `80.5 ms`; GIL `62.5%` starve |
| 07 | Agent Harness & Compaction | `feedback_or_delay` | `20`-step success `12.2% → 88.0%` (`7.24x`); cost/success `40.9x` cut |
| 08 | Guardrails & Tamper Resistance | `incentive_or_proxy_gap` | Bypass `37.5% → 1.8%` (`20.6x`); TAR `64.1%` at `200` steps (`10.6%` tax) |
| 09 | W4A16 & Test-Time Co-Design | `waiting_or_movement` | Critical batch `295.2 → 73.8`; `B=64` util `21.7% → 86.7%` (unverified) |
| 10 | SonicMoE Tile Rounding | `waiting_or_movement` | `9.86% → 1.54%` pad waste (`0.9846` util); `45.0%` activation RAM cut |
| 11 | DeepSeek-V3 MLA & Aux-Free | `incentive_or_proxy_gap` | `56.89x` key-value cut at `32K`; aux-free error `3e-6` vs `0.16` penalty |
| 12 | Beyond Chinchilla T2 Scaling | `boundary_constraint` | `70B@20N` vs `8B@15T`: `1.15x` lifecycle compute ratio (`1.9366` vs `1.9485`) |
| 13 | MARS-M Variance Reduction | `information` | `MARS-M` final loss `0.5361` vs noisy SGD `0.5494` (`1.02x` ratio) |
