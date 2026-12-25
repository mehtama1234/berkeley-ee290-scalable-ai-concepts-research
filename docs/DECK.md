---

<!-- Slide 1 -->

Core Thesis · Slide 01

# Large-Scale AI Clusters Stall on Memory Movement, Stragglers, and Proxy Gaps—Not Raw Math

`review_status: draft_awaiting_meaning_review` · `claims_allowed: false`

First-principles analysis of UC Berkeley EE 290/194: from chip memory walls (`295.2` FLOP/byte H100 ridge) and `28.4x–56.9x` latent key-value compression to `40.9x` verified-agent cost savings.

### Why Fast Chips Sit Idle
- **Memory Wires:** Single-row `M=1` matrix multiply reaches `0.3%` of H100 peak (`295.2` ridge point, Lab 01).
- **Cross-Box Cables:** `TP=8` over `InfiniBand` takes `18.79 ms` vs `7.17 ms` compute (cable sync stalls layer math, Lab 03).
- **Rollout Stragglers:** Synchronous reasoning RL spends `99.2%` of wall-clock time waiting on long rollouts instead of updating weights (Lab 05).
- **Open-Loop Collapse:** Unverified `20`-step agents fail `87.8%` of the time (`12.2%` success) at `90%` per-step accuracy (Lab 07).

---

<!-- Slide 2 -->

Pillar 01 · Roofline & SonicMoE · Slide 02

## on-chip fast memory Tiling and Tile-Aware Rounding Break the Memory-Movement Wall

**Why do matrix-multiply units sit idle during naive attention and sparse specialist routing?**

### Exact Measurements (`waiting_or_movement`)
- **Attention HBM Cut (Lab 01):** At `L=32,768`, naive attention writes `2.0 GiB` per head; on-chip `SRAM` tiling with online softmax keeps score tiles on chip and skips off-chip writes.
- **SonicMoE Rounding (Lab 10):** Rounding `16,384` routed words to `16,640` tile-aligned slots raises tile utilization from `0.9014` to `0.9846` and cuts activation RAM **45.0%**.

---

<!-- Slide 3 -->

Pillar 02 · Latent key-value & Sparse Specialists · Slide 03

## Latent Caches Shrink 128K Memory While Sparse Specialists Still Need Full VRAM

**Why does past-word memory cap concurrency, and why do 3B-active sparse models still need 55.9 GiB?**

### Exact Measurements (`boundary_constraint`)
- **128K Request Memory (Lab 02):** `MHA` needs `240.0 GiB` (`0` fit in `40 GiB`), `GQA-8` `30.0 GiB`, `MLA` `8.44 GiB` (`4` fit), and Hybrid `3.05 GiB` (`13` fit).
- **30B-A3B Tradeoff (Lab 02 & Lab 11):** Active math drops **10.0x**, but `55.9 GiB` weights stay in VRAM with `2.31x` skew slowdown; out-of-graph bias nudges cut routing error from `0.16` to `3e-6` (`2.145 GiB` latent KV at `32K`).

---

<!-- Slide 4 -->

Pillar 03 · 5-Axis Parallelism · Slide 04

## Five-Axis Cluster Splitting Keeps Layer-Width Syncs Inside Fast Box Wires

**Why does a 70B model overflow 80 GB chips by 13x, and why does crossing inter-box cables stall training?**

### Exact Measurements (`waiting_or_movement`)
- **Memory Sharding (Lab 03):** `70B` static state is `1,043.1 GiB` (impossible in `DP`); `64`-way `FSDP` shrinks it to `16.3 GiB/chip`.
- **Interconnect Cliff & Bubbles:** `TP=8` inside-box `NVLink` takes `2.09 ms` vs `18.79 ms` on `InfiniBand` (cable wait exceeds `7.17 ms` compute); raising `PP=8` microbatches `M=8 → M=64` cuts bubbles `46.7% → 9.9%`.

---

<!-- Slide 5 -->

Pillar 04 · Lifecycle Scaling & Matrix Updates · Slide 05

## Lifecycle Overtraining Beats Training-Only Sizing; Matrix Updates Fix Ill-Conditioned Loss

**Why does training a smaller model far past 20:1 cut total cost, and why do repeated samples and scalar optimizers stall?**

### Exact Measurements (`sample_support`, `information`)
- **Lifecycle Optimum (Lab 04 & Lab 12):** Counting `20T` served words shifts optimum from `10.0B` (`69.9` words/wt) to `3.0B` (`1,560.2` words/wt) to lower combined training-plus-serving compute (`8` epochs on `1T` unique = `6.59` effective units).
- **Matrix Updates (Lab 04 & Lab 13):** Equalized matrix updates cut ill-conditioned loss from `0.1492` to `0.0083`; `MARS-M` beats noisy SGD (`0.5361` vs `0.5494`).

---

<!-- Slide 6 -->

Pillar 05 · Reasoning RL Rollouts · Slide 06

## Heavy-Tailed Rollouts Turn Reasoning RL Into an Inference Straggler Problem

**Why does reasoning reinforcement learning spend 99.2% of wall-clock time generating answers instead of updating weights?**

### Exact Measurements (`feedback_or_delay`)
- **Straggler Idle Time (Lab 05):** With `mean = 3,172.5` and `max = 16,000` words, synchronous batches spend **99.2%** of time on rollouts; a `4K` cap and decoupled workers remove lockstep straggler waits.
- **Zero-Advantage Waste:** At `p = 0.05` pass rate, **66.3%** of `G = 8` groups have zero reward variance vs `1.0%` at `p = 0.45`.

---

<!-- Slide 7 -->

Pillar 06 · Disaggregated Serving · Slide 07

## Separating Prompt Reading From Reply Writing Eliminates Tail Latency Spikes Over RDMA

**Why do prompt reading and reply writing clash on one chip, and when do slow networks or Python GIL routers break disaggregation?**

### Exact Measurements (`waiting_or_movement`)
- **Latency & Network Breakeven (Lab 06):** Disaggregation restores `p99` ITL from `338.0 ms` back to `18.0 ms`; `400G RDMA` moves a `4.03 GB` `16K` cache in `80.5 ms` (`< 320 ms` prefill), while `10G Ethernet` (`3,221.2 ms`) fails.
- **Host Control Plane:** A single-core Python GIL router starves downstream GPUs; multi-core Go dispatch removes single-core serialization stalls.

---

<!-- Slide 8 -->

Pillar 07 · Verified Harnesses & Guardrails · Slide 08

## Verified Harnesses and Layered Guardrails Close Exponential and Proxy Failure Modes

**Why do unverified 20-step agents fail 87.8% of the time, and why does base-model refusal collapse under adaptation?**

### Exact Measurements (`feedback_or_delay`, `incentive_or_proxy_gap`)
- **Agent Reliability (Lab 07):** Step verification + retries lift `20`-step success from **12.2%** to **88.0%**; compaction shrinks raw logs (`325K → 50K` words) to stop full-log retry loops.
- **Safety Boundaries (Lab 08):** Layered runtime guardrails drop synthetic bypass from `37.5%` to `1.8%`; `TAR` holds `64.1%` survival at `200` adaptation steps (`10.6%` retain tax) vs `3.6%` at `50` steps for standard refusal.

---

<!-- Slide 9 -->

Measured Experiment Results · Slide 09

## Deterministic Measurements Ground Every System Tradeoff

| Lab | Mechanism | Limit | Verified Result |
| --- | --- | --- | --- |
| 01 | Roofline & SRAM Tiling | `waiting_or_movement` | `295.2` ridge; `SRAM` skips `2.0 GiB` HBM table; `43.3%` pad waste |
| 02 | Latent KV & Sparse Routing | `boundary_constraint` | `128K` KV: `240 → 8.44` (`MLA`) → `3.05 GiB` (`Hybrid`) |
| 03 | 5-Axis Parallelism | `waiting_or_movement` | `70B` → `16.3 GiB` (`FSDP64`); `TP8` IB `18.79 ms` vs `7.17 ms` math |
| 04 | Lifecycle Scaling & Matrix Updates | `sample_support` | `3.0B` beats `10.0B` at `20T` served; `0.0083` vs `0.1492` loss |
| 05 | Reasoning RL Rollouts | `feedback_or_delay` | `99.2%` rollout time; `16K` straggler wait; `66.3%` zero-var (`p=0.05`) |
| 06 | Disaggregated Serving | `waiting_or_movement` | `p99` ITL `338 → 18 ms` on `400G RDMA`; GIL starves GPUs |
| 07 | Verified Harness & Compaction | `feedback_or_delay` | `12.2% → 88.0%` success; `325K → 50K` compacted context |
| 08 | Guardrails & Tamper Resistance | `incentive_or_proxy_gap` | `37.5% → 1.8%` bypass; `TAR` `64.1%` at `200` steps |
| 09 | W4A16 & Test-Time Co-Design | `waiting_or_movement` | `295.2 → 73.8` crit batch (`unverified` scenario) |
| 10 | SonicMoE Tile Rounding | `waiting_or_movement` | `0.9846` tile util; `45.0%` activation RAM cut |
| 11 | DeepSeek-V3 MLA & Aux-Free | `incentive_or_proxy_gap` | `2.145 GiB` latent KV at `32K`; aux-free err `3e-6` vs `0.16` |
| 12 | Beyond Chinchilla T2 Scaling | `boundary_constraint` | `8B@15T` beats `70B@20N` on full serving lifecycle |
| 13 | MARS-M Variance Reduction | `information` | `0.5361` vs `0.5494` final loss |
