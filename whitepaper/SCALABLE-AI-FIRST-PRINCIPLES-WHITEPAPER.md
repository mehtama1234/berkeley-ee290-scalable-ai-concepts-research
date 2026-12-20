# Scalable AI From First Principles: A 5-Whys Engineering Whitepaper

> **Document Scope & Trust Boundary:** Every quantitative figure in this whitepaper is pinned to verified local files in `berkeley-ee290-scalable-ai-concepts-research` (`research/SOTA-LANDSCAPE-AND-PROBLEM-SOLUTION-ATLAS.md`, `data/exports/lab-verification-results.json`, `labs/lab01`–`lab13`, `research/deep-surveys/`, and `mml/`). All 12 MML concept packets remain `draft_awaiting_meaning_review` (`claims_allowed: false`). All lab metrics are deterministic Zero-GPU model calculations rather than live multi-node cluster benchmarks. All external governance gates (`data_rights_authorized`, `held_out_execution_authorized`, `external_durability_verified`, `anti_rollback_verified`, and `production_authorized`) remain strictly `false`.

---

## Executive Big-Picture Synthesis: What Is Actually Going On in Scalable AI

Modern AI engineering often looks like a chaotic pile of acronyms—kernels, latent caches, five-dimensional parallelism, asynchronous reinforcement learning, disaggregated serving, context compaction, and runtime guardrails. Strip away the branding, and a single physical story connects all five planes of the stack:

**Fast arithmetic outran memory bandwidth, network links, human feedback loops, and single-layer trust boundaries.**

A modern accelerator can multiply numbers hundreds of times faster than it can fetch those numbers from its own memory. A model that fits on a training cluster still overflows serving memory when thousands of users hold long conversations. A reasoning model that thinks before answering spends almost all of its training wall-clock time waiting for one slow trace to finish. A serving cluster that mixes prompt reading with reply writing makes every active reader stutter. And an autonomous agent that is 90% reliable per step still fails almost nine times out of ten across a twenty-step job unless a verifier checks every step and trims stale logs.

Every frontier technique across these five planes exists to relieve one of **six fundamental limits**:

1. **`waiting_or_movement`** — Time lost moving bytes across chip memory, cables, or waiting at synchronization barriers while compute units sit idle.
2. **`boundary_constraint`** — Hard physical ceilings such as GPU memory capacity (VRAM), network fabric speed, or fixed hardware tile sizes.
3. **`sample_support`** — Finite unique training examples, diminishing returns from repeating data, or groups of attempts that carry zero contrast.
4. **`information`** — Signal lost in noisy logs, flat loss directions, or oversized raw histories that drown out the few facts needed for the next decision.
5. **`feedback_or_delay`** — Errors that compound across unchecked steps, or learning loops stalled by late, sparse, or heavy-tailed rewards.
6. **`incentive_or_proxy_gap`** — Divergence between a cheap surface metric (a refusal tone, a noisy verifier, or a local log hash) and true safety or external custody.

### Master Map: 5 Planes, 12 Topics, 13 Verified Labs

| Plane | Core Everyday Question | Topics Covered | Fundamental Limits | Pinned Labs |
| :--- | :--- | :--- | :--- | :--- |
| **Plane 1: Silicon-Aware Runtime & Kernel Tiling** | Why does a fast chip sit waiting? | Roofline ceilings, HBM vs. SRAM traffic, tiled attention, MoE tile-aware rounding | `waiting_or_movement` | `lab01`, `lab10` |
| **Plane 2A: Memory-Bounded Sparse Architecture** | Why can a smaller model still fill memory? | MHA vs. GQA vs. MLA latent KV, hybrid attention, sparse MoE routing, aux-loss-free balancing | `boundary_constraint`, `waiting_or_movement` | `lab02`, `lab11` |
| **Plane 2B: 5D Parallelism & Interconnect Economics** | Why can more machines make training slower? | Static state sharding (DP vs. FSDP), Tensor Parallelism over NVLink vs. IB, Pipeline bubbles | `waiting_or_movement`, `boundary_constraint` | `lab03` |
| **Plane 2C: Lifecycle Scaling, Data & Matrix Optimizers** | Why do teams train smaller models for longer? | Chinchilla vs. inference-aware scaling, T² test-time scaling, epoch decay, W4A16, Muon & MARS-M | `sample_support`, `information`, `boundary_constraint` | `lab04`, `lab09`, `lab12`, `lab13` |
| **Plane 3: Asynchronous Reasoning Post-Training (RLVR)** | Why is teaching a model to reason mostly a waiting problem? | Heavy-tailed rollout stragglers, async/capped RLVR, GRPO zero-advantage collapse, curriculum | `waiting_or_movement`, `feedback_or_delay`, `sample_support` | `lab05` |
| **Plane 4: Disaggregated Serving & Non-GIL Control** | Why does one long prompt make everyone else's chat stutter? | Prefill vs. decode interference, 400G RDMA vs. 10G Ethernet KV handoff, non-GIL Go routing | `waiting_or_movement`, `boundary_constraint` | `lab06` |
| **Plane 5A: Agent Harness Compaction & Verification** | Why does a long agent job fail when each step is usually right? | Compounding error math ($p^T$), test-verified retries, structured compaction, retry-attributed cost | `feedback_or_delay`, `information` | `lab07` |
| **Plane 5B: Layered Safety, Tamper Resistance & Custody** | Why is a model's refusal not enough to keep it safe? | 4-layer runtime guardrails, open-weight Tamper-Attack Resistance (TAR), WORM & KMS custody | `incentive_or_proxy_gap`, `boundary_constraint` | `lab08` |

---

## Plane 1: Silicon-Aware Runtime & Kernel Tiling

*Covers: Roofline arithmetic intensity, HBM-to-SRAM data movement, FlashAttention online-softmax tiling (`lab01`), and SonicMoE tile-aware token rounding & IO overlap (`lab10`).*

### The Big Picture & Everyday Picture

Imagine a commercial kitchen with twenty high-heat burners, a tiny chopping board right next to the stove, and a pantry down a narrow hallway. If a cook walks down the hallway to fetch one carrot, chops it, walks back to put it in the pantry, and repeats that trip for every slice, the burners sit cold almost the entire shift. On a GPU, the burners are the math units, the tiny chopping board is fast on-chip memory (**SRAM**), and the hallway to the pantry is main GPU memory (**HBM**).

When an AI model processes a single user's next word, or when it saves a giant table of word-to-word comparison scores back to main memory, the chip spends almost all its time walking down the hallway. Hardware-aware runtimes keep small working chunks right on the chopping board and pack irregular piles of work so the stove never cooks empty air.

### Why Is This a Problem?

Peak chip specs advertise raw math speed, yet real workloads frequently run at a tiny fraction of that ceiling. In `lab01`, an H100 SXM chip has a balance point—formalized as the **roofline ridge point**—of **295.2 FLOP/byte** (derived from 989 TFLOP/s dense BF16 math and 3.35 TB/s HBM bandwidth). Any operation that does fewer than 295.2 math steps per byte fetched from HBM stalls on memory bandwidth.

At batch size `M = 1` (serving one token through a `4096 × 4096` weight matrix), utilization collapses to **0.3%** of peak math speed. In long-context attention at 32,768 tokens, writing out the full token-by-token score matrix for just one attention head takes **2.0 GiB** of HBM traffic. Meanwhile, in sparse Mixture-of-Experts (**MoE**) layers, routing sends uneven counts of tokens to different experts; padding each expert's batch up to fixed hardware block sizes wastes **43.3%** of grouped matrix-multiply compute in `lab01` (and **9.86%** padded tokens in `lab10`).

### Why Is It Hard? (Why Naive Fixes Fail)

- **Buying a faster math unit does not fix hallway congestion.** Doubling arithmetic throughput without widening HBM bandwidth simply raises the ridge point and leaves small-batch jobs waiting at an even lower percentage of peak.
- **Standard attention needs a whole-row total before dividing.** Computing attention weights normally requires scanning an entire row of scores to find the maximum and sum before normalizing, which tempts naive code to write the full $N \times N$ score table to HBM first.
- **Sparse experts break rectangular hardware tiles.** GPU matrix units execute fixed-size tiles. When 128 experts each receive unpredictable token counts, naive grouping either launches tiny underfilled tiles or pads every expert with zeros.

### Deep 5-Whys Chain

1. **Why 1:** Why does a 989 TFLOP/s GPU run at **0.3%** utilization on `M = 1` decoding and stall on 32k attention?
   *Because the math units finish multiplying each loaded weight block far faster than the memory bus can deliver the next block.*
2. **Why 2:** Why is so much data moving back and forth to HBM?
   *Because single-token decoding reuses each weight matrix only once per fetch, naive attention writes and re-reads the giant intermediate score matrix (`2.0 GiB` per head at 32k), and naive MoE grouping reads/computes padded zero rows.*
3. **Why 3:** Why can't the chip hold the whole model and score matrix on-chip?
   *Because fast on-chip SRAM is physically tiny (tens of megabytes) compared to tens of gigabytes of off-chip HBM.*
4. **Why 4:** Why does off-chip HBM remain orders of magnitude slower than on-chip arithmetic?
   *Because moving electrons across package wires and DRAM banks takes far more time and energy per bit than switching transistors inside a local compute tile.*
5. **Why 5 (Fundamental Limit):** **`waiting_or_movement`** — Physical byte-transport latency and bandwidth ceilings bound throughput whenever arithmetic intensity falls below the hardware ridge point (`295.2 FLOP/byte`).

### Why the Winning Approach Works (Causal Mechanism)

1. **Online-softmax tiled attention (`FlashAttention`):** Instead of materializing the full $N \times N$ score matrix in HBM, the kernel loads small tiles of queries, keys, and values into SRAM, updates a running maximum and running normalization sum block by block, and writes only the final output back to HBM. Because intermediate scores never cross the HBM bus, HBM traffic drops **28.6×** (`lab01`) without changing the mathematical result.
2. **Tile-aware token rounding and IO overlap (`SonicMoE`):** Instead of padding every expert's ragged token count with dead zeros, the dispatcher rounds routed token allocations to align cleanly with hardware tile boundaries and overlaps memory fetches with tile math. This lifts tile utilization from **90.14% to 98.46%**, cuts activation memory by **45.0%** (`550.0 MB` per 1,000 tokens in `lab10`), and reduces grouped-GEMM compute by **1.77×** (`lab01`).

### Where It Breaks (Disproof Condition)

- **Large-batch compute-bound regime:** At batch size `M >= 1024`, a `4096 × 4096` BF16 matrix multiply already reaches **100.0%** utilization (`lab01`). Adding extra kernel tiling complexity cannot speed up work that is already saturating the math units.
- **Short sequences:** When sequence length is small enough that score matrices fit inside on-chip L2/SRAM caches, fused online-softmax tiling adds control overhead without reducing off-chip trips.

### Pinned Lab Evidence (`lab01`, `lab10`)

- `lab01`: H100 SXM ridge point = **295.2 FLOP/byte**; `M = 1` utilization = **0.3%** vs. `M = 1024` = **100.0%**; 32k single-head naive score matrix = **2.0 GiB**; FlashAttention HBM reduction = **28.6×**; MoE grouped-GEMM padding waste = **43.3%**; tile-aware rounding compute reduction = **1.77×**.
- `lab10`: Useful routed tokens = **16,384**; naive padded tokens = **18,176** (**9.86%** waste) vs. tile-rounded = **16,640**; tile utilization improves **90.14% → 98.46%** (`1.092×` compute ratio); activation memory reduced by **45.0%** (`550.0 MB` per 1,000 tokens).

---

## Plane 2: Memory-Bounded Sparse Architecture, 5D Parallelism & Training Scaling

Plane 2 governs how models store knowledge, how they split work across hundreds or thousands of chips, and how teams allocate compute across pre-training, post-training, and serving lifetimes. It spans three interlocking domains: **2A (Sparse Architecture & Latent KV)**, **2B (5D Parallelism & Interconnects)**, and **2C (Lifecycle Scaling, Data & Matrix Optimizers)**.

---

### Plane 2A: Memory-Bounded Sparse Architecture & Latent KV

*Covers: Multi-Head Attention (MHA) vs. Grouped-Query Attention (GQA) vs. Multi-Head Latent Attention (MLA), hybrid attention, fine-grained MoE capacity vs. VRAM, routing skew, and auxiliary-loss-free load balancing (`lab02`, `lab11`).*

#### The Big Picture & Everyday Picture

Imagine reading a 300-page book and writing a separate, verbatim copy of every paragraph into ten different notebooks so you can answer questions later. Soon your desk collapses under notebooks, leaving no room for a second reader. In a language model, those notebooks are the saved conversation notes—the **KV cache**—stored in GPU memory so the model does not re-read the entire prompt for every new word.

At the same time, imagine a hospital with 128 specialists where every patient only needs to see two doctors. Total staff hours per patient stay small, yet the building still needs offices for all 128 doctors—and if half the patients crowd into one specialist's waiting room, everyone else sits idle waiting for that one line to clear.

#### Why Is This a Problem?

1. **Long-context KV cache exhausts VRAM faster than weights.** At 128k context, standard Multi-Head Attention (**MHA**) requires **240.0 GiB** of KV cache for a single user request (`lab02`). Inside a 40 GiB KV memory budget, **0** concurrent 128k sessions fit. Even at 32k context in `lab11`, MHA consumes **122.0 GiB** (`3,904.0 KB/token`).
2. **Sparse MoE saves math, not static weight memory, and suffers routing skew.** A 30B-total / 3B-active MoE model cuts active FLOPs by **10.0×**, yet all **55.9 GiB** of expert weights must remain resident in VRAM (`lab02`). Worse, if token routing clusters unevenly onto hot experts, the overloaded expert creates a **2.31×** straggler slowdown (`lab02`).
3. **Naive load-balancing penalties hurt language quality.** Adding an auxiliary penalty term to force equal expert counts directly pulls gradients away from next-token prediction, leaving a **0.16** residual objective error in `lab11`.

#### Why Is It Hard? (Why Naive Fixes Fail)

- **Shrinking attention heads blindly loses representation capacity.** Dropping key/value heads aggressively (such as coarse GQA) cuts memory (`30.0 GiB` for GQA-8 at 128k in `lab02`), yet still leaves only one 128k session in a 40 GiB budget and constrains head diversity.
- **Evicting old tokens permanently breaks exact retrieval.** Dropping early context windows saves memory only if the user never asks about details buried at the start of the document.
- **Penalty-based MoE balancing trades accuracy for balance.** Strong auxiliary loss weights flatten routing counts by corrupting token-to-expert specialization.

#### Deep 5-Whys Chain

1. **Why 1:** Why can a serving GPU with 40 GiB of KV headroom serve **0** concurrent 128k MHA requests?
   *Because a single 128k MHA request consumes **240.0 GiB** of KV state, six times the available budget.*
2. **Why 2:** Why is the KV state so large per token?
   *Because MHA stores full, unshared key and value vectors for every attention head at every layer (`3,904.0 KB/token` in `lab11`), scaling linearly with sequence length.*
3. **Why 3:** Why can't we simply shrink the model or switch to MoE to eliminate VRAM pressure?
   *Because MoE only skips computing inactive experts; all inactive expert weights (`55.9 GiB` for 30B-A3B) must still occupy VRAM so any token can route to them on demand.*
4. **Why 4:** Why does imbalanced routing slow down the entire MoE layer even when average load is low?
   *Because parallel experts synchronize after each token-dispatch round, so the hottest expert dictates wall-clock step time (`2.31×` slowdown).*
5. **Why 5 (Fundamental Limit):** **`boundary_constraint`** (hard VRAM capacity) paired with **`waiting_or_movement`** (synchronization behind hot experts and reading massive KV tensors from HBM on every decode step).

#### Why the Winning Approach Works (Causal Mechanism)

1. **Compressed latent notes (`Multi-Head Latent Attention`, MLA) and hybrid windows:** Instead of caching separate full key and value vectors for every head, MLA projects each token into a single compact shared latent vector and reconstructs per-head keys and values on the fly via absorbed matrix multiplications. In `lab02`, MLA compresses 128k KV cache **28.4×** (`240.0 GiB → 8.44 GiB`, fitting **4** concurrent sessions in 40 GiB); in `lab11` (32k config), it achieves **56.89×** compression (`122.0 GiB → 2.145 GiB`, `68.62 KB/token`). Combining latent/sliding-window layers in **Hybrid Attention** lowers 128k KV cache further to **3.05 GiB**, supporting **13** concurrent sessions in 40 GiB (`lab02`).
2. **Auxiliary-loss-free expert bias updates:** Rather than adding a competing gradient penalty to the training loss, the router adjusts a small per-expert bias term dynamically based on recent load counts. Because the bias update does not distort the language-modeling gradient, residual objective error drops from **0.16** down to **3e-6** (`lab11`) while keeping expert loads balanced.

#### Where It Breaks (Disproof Condition)

- **Short-context or weight-bound regimes:** If conversations are tiny (a few hundred tokens), KV cache is negligible relative to static weights, so MLA projection overhead yields little net VRAM relief.
- **Severe domain shift under sparse routing:** If a live traffic spike sends 90% of tokens from one narrow domain (e.g., all code or one language), dynamic bias updates lag behind instantaneous bursts unless capacity factors or token-dropping safeguards bound peak expert load.

#### Pinned Lab Evidence (`lab02`, `lab11`)

- `lab02`: 128k KV cache: MHA = **240.0 GiB**, GQA-8 = **30.0 GiB**, MLA = **8.44 GiB** (**28.4×** compression), Hybrid = **3.05 GiB**; 128k concurrency in 40 GiB KV budget = **0 vs. 4 vs. 13** (MHA vs. MLA vs. Hybrid); 30B-A3B MoE active FLOP reduction = **10.0×**, weight VRAM = **55.9 GiB**, routing skew slowdown = **2.31×**.
- `lab11`: 32k KV cache: MHA = **122.0 GiB** (`3,904.0 KB/token`) vs. MLA = **2.145 GiB** (`68.62 KB/token`, **56.89×** compression); auxiliary penalty residual error = **0.16** vs. aux-loss-free = **3e-6**.

---

### Plane 2B: 5D Parallelism & Interconnect Economics

*Covers: Static training state memory, Data Parallelism (DP) vs. FSDP/ZeRO sharding, Tensor Parallelism (TP) over NVLink vs. InfiniBand, Pipeline Parallelism (PP) bubbles, and Expert Parallelism (EP) (`lab03`).*

#### The Big Picture & Everyday Picture

Imagine eight chefs trying to chop the exact same onion at the same time. If they share one cutting board (fast intra-node **NVLink**), passing slices takes a split second. If four chefs stand in a different building across town and mail each slice by courier (slower inter-node **InfiniBand**), everyone spends most of the day waiting by the mailbox.

Training a large model requires storing not just its weights, but also its gradients and optimizer momentum tables—more than a terabyte of state for a 70B model. Splitting that work across machines requires matching the type of split to the speed of the wire connecting them.

#### Why Is This a Problem?

In `lab03`, a 70B model requires **1,043.1 GiB** of static training state (weights, gradients, and optimizer states). Under pure Data Parallelism (**DP**), every GPU holds a full copy (**1,043.1 GiB/GPU**), which is physically impossible on an 80 GiB GPU.

When teams split individual layers across 8 GPUs using Tensor Parallelism (**TP = 8**), every layer requires synchronized all-reduce communication. Over fast intra-node NVLink, that communication takes **2.09 ms** against **7.17 ms** of layer compute. Cross the node boundary onto InfiniBand, and the exact same TP = 8 communication balloons to **18.79 ms**—a **2.62×** stall ratio where GPUs wait more than twice as long as they compute (`lab03`). Meanwhile, splitting layers sequentially across stages with Pipeline Parallelism (**PP = 8**) creates startup and drain gaps ("pipeline bubbles"): with only `M = 8` microbatches, **46.7%** of total GPU time is wasted in idle bubbles (`lab03`).

#### Why Is It Hard? (Why Naive Fixes Fail)

- **Replicating state fails memory ceilings; over-splitting layers fails wire speed.** You cannot fit 1,043.1 GiB on one 80 GiB GPU, yet slicing layers across inter-node cables turns compute clusters into waiting rooms.
- **Pipelining with small global batches starves stages.** If you slice a model into 8 stages without feeding enough microbatches to keep all 8 stages full, half the cluster sits empty during warmup and cooldown.

#### Deep 5-Whys Chain

1. **Why 1:** Why does adding more GPUs across nodes make Tensor-Parallel training slower instead of faster?
   *Because inter-node TP = 8 communication takes **18.79 ms** per layer while layer math takes only **7.17 ms** (`2.62×` stall ratio).*
2. **Why 2:** Why does TP need to talk on every single layer?
   *Because each split matrix multiply produces partial sums that must be combined across all participating GPUs before the next nonlinearity or layer can run.*
3. **Why 3:** Why can't we avoid TP by just running pure Data Parallelism?
   *Because a 70B model's static training state is **1,043.1 GiB**, exceeding an 80 GiB GPU by more than 13×.*
4. **Why 4:** Why don't inter-node networks match intra-node speeds?
   *Because optical/electrical links across server racks have far fewer parallel lanes and higher serialization/switch latency than short copper traces inside a single NVLink domain.*
5. **Why 5 (Fundamental Limit):** **`waiting_or_movement`** (inter-node bandwidth/latency cliffs and pipeline fill/drain stalls) coupled with **`boundary_constraint`** (80 GiB per-GPU VRAM ceiling).

#### Why the Winning Approach Works (Causal Mechanism)

**Topology-matched 5D parallelism** maps each split axis to the wire that can sustain it:
1. **Shard static state across nodes (`FSDP` / `ZeRO`):** Splitting the 1,043.1 GiB static state across 64 GPUs drops per-GPU static memory to **16.3 GiB/GPU** (`lab03`), fitting comfortably inside 80 GiB with room for activations, while overlapping weight all-gathers with layer compute.
2. **Keep Tensor Parallelism strictly inside NVLink nodes:** Restricting TP = 8 to intra-node NVLink keeps communication at **2.09 ms** (well below the **7.17 ms** compute window).
3. **Scale microbatch depth for Pipeline Parallelism:** Increasing microbatches from `M = 8` to `M = 64` on PP = 8 shrinks the idle pipeline bubble from **46.7% down to 9.9%** (`lab03`).

#### Where It Breaks (Disproof Condition)

- **Small global batch size:** If training requires a tiny global batch size (so `M` cannot grow to 64), pipeline bubbles stay large (`>= 46.7%`) and FSDP communication cannot be amortized over enough compute.
- **Network congestion or straggler links:** If one inter-node InfiniBand link degrades, synchronous all-reduce/all-gather barriers stall the entire data-parallel group.

#### Pinned Lab Evidence (`lab03`)

- Static 70B training state = **1,043.1 GiB**; pure DP = **1,043.1 GiB/GPU** (overflows 80 GiB) vs. 64-way FSDP = **16.3 GiB/GPU** (fits 80 GiB).
- Layer compute = **7.17 ms**; TP = 8 over NVLink = **2.09 ms** vs. InfiniBand = **18.79 ms** (**2.62×** stall ratio).
- PP = 8 pipeline bubble: `M = 8` microbatches = **46.7%** vs. `M = 64` microbatches = **9.9%**.

---

### Plane 2C: Lifecycle Scaling, Data Limits & Matrix Optimizers

*Covers: Chinchilla vs. inference-aware lifecycle scaling (`lab04`, `lab12`), epoch repetition decay (`lab04`), W4A16 quantization + T² test-time pass@k co-design (`lab09`), and matrix-preconditioned / variance-reduced optimizers (`Muon`, `MARS-M` in `lab04`, `lab13`).*

#### The Big Picture & Everyday Picture

Imagine choosing between building a huge, gas-guzzling cargo truck cheaply in one month, or spending two months tuning a compact van that uses a tenth of the fuel. If you only drive it once, the cheap truck wins. If you drive it a million miles, the compact van pays for its extra factory work many times over.

Training-only scaling laws act as if a model will never be served. Once you count trillions of user replies, over-training a smaller model—and letting it think or verify multiple compact attempts at test time—saves enormous total compute. Meanwhile, training that smaller model longer runs straight into two walls: running out of fresh, unique text, and scalar optimizers that zigzag slowly down narrow, steep-walled valleys.

#### Why Is This a Problem?

1. **Training-only scaling misprices production models.** At target loss `2.05` in `lab04`, training-only Chinchilla scaling picks a **10.0B** model (`D/N = 69.9` tokens/parameter). Over a 20T-token serving lifetime, serving that 10B model burns more than twice the total lifecycle compute of an over-trained **3.0B** model. Similarly, in `lab12`, a Chinchilla-balanced `70B @ 20N` model spends `5.880e+23` training FLOPs plus `2.800e+23` inference FLOPs (`32.26%` inference share), costing **1.15×** more total lifecycle compute than an over-trained `8B @ 15T` model (`7.200e+23` train + `3.200e+22` inference, only `4.26%` inference share) at comparable proxy loss (`1.9366` vs. `1.9485`).
2. **Repeating training text hits diminishing returns.** Looping over 1T unique tokens for 8 epochs yields only **6.59T** effective tokens (**0.82** repetition efficiency in `lab04`).
3. **Scalar step sizes stall on ill-conditioned loss landscapes.** When some weight directions are steep and others are flat, scalar step sizes must stay small to avoid blowing up the steep directions, leaving flat directions crawling (**0.1492** scalar loss vs. **0.0083** equalized loss in `lab04`; noisy SGD **0.5494** vs. MARS-M **0.5361** in `lab13`).
4. **FP16/BF16 weights starve interactive serving batches.** At interactive batch `B = 64`, an H100 running BF16 (ridge point **295.2**) achieves only **21.7%** utilization (`lab09`).

#### Why Is It Hard? (Why Naive Fixes Fail)

- **Simply cranking up the learning rate diverges.** Without equalizing curvature across matrix directions, larger steps bounce out of steep ravines.
- **Scraping more duplicates does not add information.** Repeating identical paragraphs teaches memorization rather than new generalization support.
- **Naive multi-sample test-time search fails if the checker is noisy.** Generating `k = 8` compact attempts only beats one large-model attempt if a reliable verifier picks the true winner; adding a modeled 35% verifier-noise penalty drags the compact pass proxy down from **92.8%** to **60.3%** (`lab09`).

#### Deep 5-Whys Chain

1. **Why 1:** Why do frontier teams deliberately train smaller models far past the Chinchilla 20-tokens-per-parameter rule?
   *Because serving a 3B–8B model across trillions of tokens uses a fraction of the memory bandwidth and FLOPs of a 10B–70B model, saving **1.15×–2.16×** total lifecycle compute (`lab04`, `lab12`).*
2. **Why 2:** Why can't we keep over-training indefinitely on the same dataset?
   *Because repeated epochs yield diminishing marginal information (`6.59T` effective tokens from `8T` seen in `lab04`), and scalar optimizers converge slowly along flat curvature directions.*
3. **Why 3:** Why does weight quantization (W4A16) pair so tightly with compact test-time search?
   *Because shrinking weights 4× cuts the H100 interactive critical batch 4× (**295.2 → 73.8** tokens), lifting `B = 64` utilization from **21.7% to 86.7%** (`lab09`), making parallel compact samples cheap enough to search.*
4. **Why 4:** Why does compact test-time search still risk failing even when compute is cheap?
   *Because selecting among `k` candidates requires a verifier that distinguishes right answers from plausible-looking wrong ones.*
5. **Why 5 (Fundamental Limit):** **`sample_support`** (finite unique tokens and candidate diversity), **`information`** (curvature conditioning and signal extraction per update), and **`boundary_constraint`** (hardware memory-bandwidth ceiling on interactive batch size).

#### Why the Winning Approach Works (Causal Mechanism)

1. **Lifecycle-optimal over-training:** Paying extra upfront training FLOPs on a smaller `N` (e.g., `3.0B` at `D/N = 1560.2` in `lab04`, or `8B @ 15T` in `lab12`) shrinks the fixed per-token weight-fetch cost paid on every single future serving token, reducing total lifecycle compute by **2.16×** (`lab04`) and **1.15×** (`lab12`).
2. **Matrix-preconditioned & variance-reduced optimizers (`Muon`, `MARS-M`):** Orthogonalizing or equalizing matrix updates scales steps uniformly across singular directions instead of letting steep directions dictate a tiny global step size, reducing ill-conditioned loss from **0.1492 → 0.0083** (`lab04`) and improving noisy optimization (`0.5494 → 0.5361`, `1.02×` ratio in `lab13`).
3. **W4A16 + verified compact `pass@k` co-design:** Cutting weight bytes 4× removes HBM starvation at interactive batch `B = 64` (**21.7% → 86.7%** utilization), enabling `k = 8` compact samples (modeled **92.8%** pass vs. **62.0%** single large sample, **12.9×** modeled cost-per-success advantage in `lab09` under clean verification).

#### Where It Breaks (Disproof Condition)

- **Low lifetime serving volume:** If a model is served for `<= 0.1T` total tokens (`lab04`), upfront over-training never pays back its extra training cost.
- **Noisy or missing verifiers:** Under the `lab09` verifier-noise scenario, compact `pass@k` drops to **60.3%** proxy pass rate—below the **62.0%** single large-model baseline—and any real deployment requires matched, permissioned held-out calibration (`lab09` assumptions remain unverified).

#### Pinned Lab Evidence (`lab04`, `lab09`, `lab12`, `lab13`)

- `lab04`: Target loss `2.05` → Chinchilla `10.0B` (`D/N = 69.9`) vs. Lifecycle optimum at 20T serving = `3.0B` (`D/N = 1560.2`, **2.16×** lifecycle compute saving); 8 epochs on 1T unique = **6.59T** effective tokens (**0.82** efficiency); ill-conditioned loss scalar **0.1492** vs. equalized **0.0083**.
- `lab12`: `70B @ 20N` (`5.880e+23` train + `2.800e+23` inf, `32.26%` inf share, proxy loss `1.9366`) vs. `8B @ 15T` (`7.200e+23` train + `3.200e+22` inf, `4.26%` inf share, proxy loss `1.9485`) → **1.15×** total lifecycle compute advantage for `8B @ 15T`.
- `lab09`: H100 BF16 critical batch **295.2** → W4A16 **73.8**; `B = 64` utilization **21.7% → 86.7%**; illustrative scenario: large single-sample **62.0%** vs. compact `k = 8` **92.8%** (**12.9×** cost/success), dropping to **60.3%** under 35% verifier-noise proxy.
- `lab13`: Initial loss `8.0` → noisy SGD final loss **0.5494** vs. MARS-M **0.5361** (`1.02×` ratio).

---

## Plane 3: Asynchronous Reasoning Post-Training (RLVR)

*Covers: Verifiable-reward reinforcement learning (RLVR), heavy-tailed chain-of-thought stragglers, synchronous vs. length-capped/async rollout engines, GRPO zero-advantage collapse, mid-difficulty curriculum scheduling, and off-peak GPU leasing (`lab05`).*

### The Big Picture & Everyday Picture

Imagine a classroom taking a timed math quiz where the teacher refuses to grade anyone's paper until the slowest student finishes writing a twenty-page proof. Ninety-five percent of students finish in two minutes and stare at the ceiling for twenty more minutes. Now add a second problem: the teacher grades every table on a curve—comparing students at the same table against each other. If a question is so hard that every single student at a table gets zero, the curve produces zero feedback for anyone.

That is synchronous reasoning post-training. Generating reasoning traces takes almost all the wall-clock time, one long-winded trace freezes the whole cluster, and prompts that are either too hard or too easy produce flat groups with zero learning signal.

### Why Is This a Problem?

In `lab05`, reasoning rollout lengths follow a heavy-tailed distribution: the mean rollout is **3,172.5 tokens**, while the longest straggler reaches **16,000 tokens**. Because synchronous Reinforcement Learning with Verifiable Rewards (**RLVR**) holds a global barrier until every trace in the batch finishes, GPUs sit **80.2% idle**, and rollout generation consumes **99.2%** of total step wall-clock time (`lab05`).

Simultaneously, Group Relative Policy Optimization (**GRPO**) computes learning advantages by comparing `G = 8` sampled answers on the same prompt against their group mean. When a prompt is far too hard (pass probability `p = 0.05`), all 8 samples usually fail together: **66.3%** of groups have zero reward variance and contribute **zero gradient** (`lab05`).

### Why Is It Hard? (Why Naive Fixes Fail)

- **Speeding up the gradient update barely moves the needle.** Because rollout generation is **99.2%** of wall-clock time, making the backward pass twice as fast saves less than 0.4% of total step time.
- **Making prompts arbitrarily harder wastes rollout compute.** Hard benchmarks look impressive on paper, yet on `p = 0.05` tasks two-thirds of sampled GRPO groups collapse to zero advantage.
- **Letting async workers drift too far breaks training stability.** Decoupling rollout generation from weight updates eliminates barrier stalls, yet training on stale trajectories generated by old weights introduces off-policy bias.

### Deep 5-Whys Chain

1. **Why 1:** Why do GPUs sit **80.2% idle** during synchronous RLVR training?
   *Because every worker waits at a global synchronization barrier until the single **16,000-token** straggler finishes, even though the average trace finishes at **3,172.5 tokens** (`lab05`).*
2. **Why 2:** Why do reasoning traces have such extreme length variance compared to standard chat?
   *Because open-ended multi-step problem solving (code, proofs, backtracking) creates heavy-tailed token budgets where hard or looping chains run 5×–10× longer than typical ones.*
3. **Why 3:** Why does running more rollouts on very hard prompts (`p = 0.05`) still fail to teach the model quickly?
   *Because group-relative updates need contrast between passing and failing attempts; when all `G = 8` samples fail (**66.3%** of groups), the relative advantage is identically zero.*
4. **Why 4:** Why can't we simply grade every single token immediately as it is generated?
   *Because verifiable rewards (unit tests, math checkers) only fire after a complete candidate solution is finished and executed.*
5. **Why 5 (Fundamental Limit):** **`waiting_or_movement`** (synchronization barriers behind heavy-tailed stragglers), **`feedback_or_delay`** (terminal verification only after full trajectories), and **`sample_support`** (zero within-group variance at extreme difficulty).

### Why the Winning Approach Works (Causal Mechanism)

1. **Length-capped and asynchronous rollout engines:** Capping extreme rollout tails (e.g., at 4k tokens in `lab05`) and decoupling rollout pools from learner weight updates removes the global barrier wait, lifting rollout utilization to **55.3%** and delivering a **3.91×** step speedup (`lab05`).
2. **Mid-difficulty curriculum scheduling:** Routing RLVR compute toward prompts near `p ≈ 0.45` maximizes pass/fail contrast inside each `G = 8` group, slashing zero-advantage group waste from **66.3% down to 1.0%** (`lab05`).
3. **Preemptible off-peak GPU leasing:** Running async rollout workers on spare serving GPUs only when interactive user queues are empty (`services/orchestrator/` + `services/router-go/`) recovers idle fleet capacity without hurting live user latency.

### Where It Breaks (Disproof Condition)

- **Excessive policy staleness:** If asynchronous rollout workers lag too many weight-update steps behind the learner, importance-sampling variance spikes and policy updates destabilize.
- **Noisy or gameable verifiers:** If unit tests or math checkers contain loopholes, RLVR optimizes the proxy test rather than true reasoning (`incentive_or_proxy_gap`).

### Pinned Lab Evidence (`lab05`)

- Mean rollout length = **3,172.5 tokens**; max straggler = **16,000 tokens**.
- Synchronous rollout GPU idle fraction = **80.2%**; rollout share of step wall-clock time = **99.2%**.
- Length-capped (4k) / async rollout utilization = **55.3%**; step speedup = **3.91×**.
- GRPO (`G = 8`) zero-advantage group waste: at `p = 0.05` = **66.3%** vs. at `p = 0.45` = **1.0%**.

---

## Plane 4: Disaggregated Serving, KV-Cache Scheduling & Non-GIL Control

*Covers: Prefill vs. decode interference, head-of-line blocking, 400G RDMA vs. 10G Ethernet KV handoff, radix prefix-cache affinity, non-GIL Go data-plane routing, interactive preemption, W3C `traceparent` tracing, and shadow mirroring (`lab06`, `services/router-go/`).*

### The Big Picture & Everyday Picture

Imagine a grocery store with only one checkout lane shared by two kinds of shoppers: one customer with 200 items in a packed cart, and twenty customers each holding a single bottle of milk. Every time a 200-item cart enters the lane, all twenty milk buyers stand frozen in line.

Serving a language model has the exact same split. Reading a brand-new long prompt (**prefill**) is a heavy compute burst—the 200-item cart. Writing the next reply word for active chat users (**decode**) is a lightweight, memory-bandwidth-bound step that must happen smoothly every few milliseconds—the milk buyers. Mixing them on the same GPU makes every active user's screen stutter. Worse, if the store manager directing shoppers to lanes (the **request router**) can only talk to one person at a time because of a single-threaded lock, open checkout lanes sit empty even when customers are waiting outside.

### Why Is This a Problem?

1. **Colocated prefill bursts destroy decode tail latency.** In `lab06`, a 320 ms prompt-reading burst on a shared GPU spikes active users' p99 inter-token latency (**ITL**) from **18.0 ms to 338.0 ms**—making live streaming chat visibly freeze.
2. **Splitting GPUs fails if the wire between them is slow.** Moving a 16k-token KV cache (**4.03 GB**) from a prefill GPU to a decode GPU takes **3,221.2 ms** over 10G Ethernet—more than 10× slower than simply recomputing the 320 ms prefill locally (`lab06`).
3. **A single-core Python GIL router starves fast GPUs.** Even when GPUs are fast and disaggregated, a single-threaded Python Global Interpreter Lock (**GIL**) control plane caps routing throughput and leaves **62.5%** of downstream GPU capacity starved (`lab06`).

### Why Is It Hard? (Why Naive Fixes Fail)

- **Simply adding more colocated GPUs does not stop stalls.** As long as any single GPU mixes long prefills with live decodes, whichever users land on the GPU receiving a long prompt still experience 338 ms stutters.
- **Disaggregating blindly over commodity Ethernet makes latency worse.** If transferring the KV cache across the network takes longer than recomputing the prompt, splitting the pools adds seconds of delay.
- **Optimizing GPU kernels while ignoring host-CPU routing leaves GPUs idle.** High-concurrency token streaming, prefix-cache lookups, tracing, and shadow mirroring quickly saturate a single GIL-bound Python process.

### Deep 5-Whys Chain

1. **Why 1:** Why does one user pasting a long document spike every other user's reply latency from **18.0 ms to 338.0 ms**?
   *Because prefill and decode share the same GPU execution queue, so a 320 ms compute-heavy prefill burst blocks every memory-bound decode step behind it (`lab06`).*
2. **Why 2:** Why do prefill and decode interfere so badly on one chip?
   *Because prefill saturates compute units with all prompt tokens at once, while decode runs one token at a time and needs tight, predictable millisecond scheduling.*
3. **Why 3:** Why can't every cluster simply split prefill and decode onto separate machines?
   *Because the prefill machine must ship the **4.03 GB** KV cache to the decode machine; over 10G Ethernet that transfer takes **3,221.2 ms**, which is 10× slower than the 320 ms prefill itself.*
4. **Why 4:** Even with fast fabrics, why do GPUs still sit **62.5% starved** behind a Python router?
   *Because the Python GIL serializes concurrent HTTP/SSE parsing, prefix-tree lookups, and scheduling onto one CPU core.*
5. **Why 5 (Fundamental Limit):** **`waiting_or_movement`** (head-of-line queuing, KV byte transport across networks, and single-core CPU lock contention) and **`boundary_constraint`** (link bandwidth ceiling: 400G RDMA vs. 10G Ethernet).

### Why the Winning Approach Works (Causal Mechanism)

1. **Fabric-aware Prefill-Decode disaggregation:** Over **400G RDMA**, transferring the 4.03 GB 16k KV cache takes **80.5 ms**—well under the 320 ms prefill duration—allowing dedicated decode pools to hold p99 ITL at **18.0 ms**, an **18.8×** tail-latency reduction (`lab06`). When link telemetry detects a slow fabric (`kv_transfer_ms > prefill_ms`), the control plane automatically collapses back to colocated mode.
2. **Non-GIL Go data-plane router (`services/router-go/`):** Replacing the GIL-bound router with a concurrent Go router eliminates single-core serialization, delivering **2.43×** throughput over GIL routing in `lab06` (and >97k–100k local mock routes/sec under `go test -race`). It combines radix prefix-cache affinity (routing shared prefixes to warm KV nodes), live atomic preemption of off-peak RLVR leases, W3C `traceparent` propagation, real SSE TTFT/TPOT accounting, and non-blocking shadow mirroring.

### Where It Breaks (Disproof Condition)

- **Slow interconnects:** Whenever `kv_transfer_ms > prefill_ms` (such as 10G Ethernet at `3,221.2 ms` vs. `320 ms` prefill), disaggregation hurts both latency and cost and must auto-collapse.
- **Tiny prompts:** When prompts are very short (`< 1 ms` prefill), network handoff overhead exceeds any head-of-line blocking savings.

### Pinned Lab Evidence (`lab06`)

- Colocated p99 ITL = **338.0 ms** vs. Disaggregated p99 ITL = **18.0 ms** (**18.8×** reduction).
- 16k KV cache size = **4.03 GB**; transfer time over 400G RDMA = **80.5 ms** (beats 320 ms prefill) vs. 10G Ethernet = **3,221.2 ms** (breaks disaggregation).
- Single-core Python GIL router GPU starvation = **62.5%**; multicore non-GIL router throughput gain = **2.43×**.

---

## Plane 5: Agent Harness Compaction, Verification & Layered Deployment Safety

Plane 5 governs what happens once a model is placed inside an autonomous software loop and exposed to real users, untrusted documents, and external tools. It has two inseparable halves: **5A (Agent Harness Compaction & Verification)** and **5B (Layered Safety, Tamper Resistance & Custody)**.

---

### Plane 5A: Agent Harness Compaction & Verification

*Covers: Multi-step compounding error math ($p^T$), deterministic test-verified retry loops, structured context compaction, retry-attributed cost accounting with Wilson 95% confidence intervals, and reversible shadow circuit breakers (`lab07`, `app/backend/shadow_evaluator.py`).*

#### The Big Picture & Everyday Picture

Imagine assembling a 20-piece bookshelf in the dark without ever checking whether each screw went in straight. Even if you get each individual step right 90% of the time, the chance that all 20 steps go right without a single mistake is barely one in eight. Now imagine that before every screw, you re-read every crumpled receipt and scratch note from the previous nineteen steps—spending more time reading old trash than turning the screwdriver.

Autonomous coding and research agents fail in the exact same way. Running open-loop without checks compounds small per-step mistakes into near-certain task failure, while stuffing raw tool outputs into every turn multiplies token bills and drowns the model in stale noise.

#### Why Is This a Problem?

In `lab07`, an agent with **90%** per-step reliability running a 20-step task without step verification succeeds only **12.2%** of the time ($0.9^{20}$). Meanwhile, replaying raw, uncompacted tool logs across all 20 turns burns **325,000 prompt tokens** per attempt (`lab07`). Worse, naive evaluation dashboards often count only the tokens of the final winning attempt—hiding the true cost of failed retries and guardrail-blocked calls.

#### Why Is It Hard? (Why Naive Fixes Fail)

- **Waiting for a slightly smarter base model does not beat exponential decay.** Even lifting single-step accuracy from 90% to 95% leaves a 20-step open-loop task failing nearly two-thirds of the time ($0.95^{20} = 35.8\%$).
- **Truncating the oldest text blindly drops essential state.** Cutting off the front of a conversation saves tokens but deletes the user's original goal, file paths, or constraints.
- **Unbounded retries explode latency and spend.** Retrying blind without a deterministic check or a circuit breaker burns budget without knowing whether the patch improved.

#### Deep 5-Whys Chain

1. **Why 1:** Why does a 90%-reliable model fail **87.8%** of 20-step agent jobs?
   *Because without intermediate checks, every step must succeed independently in sequence ($0.9^{20} = 12.2\%$ in `lab07`).*
2. **Why 2:** Why does a single early mistake ruin the rest of the trajectory?
   *Because later steps condition on the corrupted output of earlier steps, propagating bad state forward without correction.*
3. **Why 3:** Why do raw agent logs burn **325,000 prompt tokens** across 20 turns?
   *Because appending full terminal dumps and file listings to every turn makes prompt length grow quadratically across turns.*
4. **Why 4:** Why do long raw logs hurt reliability in addition to cost?
   *Because stale error traces and verbose boilerplate dilute the compact working state needed for the next action.*
5. **Why 5 (Fundamental Limit):** **`feedback_or_delay`** (absent or late verification allowing errors to compound) and **`information`** (signal-to-noise degradation from uncompacted history).

#### Why the Winning Approach Works (Causal Mechanism)

1. **Deterministic step-verified retry loops:** Checking each step with an objective verifier (unit test, linter, schema check) catches errors locally before they propagate, lifting 20-step end-to-end success **7.24×** (**12.2% → 88.0%** in `lab07`).
2. **Structured context compaction:** Replacing raw historical tool dumps with a compact, structured state summary cuts 20-step prompt tokens **6.5×** (**325,000 → 50,000 tokens**). Together, verification plus compaction reduce total prompt cost per verified success by **40.9×** (`lab07`).
3. **Retry-attributed shadow evaluation & reversible circuit breakers (`app/backend/shadow_evaluator.py`):** Accounting for all retry and guardrail-blocked spend, reporting 95% Wilson confidence intervals, and tripping automatic rollback recommendations when TTFT, cost multiplier, guardrail block rate, or error budgets breach prevents silent regressions.

#### Where It Breaks (Disproof Condition)

- **Single-step tasks (`T = 1`):** Compaction and multi-step retry harnesses add latency and scaffolding overhead with no compounding-error benefit.
- **Unverifiable or subjective tasks:** When no objective test or oracle exists to check intermediate steps, retry loops cannot reliably distinguish progress from drift.

#### Pinned Lab Evidence (`lab07`)

- Steps = **20**; per-step reliability = **0.90**.
- Open-loop success = **12.2%** vs. Verified harness success = **88.0%** (**7.24×** reliability gain).
- Raw 20-step prompt tokens = **325,000** vs. Compacted = **50,000** (**6.5×** token reduction).
- Combined cost-per-verified-success reduction = **40.9×**.

---

### Plane 5B: Layered Safety, Tamper Resistance & Custody

*Covers: Base-model refusal bypass rates across 4 attack vectors, 4-layer runtime guardrails (`services/guardrails/`), open-weight fine-tuning safeguard collapse vs. Tamper-Attack Resistance (TAR), and external WORM Object-Lock & KMS custody contracts (`lab08`, `services/audit_retention/custody_adapters.py`).*

#### The Big Picture & Everyday Picture

Imagine locking a bank vault with a single polite sign on the front door that says "Please do not steal." A determined intruder simply wears a disguise, slides a note under a side door, or unscrews the hinges from the outside. Real banks use layered physical controls: lobby screening, locked inner doors, dual-key vaults, and an independent off-site ledger that the branch manager cannot erase.

Relying only on a model's built-in refusal voice is that polite sign. Attackers bypass single-layer refusals using encoded text, hidden instructions planted inside retrieved web pages, or tool misuse. And if the model's weights are released openly, a short fine-tuning run strips out standard refusal training in minutes. Likewise, writing audit hashes only to a local database on the same server proves nothing if an operator can overwrite or roll back that database.

#### Why Is This a Problem?

1. **Single-layer refusal fails frequently.** Across four synthetic attack vectors (direct jailbreak, encoding obfuscation, indirect RAG prompt injection, and tool misuse), relying on base-model refusal alone leaves a **37.5%** average bypass rate (`lab08`).
2. **Open-weight RLHF refusal collapses rapidly under fine-tuning.** When an attacker has weight access, standard RLHF refusal drops to **3.6%** safeguard survival after just **50 fine-tuning steps** (`lab08`).
3. **Local hashes do not prove external custody.** Self-signed hashes stored on local disk cannot prevent silent deletion or rollback by a compromised host.

#### Why Is It Hard? (Why Naive Fixes Fail)

- **Training a stricter refusal tone breaks normal use without closing system holes.** A base model cannot reliably distinguish trusted system instructions from untrusted retrieved text mixed into the same token stream, nor can it enforce least-privilege tool boundaries by itself.
- **Weight-level tamper resistance carries a capability tax.** Hardening open weights against adversarial fine-tuning degrades benign retain accuracy (`10.6%` tax in `lab08`) and still offers no mathematical guarantee against arbitrary white-box retraining.

#### Deep 5-Whys Chain

1. **Why 1:** Why does a refusal-trained model still suffer a **37.5%** average bypass rate across attack vectors?
   *Because refusal lives inside the same next-token predictor that processes untrusted user text, encodings, and retrieved documents, with no external boundary enforcing tool permissions (`lab08`).*
2. **Why 2:** Why does indirect prompt injection inside retrieved documents hijack the model?
   *Because the attention mechanism treats untrusted data tokens and trusted instruction tokens inside the same context window.*
3. **Why 3:** Why do open-weight refusals vanish (**3.6%** survival) after 50 fine-tuning steps?
   *Because standard RLHF only suppresses harmful outputs on the surface without removing the underlying capability representations, so a few gradient steps reverse the refusal direction.*
4. **Why 4:** Why aren't local SQLite audit logs sufficient for safety governance?
   *Because an actor with write access to the local host can alter or roll back both the logs and their self-signed hashes.*
5. **Why 5 (Fundamental Limit):** **`incentive_or_proxy_gap`** (surface refusal and local self-signed hashes diverge from true adversarial resilience and independent custody) and **`boundary_constraint`** (loss of control once weights leave hosted runtime boundaries).

#### Why the Winning Approach Works (Causal Mechanism)

1. **Defense-in-depth runtime guardrails (`services/guardrails/`):** Stacking independent checks—input jailbreak screening, encoding normalization/detection, indirect-RAG content quarantine, and strict least-privilege tool allowlists—cuts hosted residual bypass **20.6×**, from **37.5% down to 1.8%** (`lab08`).
2. **Tamper-Attack Resistance (`TAR`) for open weights:** Training weights to resist rapid gradient-based unlearning preserves **64.1%** safeguard survival at **200 fine-tuning steps** (versus **3.6%** at 50 steps for standard RLHF), at an explicit **10.6%** benign retain-accuracy cost (`lab08`).
3. **External WORM Object-Lock & KMS custody contracts (`services/audit_retention/custody_adapters.py`):** Enforcing monotonic create-only checkpoint publication with externally administered Write-Once-Read-Many (**WORM**) retention and Key Management Service (**KMS**) signed envelopes separates operational hosts from audit custody.

#### Where It Breaks (Disproof Condition)

- **White-box open-weight adversaries:** Even with TAR (`64.1%` at 200 steps), no weight-level defense provides an absolute guarantee against well-resourced white-box retraining or capability distillation.
- **Unprovisioned external custody:** Until real owner-provisioned WORM buckets, KMS keys, and enterprise OIDC identities exist outside the local repo, `external_durability_verified` and `anti_rollback_verified` must remain strictly `false`.

#### Pinned Lab Evidence (`lab08`)

- Hosted base refusal average bypass = **37.5%** vs. 4-layer runtime stack = **1.8%** (**20.6×** risk reduction).
- Open-weight RLHF survival at 50 fine-tuning steps = **3.6%** vs. TAR survival at 200 fine-tuning steps = **64.1%** (at **10.6%** benign retain-accuracy tax).

---

## Hype vs. Reality vs. Engineering Rule Board

| Plane | Common Industry Hype | First-Principles Reality (Pinned Labs) | Engineering Rule |
| :--- | :--- | :--- | :--- |
| **Plane 1** | "Our new chip delivers nearly 1,000 TFLOP/s, so inference will be instant." | Small-batch (`M = 1`) BF16 decoding sits deep below the **295.2 FLOP/byte** H100 ridge point at **0.3%** math utilization (`lab01`). | Measure arithmetic intensity first; optimize HBM byte movement (tiling, quantization, tile-aligned MoE) before chasing peak FLOPs. |
| **Plane 2A** | "Sparse MoE cuts active parameters 10×, so it runs on tiny GPUs." | A 30B-A3B MoE cuts active FLOPs **10.0×**, yet all **55.9 GiB** of weights stay in VRAM and routing skew causes **2.31×** slowdowns (`lab02`). | Budget VRAM for *total* weights + KV cache; compress KV with MLA/Hybrid (`240 → 8.44 / 3.05 GiB`) and balance experts without competing loss penalties (`lab11`). |
| **Plane 2B** | "Just scale Tensor Parallelism across all nodes in the cluster." | TP = 8 over InfiniBand takes **18.79 ms** against **7.17 ms** compute (**2.62×** stall), whereas NVLink takes **2.09 ms** (`lab03`). | Keep TP inside NVLink domains; shard static state across nodes with FSDP (**16.3 GiB/GPU**); scale PP microbatches (`M = 64` → **9.9%** bubble). |
| **Plane 2C** | "Chinchilla `D = 20N` is always the optimal training recipe." | Over a 20T serving lifetime, over-training smaller models cuts total lifecycle compute **2.16×** (`lab04`) and **1.15×** (`lab12`). | Optimize total lifecycle compute (train + serving), not pre-training end-of-run loss alone—unless serving volume is `<= 0.1T` tokens. |
| **Plane 3** | "Harder reasoning benchmarks automatically produce smarter RL models." | Synchronous RLVR leaves GPUs **80.2%** idle on 16k stragglers, and `p = 0.05` prompts waste **66.3%** of `G = 8` GRPO groups (`lab05`). | Cap or decouple rollouts (**3.91×** speedup) and schedule mid-difficulty curricula near `p ≈ 0.45` (**1.0%** zero-advantage waste). |
| **Plane 4** | "Always disaggregate prefill and decode on every serving cluster." | Disaggregation cuts p99 ITL **18.8×** on 400G RDMA (**80.5 ms** KV transfer), yet fails on 10G Ethernet (**3,221.2 ms**); Python GIL routers starve **62.5%** of GPUs (`lab06`). | Disaggregate only when `kv_transfer_ms < prefill_ms`; auto-collapse on slow links; run routing in a non-GIL data plane (`services/router-go/`). |
| **Plane 5** | "A refusal-trained model with raw chat history and local hash logs is production-ready." | Open-loop 20-step agents fail **87.8%** of the time (`lab07`), base refusal has **37.5%** bypass (`lab08`), and local hashes cannot prove external custody. | Pair deterministic step verifiers + compaction (**40.9×** cost/success), 4-layer guardrails (**20.6×** bypass cut), and independent WORM/KMS custody. |

---

## Honest Trust Boundaries & Governance

Good systems engineering draws a sharp line between **deterministic first-principles models** and **production-verified evidence**. This repository enforces that boundary explicitly:

- **MML Review Gate:** All 12 MML concept packets in `mml/` remain `review_status: "draft_awaiting_meaning_review"` with **`claims_allowed: false`** until a human completes Meaning Review (`Accept / Revise / Reject`).
- **Simulation Scope:** All quantitative figures from `lab01`–`lab13` are fixed-input, deterministic Zero-GPU calculations pinned to `data/exports/lab-verification-results.json`. They illustrate causal mechanisms and crossover points; they are **not** live multi-node cluster benchmarks. In particular, `lab09` explicitly separates vendor-pinned H100 SXM specs (`3.35 TB/s`, derived `989 TFLOP/s` dense BF16) from illustrative scenario assumptions (`62%` / `28%` success, `0.035` cost ratio, `35%` verifier noise) that require matched, permissioned held-out calibration.
- **External & Production Authorization Gates:** Every external gate remains strictly **`false`** until independently reviewable external owner evidence exists:
  - `claims_allowed: false`
  - `production_authorized: false`
  - `data_rights_authorized: false`
  - `held_out_execution_authorized: false`
  - `external_durability_verified: false`
  - `anti_rollback_verified: false`

---

*Prepared for `berkeley-ee290-scalable-ai-concepts-research` — Signal-Desk First-Principles Edition.*
