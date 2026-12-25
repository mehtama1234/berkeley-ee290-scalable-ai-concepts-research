---

<!-- Slide 1 -->

Core Thesis · Slide 01

# Large-Scale AI Clusters Stall on Memory Movement, Stragglers, and Proxy Gaps—Not Raw Math

`review_status: draft_awaiting_meaning_review` · `claims_allowed: false` · `production_authorized: false`

First-principles study of UC Berkeley EE 290/194. It spans chip memory walls (`295.2` math-per-byte ridge), `28.4x–56.9x` smaller chat notes, and `40.9x` checked-agent savings.

### Why Fast Chips Sit Idle
- **Memory Wires:** Single-user `M=1` matrix multiply reaches `0.3%` of H100 peak math (`295.2` ridge point, Lab 01).
- **Cross-Box Cables:** Splitting one layer across `8` chips over cluster cables takes `18.79 ms` versus `7.17 ms` of layer math (Lab 03).
- **Slowest-Answer Wait:** Lockstep reasoning training spends `99.2%` of wall-clock time waiting on long answers instead of updating weights (Lab 05).
- **Open-Loop Collapse:** Unchecked `20`-step agents fail `87.8%` of the time (`12.2%` success) at `90%` per-step accuracy (Lab 07).

---

<!-- Slide 2 -->

Pillar 01 · Chip Memory Wall & Block Rounding · Slide 02

## On-Chip Blocks and Block-Aligned Rounding Break the Memory-Movement Wall

**Why do matrix-multiply units sit idle during standard attention and sparse specialist routing?**

### Exact Measurements (`waiting_or_movement`)
- **Attention Memory Cut (Lab 01):** At `32,768` words, standard attention writes `2.0 GiB` per head to main memory. On-chip fast blocks skip those off-chip writes.
- **Block-Aligned Rounding (Lab 10):** Rounding `16,384` routed words to `16,640` block-aligned slots lifts block fill from `0.9014` to `0.9846`. It also cuts working RAM **45.0%**.

---

<!-- Slide 3 -->

Pillar 02 · Compressed Notes & Sparse Specialists · Slide 03

## Compressed Notes Shrink 128K Memory While Sparse Specialists Still Need Full RAM

**Why does past-word memory cap concurrent users, and why do 3B-active sparse models still need 55.9 GiB?**

### Exact Measurements (`boundary_constraint`)
- **128K Chat Memory (Lab 02):** Standard notes need `240.0 GiB` (`0` fit in `40 GiB`). Grouped notes need `30.0 GiB`, compressed notes `8.44 GiB` (`4` fit), and Hybrid `3.05 GiB` (`13` fit).
- **30B-A3B Tradeoff (Lab 02 & Lab 11):** Active math drops **10.0x**, yet `55.9 GiB` of weights stay in RAM with `2.31x` skew slowdown. Bias-only balancing cuts error from `0.16` to `3e-6` (`2.145 GiB` notes at `32K`).

---

<!-- Slide 4 -->

Pillar 03 · Five-Axis Cluster Splitting · Slide 04

## Five-Axis Cluster Splitting Keeps Layer-Width Syncs Inside Fast Box Wires

**Why does a 70B model overflow 80 GB chips by 13x, and why does crossing inter-box cables stall training?**

### Exact Measurements (`waiting_or_movement`)
- **Memory State Split (Lab 03):** Full `70B` training state needs `1,043.1 GiB`, which cannot fit on one chip. Splitting state across `64` chips shrinks it to `16.3 GiB/chip`.
- **Cable Cliff & Idle Wait:** Splitting one layer across `8` chips takes `2.09 ms` inside one server versus `18.79 ms` across servers. Raising `8`-stage microbatches `8 → 64` cuts idle wait `46.7% → 9.9%`.

---

<!-- Slide 5 -->

Pillar 04 · Full-Life Sizing & Matrix Updates · Slide 05

## Full-Life Overtraining Beats Training-Only Sizing; Matrix Updates Fix Steep Loss Slopes

**Why does training a smaller model far past 20:1 cut total cost, and why do repeated samples and flat steps stall?**

### Exact Measurements (`sample_support`, `information`)
- **Full-Life Sizing (Lab 04 & Lab 12):** Counting `20T` served words shifts optimal size from `10.0B` to `3.0B` (`1,560.2` words/weight). Repeating `1T` unique words `8` times yields `6.59T` effective units.
- **Matrix Updates (Lab 04 & Lab 13):** Slope-balanced matrix updates cut steep-valley error from `0.1492` to `0.0083`. Variance-reduced matrix steps beat noisy updates (`0.5361` versus `0.5494`).

---

<!-- Slide 6 -->

Pillar 05 · Checked Reasoning Training · Slide 06

## Heavy-Tailed Answers Turn Reasoning Training Into a Straggler-Wait Problem

**Why does reasoning training spend 99.2% of wall-clock time writing answers instead of updating weights?**

### Exact Measurements (`feedback_or_delay`)
- **Straggler Idle Time (Lab 05):** With a `3,172.5`-word average and `16,000`-word max, lockstep batches spend **99.2%** of time writing answers. A `4K` cap and decoupled workers remove lockstep waits.
- **Zero-Signal Waste:** At a `5%` pass rate, **66.3%** of `8`-try groups have no reward spread. At a `45%` pass rate, wasted groups drop to `1.0%`.

---

<!-- Slide 7 -->

Pillar 06 · Split Read and Write Pools · Slide 07

## Separating Prompt Reading From Reply Writing Removes Tail Latency Spikes

**Why do prompt reading and reply writing clash on one chip, and when do slow links or single-thread routers break the split?**

### Exact Measurements (`waiting_or_movement`)
- **Latency & Cable Breakeven (Lab 06):** Split pools restore slowest-1% word delay from `338.0 ms` back to `18.0 ms`. Fast `400G` direct-memory links send a `4.03 GB` `16K` note in `80.5 ms` (`< 320 ms` read), while `10G` (`3,221.2 ms`) fails.
- **Host Control Plane:** A single-core Python thread-locked router starves downstream chips. Multi-core Go dispatch removes single-core queueing stalls.

---

<!-- Slide 8 -->

Pillar 07 · Checked Harnesses & Runtime Guardrails · Slide 08

## Checked Harnesses and Layered Guardrails Close Exponential and Proxy Failure Modes

**Why do unchecked 20-step agents fail 87.8% of the time, and why does base-model refusal collapse under adaptation?**

### Exact Measurements (`feedback_or_delay`, `incentive_or_proxy_gap`)
- **Agent Reliability (Lab 07):** Step checks and bounded retries lift `20`-step success from **12.2%** to **88.0%**. Log summaries shrink raw output (`325K → 50K` words) and stop full-log restarts.
- **Safety Boundaries (Lab 08):** Four runtime checks drop synthetic bypass from `37.5%` to `1.8%`. Hardened weights hold `64.1%` survival at `200` steps (`10.6%` retain cost) versus `3.6%` at `50` steps for standard refusal.

---

<!-- Slide 9 -->

Measured Experiment Results · Slide 09

## Deterministic Measurements Ground Every System Tradeoff

| Lab | Mechanism | Limit | Verified Result |
| --- | --- | --- | --- |
| 01 | Chip Memory Wall & On-Chip Blocks | `waiting_or_movement` | `295.2` ridge; on-chip blocks skip `2.0 GiB` table; `43.3%` pad waste |
| 02 | Compressed Notes & Sparse Routing | `boundary_constraint` | `128K` notes: `240 → 8.44` (compressed) `→ 3.05 GiB` (Hybrid) |
| 03 | 5-Axis Cluster Splitting | `waiting_or_movement` | `70B → 16.3 GiB` (64-chip split); cross-box `18.79 ms` vs `7.17 ms` math |
| 04 | Full-Life Sizing & Matrix Updates | `sample_support` | `3.0B` beats `10.0B` at `20T` served; `0.0083` vs `0.1492` error |
| 05 | Checked Reasoning Training | `feedback_or_delay` | `99.2%` writing time; `16K` straggler wait; `66.3%` empty groups (`5%` pass) |
| 06 | Split Read & Write Pools | `waiting_or_movement` | Slowest-1% gap `338 → 18 ms` on `400G` links; single-thread Python stalls |
| 07 | Checked Harness & Summaries | `feedback_or_delay` | `12.2% → 88.0%` success; `325K → 50K` trimmed context |
| 08 | Guardrails & Tamper Resistance | `incentive_or_proxy_gap` | `37.5% → 1.8%` bypass; hardened `64.1%` survival at `200` steps |
| 09 | 4-Bit Weights & Checked Tries | `waiting_or_movement` | `295.2 → 73.8` critical batch (`unverified` scenario) |
| 10 | Block-Aligned Specialist Rounding | `waiting_or_movement` | `0.9846` block fill; `45.0%` working RAM cut |
| 11 | Compressed Notes & Bias Balancing | `incentive_or_proxy_gap` | `2.145 GiB` notes at `32K`; bias-only error `3e-6` vs `0.16` |
| 12 | Full-Life Overtraining Sizing | `boundary_constraint` | `8B@15T` beats `70B@20N` on full serving lifecycle |
| 13 | Variance-Reduced Matrix Updates | `information` | `0.5361` vs `0.5494` final error |
