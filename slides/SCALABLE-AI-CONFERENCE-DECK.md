# From Silicon Bottlenecks to Verified Agents: First-Principles Scalable AI

> **Conference Deck & Speaker Script** — Berkeley EE290 Scalable AI Research Atlas (`berkeley-ee290-scalable-ai-concepts-research`)
> **Interactive Deck:** [`slides/index.html`](./index.html) (16:9 widescreen, keyboard navigation, speaker notes drawer, overview grid, light/dark Signal-Desk theme, offline print-to-PDF)
> **Governance & Evidence Boundary:** Every metric in this deck is pinned to deterministic Zero-GPU calculations (`labs/lab01`–`lab13`) and local surveys (`research/SOTA-LANDSCAPE-AND-PROBLEM-SOLUTION-ATLAS.md`). All 12 MML packets remain `draft_awaiting_meaning_review` with `claims_allowed: false`. All external release gates—`data_rights_authorized`, `held_out_execution_authorized`, `external_durability_verified`, `anti_rollback_verified`, and `production_authorized`—remain strictly `false`.

---

## Slide 01 — Cover: From Silicon Bottlenecks to Verified Agents

![Five-Plane Scalable AI Flywheel](../research/assets/illustrations/hero_five_plane_flywheel_25d.jpg)

**Subtitle:** First-Principles Scalable AI — Why Chips Wait, Why Models Bloat, and How Verified Systems Close the Loop

- **Scope:** 5 Engineering Planes · 8 Illustrated Course Units · 12 Deep Surveys · 13 Deterministic Zero-GPU Labs
- **Core Thesis:** Scaling AI is rarely a raw math shortage. It is a chain of physical movement, memory, waiting, and verification limits.
- **Honest Provenance Badge:** `claims_allowed: false` · `production_authorized: false` · Synthetic Zero-GPU Lab Evidence Only

### Speaker Notes (Slide 01)
Welcome, everyone. Today we are walking end to end across the entire modern AI stack—from the bytes moving off a GPU chip all the way up to multi-step software agents and tamper-evident safety audits. Most talks treat hardware kernels, distributed training, reasoning RL, inference serving, and agent safety as five separate worlds. In practice, they are one tightly coupled machine. A decision you make about memory layout in Plane 1 directly decides whether your serving cluster stutters in Plane 4 and whether your agent harness can afford verification retries in Plane 5. Before we show a single number, let us set an honest boundary: every quantitative figure in this deck comes from deterministic, reproducible Zero-GPU calculations in `labs/lab01` through `lab13`, not unverified marketing claims or live production cluster benchmarks. Accordingly, all concept packets carry `claims_allowed: false` and all production gates carry `production_authorized: false`.

---

## Slide 02 — The Big Picture: Why AI Scaling Hits 6 Physical Walls

Every bottleneck across silicon, training, reasoning, serving, and agents bottoms out in **six fundamental limits**:

1. **Waiting or Movement (`waiting_or_movement`)** — Moving bytes from HBM, over network cables, or waiting on the slowest rollout trace costs far more time than doing math.
2. **Boundary Constraint (`boundary_constraint`)** — Fixed VRAM, finite context windows, and rigid hardware tile sizes force hard capacity cliffs.
3. **Feedback or Delay (`feedback_or_delay`)** — Open-loop agent steps compound errors (`0.9^20 = 12.2%`), and delayed RL updates turn policy weights stale.
4. **Sample Support (`sample_support`)** — Repeating the same training data loses value (`8 epochs → 6.59T` effective tokens), and extreme prompts yield zero RL learning signal.
5. **Information (`information`)** — Raw tool logs bury signal in noise (`325k` prompt tokens), and scalar optimizers ignore curvature geometry.
6. **Incentive or Proxy Gap (`incentive_or_proxy_gap`)** — Models game noisy verifiers, bypass single-layer refusals (`37.5%`), and local hashes never prove external audit custody.

### Speaker Notes (Slide 02)
When someone pitches a new AI trick and says it "works better" or "scales further," ask one simple question: *which physical wall did it move?* In our research atlas, every real engineering gain across the entire stack removes or tightens one of six plain limits. First, *waiting or movement*: your chip can multiply numbers faster than wires can feed it. Second, *boundary constraints*: memory fills up long before compute runs out. Third, *feedback or delay*: waiting too long to check work lets small mistakes snowball. Fourth, *sample support*: you cannot learn from data you repeat endlessly or tests everyone fails. Fifth, *information*: drowning a model in raw logs hides the clue it actually needs. Sixth, *incentive or proxy gap*: optimizing a cheap stand-in score—like refusal wording or local log hashes—fails under real pressure. Keep these six walls in mind; every slide that follows maps directly back to them.

---

## Slide 03 — The 5-Plane Scalable AI Flywheel

How the five engineering planes connect into one closed system:

- **Plane 1 — Silicon & Kernel Tiling:** Keep math units fed by minimizing HBM round-trips and rounding MoE tiles (`lab01`, `lab10`).
- **Plane 2 — Sparse Architecture, 5D Parallelism & Lifecycle Scaling:** Compress KV state (`MLA`), match parallelism to NVLink, and size models for serving lifetime (`lab02`, `lab03`, `lab04`, `lab09`, `lab11`, `lab12`, `lab13`).
- **Plane 3 — Asynchronous Reasoning RLVR:** Decouple long-tail rollouts from gradient steps and focus compute on mid-difficulty verifiable prompts (`lab05`).
- **Plane 4 — Disaggregated Serving & Non-GIL Routing:** Separate prompt-reading (prefill) from token-writing (decode) over 400G RDMA and lease idle GPUs back to Plane 3 (`lab06`, `services/router-go/`).
- **Plane 5 — Agent Harness, Guardrails & Audit Custody:** Compact context, verify steps with tests, stack runtime guardrails, and feed verified failures back into Plane 3 training (`lab07`, `lab08`, `services/guardrails/`, `services/audit_retention/`).

### Speaker Notes (Slide 03)
Here is the big-picture map of the entire talk. Read it clockwise as a flywheel, not a one-way waterfall. Plane 1 squeezes real work out of silicon by stopping memory traffic jams. Plane 2 uses that headroom to build sparse, compact-memory models trained with topology-aware parallelism and lifecycle-aware budgets. Plane 3 teaches those models to reason using verifiable rewards—like passing unit tests—without letting one slow trace freeze the whole cluster. Plane 4 serves users with low, steady token latency by splitting prompt reading from token writing, and when interactive traffic dips, its non-GIL Go router atomically leases spare GPUs back to Plane 3. Finally, Plane 5 wraps the model in an agent harness that compacts memory, checks work with real tests, enforces layered safety rails, and logs verified edge cases that improve the next cycle.

---

## Slide 04 — Plane 1: The Memory Wall & Roofline Reality

![Plane 1 Silicon Roofline and Kernel Tiling](../research/assets/illustrations/plane1_silicon_roofline_25d.jpg)

**Core Question:** *Why does a fast chip sit waiting?* (`waiting_or_movement`)

- **H100 Roofline Ridge (`lab01`):** `295.2 FLOP/byte`. At batch `M = 1`, GEMM utilization collapses to **0.3%**—the chip waits on HBM weights.
- **Naive 32k Attention (`lab01`):** Materializes a **2.0 GiB** score matrix in HBM; FlashAttention SRAM tiling cuts HBM traffic **28.6×**.
- **MoE Padding Waste (`lab01`, `lab10`):** Unaligned grouped GEMMs waste **43.3%** of tile compute (`lab01`) or **9.86%** padded tokens (`lab10`).
- **SonicMoE Tile Rounding & IO Overlap (`lab10`, `lab01`):**
  - Tile utilization: **90.14% → 98.46%**
  - Activation memory: **-45.0%**
  - Grouped-GEMM compute reduction: **1.77×**

### Speaker Notes (Slide 04)
Think of a modern GPU as a master chef who can chop 295 vegetables in the time it takes a runner to carry one basket from the walk-in freezer. On an H100, that balance point—the roofline ridge—is `295.2 FLOP/byte`. When you serve a single interactive request at batch size `M = 1`, you haul gigabytes of weights across slow HBM memory just to do a tiny amount of math, leaving `99.7%` of the chip's math units sitting idle at `0.3%` utilization. Standard attention makes this worse by writing a `2.0 GiB` score table out to HBM and reading it right back. FlashAttention solves this by keeping small blocks on fast on-chip SRAM, cutting HBM traffic `28.6×` without changing the math. For Mixture-of-Experts layers, SonicMoE applies the same physical thinking: round token counts to fit hardware tiles cleanly and overlap data movement with math, pushing tile utilization from `90.14%` to `98.46%`, dropping activation memory by `45.0%`, and cutting grouped-GEMM work `1.77×`.

---

## Slide 05 — Plane 1 Deep 5-Whys: When Fast FLOPs Sit Idle

1. **Why is interactive inference slow on a high-TFLOPS chip?** Because matrix math runs far faster than HBM can deliver weights (`0.3%` utilization at `M = 1`).
2. **Why does naive attention amplify the stall?** Because writing and re-reading an $N \times N$ score matrix (`2.0 GiB` at 32k tokens) multiplies slow HBM round-trips.
3. **Why do MoE experts still waste cycles after tiling?** Because jagged token routing leaves half-empty hardware tiles (`43.3%` padding waste in `lab01`; `9.86%` padded tokens in `lab10`).
4. **Why do fused SRAM tiling and SonicMoE token rounding fix it?** Because keeping intermediate blocks in on-chip SRAM (`28.6×` less HBM traffic) and aligning token buckets to tile edges (`90.14% → 98.46%`) eliminates idle waiting.
5. **Fundamental Limit & Disproof Test:** Bottoms out in `waiting_or_movement`. **Disproof condition (`lab01`):** Once batch size reaches **`M >= 1024`** (`100%` compute utilization) or sequences fit inside L2/SRAM, extra tiling complexity yields **zero** wall-clock gain.

### Speaker Notes (Slide 05)
Every time we study a technique in this atlas, we climb a five-rung Why-Ladder until we hit a physical limit—and then we name the exact test that disproves our own advice. Here is the disproof test for Plane 1: tiling and IO overlap only help when data movement is your bottleneck. In `lab01`, once batch size grows to `M >= 1024`, arithmetic intensity crosses the `295.2 FLOP/byte` ridge and the chip is already at `100%` compute utilization. At that point, or on very short sequences that already fit in on-chip cache, writing complex fused kernels buys you zero wall-clock speed. Always check which side of the roofline you are on before tuning kernels.

---

## Slide 06 — Plane 2A: The 240 GiB KV Wall & Sparse MoE

![Plane 2 Sparse Architecture and Parallelism](../research/assets/illustrations/plane2_sparse_parallelism_25d.jpg)

**Core Question:** *Why can a smaller model still fill the memory?* (`boundary_constraint`, `waiting_or_movement`)

- **128k-Context KV Cache Cliff (`lab02`):**
  - Standard MHA: **240.0 GiB** (`0` concurrent sessions in a 40 GiB KV budget)
  - Multi-Head Latent Attention (MLA): **8.44 GiB** (**28.4×** compression; **56.89×** / `2.145 GiB` at 32k in `lab11`)
  - Hybrid Sliding-Window / Linear Attention: **3.05 GiB** (**13** concurrent 128k sessions)
- **Sparse MoE Trade-off (`lab02`, `lab11`):**
  - Cuts active FLOPs **10.0×** (30B total / 3B active), yet all **55.9 GiB** of weights still sit in VRAM.
  - Imbalanced routing creates a **2.31×** straggler slowdown (`lab02`).
  - **Auxiliary-loss-free bias balancing (`lab11`):** Cuts residual language-modeling objective error from **`0.16` → `3e-6`**.

### Speaker Notes (Slide 06)
Even if you fix kernel movement, long-context memory hits a brick wall. At 128,000 tokens of context, a standard Multi-Head Attention KV cache eats `240.0 GiB` for a single conversation—so zero sessions fit inside a 40 GiB serving budget. Multi-Head Latent Attention compresses keys and values into a shared low-rank vector, shrinking that footprint `28.4×` down to `8.44 GiB` in `lab02`, and hybrid attention pushes it to `3.05 GiB`, fitting 13 concurrent long-context users. On the feed-forward side, Sparse Mixture-of-Experts cuts active math `10×`, but notice two traps: first, every expert's weights (`55.9 GiB`) still occupy VRAM; second, if too many tokens crowd one expert, that straggler slows the whole layer by `2.31×`. Traditional auxiliary load-balancing losses fight the main training goal (`0.16` error). DeepSeek-V3's auxiliary-loss-free bias updates balance experts dynamically while dropping that objective error to `3e-6`.

---

## Slide 07 — Plane 2B: 5D Parallelism & Interconnect Physics

**Core Question:** *Why can more machines make training slower?* (`waiting_or_movement`, `boundary_constraint`)

- **Static Training State Wall (`lab03`):** A 70B model requires **1,043.1 GiB** of weights, gradients, and optimizer state.
- **FSDP / ZeRO Sharding (`lab03`):** Sharding across 64 GPUs drops per-GPU static state from **1,043.1 GiB → 16.3 GiB/GPU** (fits comfortably in 80 GiB VRAM).
- **Tensor Parallelism (TP=8) Fabric Cliff (`lab03`):**
  - Layer compute time: **7.17 ms**
  - Over intra-node **NVLink**: **2.09 ms** comm (compute-bound, healthy)
  - Over inter-node **InfiniBand**: **18.79 ms** comm (**2.62×** communication stall!)
- **Pipeline Parallelism (PP=8) Bubbles (`lab03`):**
  - Small microbatches (`M = 8`): **46.7%** idle bubble waste
  - Scaled microbatches (`M = 64`): **9.9%** bubble waste

### Speaker Notes (Slide 07)
Adding more GPUs does not automatically make training faster—often it just adds more waiting. A 70-billion-parameter model carries `1,043.1 GiB` of static training state, so it cannot fit on one GPU. Sharding that state across 64 GPUs with FSDP brings it down to `16.3 GiB` per chip. The real danger is splitting a single matrix layer across slow wires with Tensor Parallelism. In `lab03`, one layer takes `7.17 ms` of math. Inside one server over NVLink, talking between 8 GPUs takes `2.09 ms`—fast enough to stay busy. Stretch that same 8-way Tensor Parallelism across nodes over InfiniBand and communication jumps to `18.79 ms`—a `2.62×` stall where GPUs spend most of their time waiting on the network. Meanwhile, Pipeline Parallelism needs enough microbatches in flight: scaling from `M = 8` to `M = 64` shrinks empty pipeline bubbles from `46.7%` down to `9.9%`. The rule is simple: match every parallelism dimension to the physics of its wire.

---

## Slide 08 — Plane 2C: Beyond Chinchilla — Lifecycle Scaling, T² & Matrix Optimizers

**Core Question:** *Why do teams train smaller models for longer?* (`sample_support`, `information`, `boundary_constraint`)

- **Inference-Aware Lifecycle Scaling (`lab04`, `lab12`):**
  - Training-only Chinchilla (`10B` at `D/N ≈ 69.9`) ignores 20T+ serving tokens.
  - Over-training a **`3B`** model (`D/N = 1560.2`) saves **2.16×** total lifecycle compute (`lab04`).
  - Over-training **`8B @ 15T`** beats **`70B @ 20N`** by **1.15×** total lifecycle compute (`lab12`).
  - *Disproof (`lab04`):* Advantage vanishes if lifetime serving demand is low (`<= 0.1T` tokens).
- **Data Repetition & Test-Time Co-Design (`lab04`, `lab09`):**
  - Repeating 1T unique tokens for 8 epochs yields only **6.59T** effective tokens (`0.82` efficiency).
  - **W4A16 quantization** raises interactive batch utilization **21.7% → 86.7%**, and compact **pass@k** verification cuts cost per verified solve **12.9×** (`lab09`, degrading to `60.3%` proxy pass rate if verifier noise rises).
- **Matrix-Preconditioned Optimizers (`lab04`, `lab13`):**
  - Equalizing curvature directions with **Muon / MARS-M** drops ill-conditioned loss from **`0.1492` → `0.0083`**.

### Speaker Notes (Slide 08)
Chinchilla scaling asked a narrow question: how do you reach the lowest loss for a fixed pre-training budget? But real teams do not throw a model away after training—they serve it for tens of trillions of tokens. When you count both training and serving compute together, `lab04` shows that over-training a `3B` model saves `2.16×` total lifecycle compute over a Chinchilla-sized `10B` model, and `lab12` shows `8B` trained on `15T` tokens beats a `70B` Chinchilla model by `1.15×`. Pair that smaller model with W4A16 weight quantization—which quadruples interactive batch utilization from `21.7%` to `86.7%`—and test-time pass@k verification, and `lab09` shows a `12.9×` lower cost per verified solve. Just watch two limits: repeating stale data decays (`8 epochs` gives only `6.59T` effective tokens), and standard scalar optimizers crawl across curved loss valleys where matrix optimizers like Muon and MARS-M drop loss from `0.1492` to `0.0083`.

---

## Slide 09 — Plane 3: The 80% Idle GPU Problem in Reasoning RL

![Plane 3 Asynchronous RLVR Reasoning](../research/assets/illustrations/plane3_async_rlvr_25d.jpg)

**Core Question:** *Why is teaching a model to reason mostly a waiting problem?* (`waiting_or_movement`, `feedback_or_delay`, `sample_support`)

- **Synchronous Rollout Straggler Wall (`lab05`):**
  - Mean reasoning trace: **3,172.5 tokens** · Longest straggler: **16,000 tokens**.
  - Waiting for the slowest trace leaves GPUs **80.2% idle**; rollouts consume **99.2%** of step time.
- **Length-Capped & Async Rollout Engines (`lab05`):**
  - Decoupling rollouts from weight updates lifts utilization to **55.3%** and delivers a **3.91×** step speedup.
- **GRPO Zero-Advantage Collapse (`lab05`):**
  - On very hard prompts (`p = 0.05`, `G = 8`), **66.3%** of groups fail completely—zero learning signal.
  - Routing compute to mid-difficulty prompts (`p ≈ 0.45`) cuts zero-advantage waste from **66.3% → 1.0%**.
- **Breakpoint:** Excessive policy staleness destabilizes async updates, and noisy verifiers invite reward hacking.

### Speaker Notes (Slide 09)
When we train reasoning models with verifiable rewards—like checking whether generated code passes unit tests—we hit a brutal waiting problem. In synchronous RL, every GPU finishes its batch and then sits frozen waiting for the single longest chain of thought. In `lab05`, when the average trace is `3,172.5` tokens but one straggler runs to `16,000` tokens, GPUs sit `80.2%` idle and rollouts eat `99.2%` of the clock. Switching to length-capped, asynchronous rollout workers raises utilization to `55.3%` and speeds up training `3.91×`. The second waste is invisible in GPU meters: in group-relative RL, if all 8 attempts on an impossible prompt fail (`p = 0.05`), the relative advantage is zero—`66.3%` of your compute teaches the model nothing. Focusing prompts near `p ≈ 0.45` drops wasted groups from `66.3%` down to `1.0%`.

---

## Slide 10 — Plane 4: Why Prefill and Decode Fight Each Other

![Plane 4 Disaggregated Serving](../research/assets/illustrations/plane4_disaggregated_serving_25d.jpg)

**Core Question:** *Why does one long prompt make everyone else's chat stutter?* (`waiting_or_movement`, `boundary_constraint`)

- **Colocated Head-of-Line Blocking (`lab06`):**
  - Prompt reading (**prefill**) is a compute burst (`320 ms`); token writing (**decode**) is memory-bound and latency-sensitive.
  - Sharing one GPU spikes active users' p99 inter-token latency (ITL) from **18.0 ms → 338.0 ms**.
- **Prefill-Decode Disaggregation & Fabric Boundary (`lab06`):**
  - Over **400G RDMA:** 16k-token KV transfer takes **80.5 ms** → cuts p99 ITL **18.8×** back to **18.0 ms**.
  - Over **10G Ethernet:** KV transfer takes **3,221.2 ms** → **auto-collapse** to colocated mode!
- **Non-GIL Go Control Plane (`lab06`, `services/router-go/`):**
  - Single-core Python GIL router starves downstream GPUs by **62.5%**.
  - Go radix prefix-cache router delivers **2.43×** throughput (`>97k–100k` local mock routes/sec in `go test -race`) with atomic RLVR preemption.

### Speaker Notes (Slide 10)
Why does a chat interface suddenly freeze mid-sentence? Because reading a long prompt—prefill—and writing one token at a time—decode—have opposite physics. Prefill monopolizes compute in a `320 ms` burst; when it lands on the same GPU as active readers, their p99 inter-token latency spikes from a smooth `18.0 ms` to a jarring `338.0 ms`. Separating prefill and decode onto dedicated pools over 400G RDMA moves a 16k-token KV cache in `80.5 ms`, cutting tail latency `18.8×` right back to `18.0 ms`. But notice the physical breakpoint: drop down to 10G Ethernet and transferring that same KV cache takes `3.22 seconds`—far slower than recomputing it—so our router automatically collapses back to colocated mode. Finally, never put a single-threaded Python GIL router in front of fast GPUs: `lab06` shows it starves them by `62.5%`, whereas our Go radix-cache router lifts throughput `2.43×` and atomically preempts background RLVR jobs whenever real users arrive.

---

## Slide 11 — Plane 5: Agent Context Rot & Defense-in-Depth Safety

![Plane 5 Agent Harness and Layered Safety](../research/assets/illustrations/plane5_harness_safety_25d.jpg)

**Core Question:** *Why do long agents fail and single refusals break?* (`feedback_or_delay`, `information`, `incentive_or_proxy_gap`)

- **Compounding Error & Context Compaction (`lab07`):**
  - Open-loop 20-step agent at 90% per-step reliability succeeds only **12.2%** (`0.9^20`) and burns **325,000** prompt tokens replaying raw logs.
  - Test-verified retry loops + structured compaction: **12.2% → 88.0%** success (**7.24×**), **325k → 50k** tokens (**6.5×**), **40.9×** lower cost per verified solve.
- **Layered Guardrails & Open-Weight Tamper Resistance (`lab08`):**
  - Base refusal alone suffers **37.5%** bypass across jailbreak, encoding, RAG injection, and tool probes.
  - 4-layer runtime rails (`services/guardrails/`): **37.5% → 1.8%** bypass (**20.6×** reduction).
  - Open-weight RLHF collapses to **3.6%** survival after 50 fine-tuning steps; **TAR** preserves **64.1%** at 200 steps (**10.6%** benign accuracy tax).
- **Tamper-Evident Audit Custody:** Retry-attributed cost + Wilson 95% CIs (`app/backend/shadow_evaluator.py`) + WORM Object-Lock & KMS envelopes (`services/audit_retention/custody_adapters.py`).

### Speaker Notes (Slide 11)
At the top of the stack, two quiet failure modes break production agents. First, compounding errors: even a 90%-accurate model succeeds only `12.2%` of the time across 20 unchecked steps, while stuffing raw tool logs into every turn burns `325,000` tokens. Pairing deterministic test verifiers with rolling state compaction lifts 20-step success `7.24×` to `88.0%`, shrinks prompt tokens `6.5×` to `50,000`, and cuts cost per verified solve `40.9×`. Second, safety is never a single refusal layer. In `lab08`, base refusal is bypassed `37.5%` of the time; stacking input checks, encoding decoders, indirect RAG quarantine, and tool allowlists cuts bypass `20.6×` to `1.8%`. For open-weight models, standard RLHF melts to `3.6%` survival after 50 fine-tuning steps, whereas Tamper-Attack Resistance holds `64.1%` at 200 steps for a `10.6%` benign tax. And we count every retry and blocked call in shadow evaluation rather than hiding failures.

---

## Slide 12 — Hype vs. Reality vs. Engineering Rule

| Common AI Marketing Claim | Measured First-Principles Reality | Engineering Rule to Ship By |
| :--- | :--- | :--- |
| **"More TFLOPS = faster chat"** | `0.3%` H100 utilization at `M = 1` (`295.2 FLOP/byte` ridge, `lab01`) | Optimize HBM bytes/token (tiling, W4A16, batching) before buying FLOPs. |
| **"MoE makes big models tiny in VRAM"** | Active FLOPs drop `10×`, but all `55.9 GiB` weights stay in VRAM; `2.31×` skew (`lab02`) | Budget VRAM for *total* weights and use aux-loss-free balancing (`lab11`). |
| **"Always train at Chinchilla 20N"** | `3B` over-trained saves `2.16×` lifecycle compute over 20T serving tokens (`lab04`) | Size models for *training + lifetime serving* compute, not training alone. |
| **"Disaggregate prefill & decode everywhere"** | Cuts p99 ITL `18.8×` on 400G RDMA (`80.5 ms`), fails on 10G (`3,221.2 ms`, `lab06`) | Disaggregate only when `kv_transfer_ms < prefill_ms`; auto-collapse otherwise. |
| **"Model refusal & local hashes = safe audit"** | Base refusal bypassed `37.5%` (`lab08`); local SQLite hashes cannot stop rollback | Stack 4-layer runtime rails, retry-attributed eval, and external WORM/KMS custody. |

### Speaker Notes (Slide 12)
If you remember only one slide when evaluating vendor pitches or internal design docs, make it this table. Every column pairs a common claim against the physical reality we measured in `labs/lab01` through `lab13`. Peak TFLOPS mean almost nothing when small-batch decoding sits at `0.3%` utilization. Sparse MoE saves compute, not total VRAM. Chinchilla ratios optimize the wrong objective once serving volume exceeds a few trillion tokens. Disaggregation is a huge win on 400G RDMA and a disaster on 10G Ethernet. And model-level refusal plus local log hashes do not constitute a safety or audit boundary. Every engineering rule on the right is testable before you spend a dollar on hardware.

---

## Slide 13 — The AetherStack Reference Platform

Real repository services mapping all five planes into an inspectable reference architecture:

- **Data-Plane Router (`services/router-go/`):** Non-GIL Go router with radix prefix-cache affinity, W3C `traceparent` tracing, real SSE TTFT/TPOT accounting, non-blocking shadow mirroring, and atomic preemption of background RLVR leases (`>97k–100k` local mock routes/sec).
- **Flywheel Orchestrator (`services/orchestrator/`):** Manages off-peak GPU leasing between Plane 4 serving and Plane 3 async RLVR (`flywheel_daemon.py`, `server.py`, vLLM/SGLang metrics adapters).
- **Layered Guardrails Sidecar (`services/guardrails/`):** 4-layer runtime checks (`nemo_rails.py`, `sidecar.py`, `garak_probes.py`) covering jailbreaks, encoding, indirect RAG quarantine, and tool allowlists.
- **Audit Retention & Custody (`services/audit_retention/`):** Monotonic create-only checkpoint publication and KMS-signed envelopes (`custody_adapters.py`, `external_sink.py`).
- **Control Plane & Workbench (`app/backend/` + PostgreSQL 16 RLS):** FastAPI control plane (`main.py`, `shadow_evaluator.py`, `production_gates.py`, `oidc_review_bindings.py`) with tenant-scoped Row-Level Security (RLS) and reversible circuit breakers.

### Speaker Notes (Slide 13)
This is not just theory on paper—every plane maps to real, tested code inside this repository. `services/router-go/` implements the non-GIL Go data plane with radix prefix-cache routing, W3C trace propagation, real streaming TTFT/TPOT accounting, and atomic preemption. `services/orchestrator/` coordinates off-peak GPU leasing so idle serving capacity feeds asynchronous RLVR jobs without hurting chat latency. `services/guardrails/` runs the four-layer runtime sidecar and probe suite. `services/audit_retention/` defines the WORM Object-Lock and KMS custody adapter contracts. And `app/backend/` ties everything together with PostgreSQL 16 Row-Level Security, tenant-scoped OIDC review bindings, and retry-attributed shadow evaluation with reversible circuit breakers.

---

## Slide 14 — Honest Trust Boundaries: What Synthetic Labs Never Authorize

A clean engineering system separates **local verification** from **production authorization**:

- **MML Meaning Review Gate:** All 12 concept packets remain `draft_awaiting_meaning_review` with **`claims_allowed: false`** until human meaning review completes.
- **Synthetic Lab Scope:** `labs/lab01`–`lab13` are deterministic Zero-GPU first-principles models—they verify equations and scaling trade-offs, **not** live multi-node cluster SLAs.
- **Five External Production Gates (All Strictly `false`):**
  1. `data_rights_authorized: false` — No external legal/data-rights sign-off implied by local tests.
  2. `held_out_execution_authorized: false` — Local probes never substitute for owner-run held-out trials.
  3. `external_durability_verified: false` — Local SQLite hashes do not prove independent WORM storage.
  4. `anti_rollback_verified: false` — Self-signed logs cannot prevent local operator rollback.
  5. `production_authorized: false` — Dashboards and passing unit tests never authorize live traffic.

### Speaker Notes (Slide 14)
Honest engineering means saying loudly what your evidence does *not* prove. Passing unit tests, green dashboards, and deterministic Zero-GPU labs are powerful for catching bad math early—but they never authorize production deployment, data rights, or external compliance. In our codebase, `app/backend/production_gates.py` explicitly holds all five external gates at `false` until real, independently administered external evidence exists: real enterprise OIDC identity, real owner-provisioned WORM Object-Lock and KMS custody, and real held-out trials. Treating `claims_allowed: false` and `production_authorized: false` as first-class invariants prevents demo theater from leaking into production risk.

---

## Slide 15 — The 5-Minute Operator Checklist

Five first-principles questions to ask before scaling any AI system:

1. **Roofline Check (Plane 1):** *Are we compute-bound or memory-bound at our actual serving batch size `M`, and do fused/quantized kernels cut HBM bytes?*
2. **Memory & Lifecycle Check (Plane 2):** *Does KV cache fit our concurrent long-context budget (`MLA`/hybrid), does TP stay inside NVLink, and is model size priced over lifetime serving tokens?*
3. **Waiting & Signal Check (Plane 3):** *What fraction of RLVR GPU-hours sit idle on straggler traces, and what fraction of groups collapse to zero advantage?*
4. **Fabric & Router Check (Plane 4):** *Is `kv_transfer_ms < prefill_ms` on our real network fabric, and is our control plane free of single-threaded GIL bottlenecks?*
5. **Verification & Custody Check (Plane 5):** *Are multi-step agents gated by deterministic verifiers with full retry-attributed cost, 4-layer guardrails, and honest `false` gates until external custody is verified?*

### Speaker Notes (Slide 15)
Before you approve a cluster order, a model architecture change, or an agent launch, run this five-minute checklist. One question per plane. First: check your roofline at real serving batch sizes, not peak datasheet FLOPs. Second: check KV memory at full context, keep Tensor Parallelism inside NVLink, and price compute over serving lifetime. Third: measure RL straggler idle time and zero-advantage waste. Fourth: verify that your network fabric actually beats prefill recomputation before disaggregating, and keep routing off the Python GIL. Fifth: verify agent steps with deterministic checks, count every retry dollar, stack four-layer guardrails, and refuse to flip production gates to true on synthetic evidence alone.

---

## Slide 16 — Takeaways, Open Frontier Problems & Pinned References

### Three Core Takeaways
1. **Six physical limits govern the whole stack**—every real speedup removes waiting, movement, memory cliffs, delayed feedback, weak sample support, or proxy gaps.
2. **Planes couple tightly**—W4A16 + MLA + 400G disaggregation + verified compaction compound across silicon, serving, and agents.
3. **Honest boundaries protect teams**—reproducible Zero-GPU math accelerates design, while explicit `false` gates block premature production claims.

### Open Frontier Problems
- **Async RLVR Staleness vs. Throughput:** Bounding off-policy drift without re-introducing synchronous straggler barriers.
- **Open-Weight Tamper Resistance:** Shrinking the `10.6%` benign accuracy tax while resisting stronger white-box fine-tuning attacks.
- **Automated Verifiers Beyond Code & Math:** Building low-noise verifiers for open-ended workflows so compact `pass@k` keeps its `12.9×` cost edge.

### Pinned Repository References
- **Master Atlas:** [`research/SOTA-LANDSCAPE-AND-PROBLEM-SOLUTION-ATLAS.md`](../research/SOTA-LANDSCAPE-AND-PROBLEM-SOLUTION-ATLAS.md)
- **Deep Surveys & Whitepaper:** `research/deep-surveys/` (12 SHA-256 pinned surveys) · `whitepaper/`
- **Deterministic Zero-GPU Labs:** `labs/lab01`–`lab13` (`python3 labs/run_all_labs.py`)
- **Illustrated Course Site & MML Briefs:** `site/unit-1.html`–`unit-8.html` · `mml/` (12 packets, `claims_allowed: false`)
- **Reference Platform:** `services/router-go/`, `services/orchestrator/`, `services/guardrails/`, `services/audit_retention/`, `app/backend/`

### Speaker Notes (Slide 16)
To wrap up: scaling AI from first principles is about respecting six physical walls and designing all five planes as one coherent flywheel. Every number you saw today is reproducible in seconds with zero GPUs by running `python3 labs/run_all_labs.py`, and every concept is explored in plain language across our eight illustrated course units in `site/` and twelve deep surveys in `research/deep-surveys/`. Open problems remain—especially bounding staleness in async RLVR, lowering the benign tax of open-weight tamper resistance, and extending low-noise verifiers beyond code and math. Thank you—and feel free to explore the interactive deck, labs, and reference services directly in the repository.
