# Scalable AI From First Principles: A 5-Whys Engineering Whitepaper

> **Document Scope & Trust Boundary:** Every number in this whitepaper comes from verified local files in `berkeley-ee290-scalable-ai-concepts-research` (`research/SOTA-LANDSCAPE-AND-PROBLEM-SOLUTION-ATLAS.md`, `data/exports/lab-verification-results.json`, `labs/lab01`–`lab13`, `research/deep-surveys/`, and `mml/`). All 12 concept packets remain `draft_awaiting_meaning_review` (`claims_allowed: false`). All lab numbers are fixed-input Zero-GPU math models, not live multi-server cluster runs. All external governance gates (`data_rights_authorized`, `held_out_execution_authorized`, `external_durability_verified`, `anti_rollback_verified`, and `production_authorized`) remain `false`.

---

## Executive Summary: What Physically Happens Inside Scalable AI

Large AI systems often appear to be a set of unrelated technical terms. Strip away the labels, and one physical fact drives all five layers of the system:

**Fast math circuits on modern chips outran memory speed, network cables, step-by-step error checks, and single-layer safety filters.**

Here is what happens physically at every layer:

- A graphics chip multiplies numbers hundreds of times faster than its main memory can send those numbers. When a model generates one word for one user, 99.7% of the chip's math circuits sit idle (`lab01`).
- Saving per-word memory notes for long conversations fills chip memory faster than the model's own learned numbers (`lab02`).
- Splitting one model layer across separate servers stalls the chips because cables between servers move data much more slowly than wires inside one server (`lab03`).
- Training rules that ignore future user traffic pick models that are too large to serve cheaply across trillions of generated words (`lab04`, `lab12`).
- Teaching a model to reason with pass/fail tests stalls almost the entire cluster while waiting for the single longest answer to finish (`lab05`).
- Running long prompt reads and live reply writes on the same chip makes every active user wait whenever a long prompt arrives (`lab06`).
- An automated multi-step tool loop with 90% per-step reliability fails 87.8% of the time across 20 unchecked steps (`lab07`).
- Relying on one built-in refusal rule fails 37.5% of the time against encoded prompts, hidden document text, and tool misuse (`lab08`).

Every engineering fix across these five planes targets one or more of **six fundamental limits**:

1. **`waiting_or_movement`** — Time spent moving bytes across chip memory or network cables, or waiting at group barriers while math circuits sit idle.
2. **`boundary_constraint`** — Hard physical caps such as 80 GiB of chip memory, cable bandwidth limits, or fixed hardware block sizes.
3. **`sample_support`** — Finite unique training text, shrinking returns from repeating the same text, or groups of attempts that all pass or all fail with zero contrast.
4. **`information`** — Useful signal buried inside oversized raw logs, or slow progress along flat slopes of a training error surface.
5. **`feedback_or_delay`** — Small mistakes that multiply across unchecked steps, or tests that only return a score after a full multi-thousand-word answer finishes.
6. **`incentive_or_proxy_gap`** — A gap between a cheap surface check (a refusal reply, a noisy grader, or a local file hash) and true system safety or independent record custody.

### Master Map: 5 Planes, 12 Topics, 13 Verified Labs

| Plane | Plain Question | Topics Covered | Fundamental Limits | Pinned Labs |
| :--- | :--- | :--- | :--- | :--- |
| **Plane 1: Chip Memory & Block Math** | Why does a fast chip sit idle? | Math-to-memory ratio, main memory vs. fast on-chip memory, block-by-block attention, tile-aligned expert batching | `waiting_or_movement` | `lab01`, `lab10` |
| **Plane 2A: Compact Memory & Sparse Models** | Why can a smaller model still fill chip memory? | Full vs. grouped vs. compressed saved word notes, mixed attention layers, sparse expert routing, bias-based load balancing | `boundary_constraint`, `waiting_or_movement` | `lab02`, `lab11` |
| **Plane 2B: Multi-Chip Splitting & Cables** | Why can more servers make training slower? | Splitting saved training state across chips, splitting layers inside vs. across servers, stage-by-stage waiting gaps | `waiting_or_movement`, `boundary_constraint` | `lab03` |
| **Plane 2C: Lifetime Cost, Data Limits & Matrix Updates** | Why do teams train smaller models for longer? | Training-only vs. lifetime compute, multi-pass text decay, 4-bit weights with multi-try checking, matrix-equalized weight updates | `sample_support`, `information`, `boundary_constraint` | `lab04`, `lab09`, `lab12`, `lab13` |
| **Plane 3: Async Reasoning Training** | Why is teaching a model to reason mostly waiting? | Long-tail answer lengths, decoupled answer generation, zero-contrast group collapse, mid-difficulty prompt selection | `waiting_or_movement`, `feedback_or_delay`, `sample_support` | `lab05` |
| **Plane 4: Split Serving & Multi-Core Routing** | Why does one long prompt stall everyone else? | Prompt-reading vs. reply-writing clash, fast vs. slow cable note transfer, multi-core request routing | `waiting_or_movement`, `boundary_constraint` | `lab06` |
| **Plane 5A: Checked Tool Loops & Log Trimming** | Why does a 20-step job fail when each step is 90% right? | Compounding failure math ($p^T$), test-checked retries, structured state summaries, full retry cost tracking | `feedback_or_delay`, `information` | `lab07` |
| **Plane 5B: Layered Safety, Hardened Weights & Custody** | Why is a refusal reply not enough for safety? | Four-layer runtime checks, fine-tuning resistant open weights, append-only external record custody | `incentive_or_proxy_gap`, `boundary_constraint` | `lab08` |

---

## Plane 1: Chip Memory Speed & Block-Level Math

*Covers: Math-to-memory speed ratio, main chip memory vs. tiny fast on-chip memory, block-by-block attention (`lab01`), and hardware-block token rounding (`lab10`).*

### Direct Plain-English Mechanism

A graphics chip has two distinct parts: fast math circuits that multiply numbers, and a larger, slower main memory pool (**HBM**, high-bandwidth memory) that holds the model's learned numbers (weights) and working data. Right next to the math circuits sits a tiny, very fast on-chip memory (**SRAM**).

On an H100 chip, the math circuits can run **295.2** math steps in the time main memory takes to send one byte (`lab01`). This ratio—295.2 math steps per byte—is the chip's balance point (its **roofline ridge point**). When a model generates one word for one user, the chip loads billions of weights from main memory just to use each weight once. Because main memory cannot deliver numbers fast enough, **99.7%** of the math circuits sit idle (**0.3%** active in `lab01`).

### Why This Is a Problem

1. **Single-user word generation wastes almost all math hardware.** Running a single token (`M = 1`) through a `4096 × 4096` 16-bit (**BF16**) weight table uses only **0.3%** of the chip's 989 trillion math steps per second (`lab01`).
2. **Basic attention writes huge temporary tables to main memory.** Comparing every word against every earlier word in a 32,768-word prompt creates a giant score table. Writing that temporary score table to main memory for just one attention head moves **2.0 GiB** of data (`lab01`).
3. **Uneven expert batches waste math on empty zeros.** In sparse **Mixture-of-Experts (MoE)** models, each word goes to only a few small sub-models (experts). Because hardware math circuits process fixed-size rectangular blocks (tiles), uneven word counts per expert force the chip to pad partial blocks with zeros. That zero-padding wastes **43.3%** of grouped matrix math in `lab01` (and **9.86%** padded tokens in `lab10`).

### Why It Is Hard

- **Faster math circuits do not fix slow memory delivery.** Doubling math speed without increasing main memory bandwidth raises the balance point above 295.2 math steps per byte. Small-batch jobs then sit idle an even larger share of the time.
- **Standard attention expects the full row before dividing.** Turning raw word-comparison scores into weights (softmax) normally scans an entire row for its largest value and total sum. Straightforward code therefore writes the whole $N \times N$ score table to main memory first.
- **Fixed hardware blocks clash with uneven word routing.** Matrix math units execute fixed-size blocks. When 128 experts receive different token counts on every step, basic grouping either runs half-empty blocks or pads them with useless zeros.

### Deep 5-Whys Chain

1. **Why 1:** Why does a chip capable of 989 trillion math steps per second run at **0.3%** use on `M = 1` generation?
   *Because the math circuits finish multiplying each block of weights far faster than main memory (3.35 TB/s) can deliver the next block.*
2. **Why 2:** Why does so much data cross main memory?
   *Because single-word generation uses each fetched weight only once, basic 32k attention writes a **2.0 GiB** temporary score table per head, and unaligned expert grouping reads and multiplies zero-padded rows.*
3. **Why 3:** Why can the chip not keep the whole model and score table in its fast on-chip memory?
   *Because fast on-chip memory (SRAM) holds only tens of megabytes, while main memory (HBM) holds tens of gigabytes.*
4. **Why 4:** Why is main memory orders of magnitude slower than local math circuits?
   *Moving electrical signals across package wires and external memory banks takes far more time and energy per bit than switching transistors inside a local math unit.*
5. **Why 5 (Fundamental Limit):** **`waiting_or_movement`** — Physical byte-transport speed caps throughput whenever a job performs fewer than **295.2** math steps per byte loaded from main memory.

### Why the Solution Works

1. **Block-by-block fused attention (`FlashAttention`):** The chip loads small blocks of query, key, and value numbers into fast on-chip memory (SRAM). It updates a running maximum and running normalization sum one block at a time, and writes only the final result back to main memory. Because the giant intermediate score table never touches main memory, main memory traffic drops **28.6×** (`lab01`) while producing the exact same math result.
2. **Block-aligned token rounding and transfer overlap (`SonicMoE`):** Instead of padding uneven expert batches with dead zeros, the router rounds each expert's token count to match hardware block boundaries and loads the next block while multiplying the current one. This raises block use from **90.14% to 98.46%**, cuts saved intermediate activation memory by **45.0%** (`550.0 MB` per 1,000 tokens in `lab10`), and reduces grouped matrix math by **1.77×** (`lab01`).

### Where It Breaks (Disproof Condition)

- **Large batches already fill the math circuits.** At batch size `M >= 1024`, a `4096 × 4096` 16-bit matrix multiply already hits **100.0%** math use (`lab01`). Extra block-tiling code gives zero wall-clock speedup once memory is no longer the bottleneck.
- **Short prompts already fit on-chip.** When a prompt is short enough that its score table stays inside fast on-chip caches, fused block-by-block attention adds control overhead without cutting main memory trips.

### Pinned Lab Numbers (`lab01`, `lab10`)

- `lab01`: H100 SXM balance point = **295.2 FLOP/byte**; `M = 1` math use = **0.3%** vs. `M = 1024` = **100.0%**; 32k single-head basic score table = **2.0 GiB**; FlashAttention main-memory traffic cut = **28.6×**; MoE grouped-math padding waste = **43.3%**; tile-aligned rounding math cut = **1.77×**.
- `lab10`: Useful routed tokens = **16,384**; basic padded tokens = **18,176** (**9.86%** waste) vs. tile-rounded = **16,640**; tile use rises **90.14% → 98.46%** (`1.092×` compute ratio); activation memory cut = **45.0%** (`550.0 MB` per 1,000 tokens).

---

## Plane 2: Compact Memory Architecture, Multi-Chip Splitting & Lifetime Scaling

Plane 2 covers three linked engineering problems: how a model stores long conversations in limited chip memory (**2A**), how teams split training across dozens or thousands of chips (**2B**), and how teams balance training cost against trillions of future user replies (**2C**).

---

### Plane 2A: Compact Saved Word Notes & Sparse Expert Models

*Covers: Full Multi-Head Attention (MHA) vs. Grouped-Query Attention (GQA) vs. Multi-Head Latent Attention (MLA), mixed-layer hybrid attention, sparse MoE memory vs. math, uneven routing delays, and bias-based load balancing (`lab02`, `lab11`).*

#### Direct Plain-English Mechanism

To avoid re-reading an entire conversation from word one every time it writes a new word, a language model saves per-word summary vectors (its **KV cache**, or saved word notes) in chip memory (**VRAM**). In standard **Multi-Head Attention (MHA)**, the model stores separate full key and value vectors for every attention head at every layer for every single word.

In a sparse **Mixture-of-Experts (MoE)** model, each layer holds many small sub-models (experts), and a router picks only a few experts for each word. Active math drops sharply, but every expert's weights must still sit in chip memory so any word can use them on demand.

#### Why This Is a Problem

1. **Saved word notes fill chip memory faster than the model's own weights.** At 128,000 tokens of context, standard MHA needs **240.0 GiB** of saved word notes for one single user (`lab02`). Inside a 40 GiB memory budget for saved notes, **0** concurrent 128k users fit. Even at 32,000 tokens in `lab11`, MHA uses **122.0 GiB** (`3,904.0 KB/token`).
2. **Sparse experts cut math but keep full weight memory and create uneven delays.** A 30B-total / 3B-active MoE model cuts active math **10.0×**, yet all **55.9 GiB** of weights still occupy chip memory (`lab02`). When routing sends too many tokens to one overloaded expert, all other experts wait for it, creating a **2.31×** slowdown (`lab02`).
3. **Penalty terms for expert balance fight next-word prediction.** Adding an extra penalty to the training loss to force equal expert counts pulls weight updates away from language accuracy, leaving a **0.16** residual error in `lab11`.

#### Why It Is Hard

- **Dropping attention heads coarsely still hits memory caps.** Sharing key/value heads in coarse **Grouped-Query Attention (GQA-8)** cuts 128k saved notes to **30.0 GiB** (`lab02`), which still fits only **1** user in 40 GiB.
- **Deleting old words breaks exact lookup.** Dropping early text saves memory only if the user never asks about facts from the start of the document.
- **Strong balancing penalties distort specialization.** Forcing uniform expert counts through the main training loss pushes tokens into the wrong experts.

#### Deep 5-Whys Chain

1. **Why 1:** Why can a chip with 40 GiB set aside for saved word notes serve **0** concurrent 128k MHA users?
   *Because one 128k MHA session needs **240.0 GiB** of saved word notes—six times the available space (`lab02`).*
2. **Why 2:** Why are MHA saved word notes so large?
   *Because MHA writes separate full key and value vectors for every head at every layer (`3,904.0 KB/token` in `lab11`), growing in direct proportion to prompt length.*
3. **Why 3:** Why does switching to sparse MoE not remove chip memory pressure?
   *Because MoE skips math on inactive experts, yet all **55.9 GiB** of total weights must remain loaded in chip memory for per-token routing.*
4. **Why 4:** Why does one crowded expert slow down the whole layer?
   *Because parallel experts wait at a shared barrier after each routing round, so the single busiest expert sets the step time (**2.31×** slowdown).*
5. **Why 5 (Fundamental Limit):** **`boundary_constraint`** (fixed chip memory capacity) paired with **`waiting_or_movement`** (synchronization behind overloaded experts and loading large saved notes from main memory on every generated word).

#### Why the Solution Works

1. **Compressed shared notes (`Multi-Head Latent Attention`, MLA) and mixed layers (`Hybrid Attention`):** Instead of saving separate key and value vectors for every head, MLA compresses each token into one small shared vector and rebuilds per-head values during matrix multiplication. In `lab02`, MLA shrinks 128k saved notes **28.4×** (`240.0 GiB → 8.44 GiB`, fitting **4** concurrent users in 40 GiB). In `lab11` (32k setup), MLA achieves **56.89×** compression (`122.0 GiB → 2.145 GiB`, `68.62 KB/token`). Mixing local-window and latent layers in **Hybrid Attention** drops 128k saved notes to **3.05 GiB**, fitting **13** concurrent users in 40 GiB (`lab02`).
2. **Penalty-free bias balancing (`aux-loss-free`):** Instead of adding a competing penalty to the training loss, the router adjusts a small per-expert bias number based on recent token counts. Because the main language-modeling gradients stay untouched, residual objective error drops from **0.16** to **3e-6** (`lab11`) while expert loads stay even.

#### Where It Breaks (Disproof Condition)

- **Short conversations:** When prompts are only a few hundred tokens long, static model weights dominate memory, so MLA projection steps add work with almost no memory relief.
- **Sudden single-topic traffic spikes:** If a burst of live traffic routes 90% of tokens to one narrow topic, slow-moving routing biases lag behind the spike unless hard per-expert capacity caps limit peak load.

#### Pinned Lab Numbers (`lab02`, `lab11`)

- `lab02`: 128k saved word notes: MHA = **240.0 GiB**, GQA-8 = **30.0 GiB**, MLA = **8.44 GiB** (**28.4×** smaller), Hybrid = **3.05 GiB**; concurrent 128k sessions in 40 GiB = **0 vs. 4 vs. 13** (MHA vs. MLA vs. Hybrid); 30B-A3B MoE active math cut = **10.0×**, weight memory = **55.9 GiB**, routing skew slowdown = **2.31×**.
- `lab11`: 32k saved word notes: MHA = **122.0 GiB** (`3,904.0 KB/token`) vs. MLA = **2.145 GiB** (`68.62 KB/token`, **56.89×** smaller); penalty-based balancing error = **0.16** vs. bias-only balancing = **3e-6**.

---

### Plane 2B: Multi-Chip Parallelism & Interconnect Speed

*Covers: Static training state size, full-copy Data Parallelism (DP) vs. sharded state (FSDP/ZeRO), intra-layer Tensor Parallelism (TP) over intra-server NVLink vs. cross-server InfiniBand, and stage-by-stage Pipeline Parallelism (PP) waiting gaps (`lab03`).*

#### Direct Plain-English Mechanism

Training a large model requires storing more than its weights. The system also stores gradients (the update directions) and optimizer state tables (running averages used to update weights). Together, these static training tables for a 70B model take **1,043.1 GiB** (`lab03`)—over 13 times more than one 80 GiB chip can hold.

To fit and train the model, engineers split the work across chips along several axes (**5D parallelism**): copying the model across data batches (**Data Parallelism**, DP), slicing static state across chips (**FSDP/ZeRO**), splitting individual layer matrices across chips (**Tensor Parallelism**, TP), placing consecutive layers on sequential stages (**Pipeline Parallelism**, PP), and placing experts on separate chips (**Expert Parallelism**, EP).

#### Why This Is a Problem

1. **Full copies overflow chip memory.** Pure Data Parallelism stores **1,043.1 GiB/GPU**, which cannot fit on an 80 GiB chip (`lab03`).
2. **Splitting one layer across separate servers stalls on cable speed.** In 8-way Tensor Parallelism (`TP = 8`), chips must combine partial matrix results on every single layer. Inside one server over fast **NVLink** traces, that exchange takes **2.09 ms** against **7.17 ms** of layer math. Across separate servers over slower **InfiniBand** cables, the exact same exchange jumps to **18.79 ms**—a **2.62×** stall ratio where chips wait more than twice as long as they compute (`lab03`).
3. **Sequential stages create startup and drain gaps.** Splitting a model into 8 sequential pipeline stages (`PP = 8`) with only `M = 8` small batches (**microbatches**) leaves chips idle **46.7%** of the time while the pipeline fills up and drains (`lab03`).

#### Why It Is Hard

- **Memory caps block simple replication, while cable speed blocks arbitrary layer splitting.** You cannot fit 1,043.1 GiB on one 80 GiB chip, yet splitting layers across cross-server cables makes communication slower than math.
- **Small training batches starve pipeline stages.** If global batch size is small, you cannot split it into enough microbatches to keep all 8 stages busy at once.

#### Deep 5-Whys Chain

1. **Why 1:** Why does spreading 8-way Tensor Parallelism across servers make training slower instead of faster?
   *Because cross-server InfiniBand communication takes **18.79 ms** per layer while the layer's math takes only **7.17 ms** (**2.62×** stall ratio in `lab03`).*
2. **Why 2:** Why must Tensor Parallelism communicate on every single layer?
   *Because splitting a matrix multiply across chips yields partial sums that must be added across all chips before the next step can start.*
3. **Why 3:** Why can we not avoid splitting layers by running pure Data Parallelism?
   *Because a 70B model's static training state is **1,043.1 GiB**, exceeding an 80 GiB chip by more than 13×.*
4. **Why 4:** Why are cross-server cables much slower than intra-server links?
   *Because optical cables and network switches between racks have fewer parallel lanes and higher signal delay than short direct copper traces inside one server box.*
5. **Why 5 (Fundamental Limit):** **`waiting_or_movement`** (cross-server cable speed and pipeline startup/drain stalls) paired with **`boundary_constraint`** (80 GiB per-chip memory cap).

#### Why the Solution Works

**Topology-matched parallelism** matches each split method to the link speed that can carry it:

1. **Shard static state across 64 chips (`FSDP`):** Dividing the 1,043.1 GiB static state across 64 chips cuts static memory to **16.3 GiB/GPU** (`lab03`), fitting inside 80 GiB with space left for activations while overlapping weight fetches with layer math.
2. **Keep Tensor Parallelism strictly inside one server:** Running `TP = 8` only over intra-server NVLink keeps per-layer communication at **2.09 ms**, well inside the **7.17 ms** math window.
3. **Feed deep microbatches into Pipeline Parallelism:** Raising microbatches from `M = 8` to `M = 64` on `PP = 8` shrinks the idle pipeline gap from **46.7% down to 9.9%** (`lab03`).

#### Where It Breaks (Disproof Condition)

- **Tiny global batch sizes:** If a training run requires a small global batch so `M` cannot reach 64, pipeline waiting gaps remain high (`>= 46.7%`) and sharded weight fetches cannot hide behind math.
- **Degraded network links:** If a single cross-server cable slows down, group synchronization barriers stall every chip in that data-parallel group.

#### Pinned Lab Numbers (`lab03`)

- Static 70B training state = **1,043.1 GiB**; pure DP = **1,043.1 GiB/GPU** (overflows 80 GiB) vs. 64-way FSDP = **16.3 GiB/GPU** (fits 80 GiB).
- Layer math = **7.17 ms**; `TP = 8` over NVLink = **2.09 ms** vs. InfiniBand = **18.79 ms** (**2.62×** stall ratio).
- `PP = 8` idle pipeline gap: `M = 8` microbatches = **46.7%** vs. `M = 64` microbatches = **9.9%**.

---

### Plane 2C: Lifetime Compute Scaling, Data Repetition & Matrix Updates

*Covers: Training-only scaling (`Chinchilla`) vs. lifetime serving scaling (`lab04`, `lab12`), multi-pass text decay (`lab04`), 4-bit weight compression (`W4A16`) with multi-try checking (`lab09`), and matrix-equalized weight updates (`Muon`, `MARS-M` in `lab04`, `lab13`).*

#### Direct Plain-English Mechanism

Every AI model pays compute twice: once during training, and again on every single token served to users over its life. Training-only scaling rules (such as **Chinchilla**, which trains about 20 tokens per weight) minimize training cost alone. When a model serves trillions of user tokens, every extra billion weights must be read from main chip memory on every generated word.

Training a smaller model on far more text lowers future serving cost, but runs into two mathematical limits: repeating the same text teaches less on each pass, and standard scalar weight updates move slowly when error slopes are steep in one direction and flat in another.

#### Why This Is a Problem

1. **Training-only sizing wastes lifetime compute.** To hit target loss `2.05` in `lab04`, training-only scaling chooses a **10.0B** model (`D/N = 69.9` tokens per weight). Over a 20-trillion-token serving lifetime, serving that 10B model burns **2.16×** more total compute than an over-trained **3.0B** model (`D/N = 1560.2`). In `lab12`, a training-balanced `70B @ 20N` model spends `5.880e+23` training math steps plus `2.800e+23` serving math steps (`32.26%` serving share). An over-trained `8B @ 15T` model spends `7.200e+23` training steps plus `3.200e+22` serving steps (`4.26%` serving share) at nearly matched proxy loss (`1.9485` vs. `1.9366`), saving **1.15×** total lifetime compute.
2. **Repeating text loses value.** Passing over 1 trillion unique tokens for 8 full rounds (**epochs**) produces only **6.59T** effective tokens (**0.82** efficiency in `lab04`).
3. **Scalar step sizes crawl on uneven error slopes.** When some weight directions curve sharply and others are flat, a single global step size must stay tiny to avoid overshooting the steep directions. In `lab04`, scalar updates stall at **0.1492** loss versus **0.0083** for curvature-equalized updates. In `lab13`, noisy standard updates finish at **0.5494** loss versus **0.5361** for variance-reduced matrix updates (**MARS-M**).
4. **16-bit weights starve interactive serving batches.** At interactive batch `B = 64`, an H100 chip reading 16-bit (**BF16**) weights (balance point **295.2**) uses only **21.7%** of its math circuits (`lab09`).

#### Why It Is Hard

- **Raising a scalar learning rate causes divergence.** Without equalizing curvature across matrix directions, larger steps overshoot steep slopes.
- **Duplicating training text adds no new facts.** Repeated passes reinforce memorization instead of new generalization coverage.
- **Sampling multiple tries from a small model fails if the checker makes mistakes.** Generating `k = 8` compact attempts beats one large-model attempt only when a reliable checker picks the right answer. Adding a modeled 35% checker-noise penalty drops the compact pass rate from **92.8%** down to **60.3%** (`lab09`)—below the **62.0%** single large-model baseline.

#### Deep 5-Whys Chain

1. **Why 1:** Why do engineering teams train 3B–8B models far past the 20-tokens-per-weight rule?
   *Because serving a smaller model across trillions of tokens loads far fewer weight bytes per word, saving **1.15×–2.16×** total lifetime compute (`lab04`, `lab12`).*
2. **Why 2:** Why can teams not over-train forever on the same text archive?
   *Because repeated passes lose marginal novelty (**6.59T** effective tokens from 8T seen in `lab04`), and scalar optimizers stall along flat error directions.*
3. **Why 3:** Why does 4-bit weight compression (**W4A16**) pair directly with compact multi-try search?
   *Because cutting weight size 4× drops the H100 interactive balance batch 4× (**295.2 → 73.8** tokens), raising `B = 64` math use from **21.7% to 86.7%** (`lab09`) and making parallel attempts cheap to run.*
4. **Why 4:** Why can compact multi-try search still lose even when attempts are cheap?
   *Because picking the winner among `k` candidates requires an accurate verifier; noisy verifiers select wrong answers (**60.3%** pass proxy in `lab09`).*
5. **Why 5 (Fundamental Limit):** **`sample_support`** (finite unique text and candidate diversity), **`information`** (uneven curvature and update noise), and **`boundary_constraint`** (main-memory bandwidth cap on interactive batches).

#### Why the Solution Works

1. **Lifetime-aware over-training:** Spending extra upfront training math on a smaller model (`3.0B` at `D/N = 1560.2` in `lab04`; `8B @ 15T` in `lab12`) lowers the fixed weight-loading cost paid on every future user token, cutting total lifetime compute **2.16×** (`lab04`) and **1.15×** (`lab12`).
2. **Matrix-equalized and variance-reduced updates (`Muon`, `MARS-M`):** Rescaling weight updates across all matrix directions prevents steep slopes from throttling flat slopes, cutting ill-conditioned loss from **0.1492 → 0.0083** (`lab04`) and lowering noisy optimization loss from **0.5494 → 0.5361** (`1.02×` ratio in `lab13`).
3. **4-bit weights plus verified compact `pass@k`:** Cutting weight bytes 4× removes memory starvation at batch `B = 64` (**21.7% → 86.7%** math use), letting `k = 8` compact attempts reach a modeled **92.8%** pass rate versus **62.0%** for one large attempt (**12.9×** modeled cost-per-success advantage under clean verification in `lab09`).

#### Where It Breaks (Disproof Condition)

- **Low lifetime serving traffic:** If a model serves `<= 0.1T` total tokens over its entire life (`lab04`), extra upfront training never pays back.
- **Noisy or missing verifiers:** Under the `lab09` 35% verifier-noise model, compact `pass@k` drops to **60.3%**—worse than the **62.0%** single large-model baseline. All `lab09` scenario assumptions remain unverified until matched, permissioned held-out tests run.

#### Pinned Lab Numbers (`lab04`, `lab09`, `lab12`, `lab13`)

- `lab04`: Target loss `2.05` → training-only `10.0B` (`D/N = 69.9`) vs. 20T-serving optimum `3.0B` (`D/N = 1560.2`, **2.16×** lifetime compute cut); 8 passes on 1T unique = **6.59T** effective tokens (**0.82** efficiency); ill-conditioned loss scalar **0.1492** vs. equalized **0.0083**.
- `lab12`: `70B @ 20N` (`5.880e+23` train + `2.800e+23` inf, `32.26%` inf share, proxy loss `1.9366`) vs. `8B @ 15T` (`7.200e+23` train + `3.200e+22` inf, `4.26%` inf share, proxy loss `1.9485`) → **1.15×** total lifetime compute cut for `8B @ 15T`.
- `lab09`: H100 BF16 critical batch **295.2** → W4A16 **73.8**; `B = 64` math use **21.7% → 86.7%**; illustrative scenario: large single-sample **62.0%** vs. compact `k = 8` **92.8%** (**12.9×** cost/success), falling to **60.3%** under 35% verifier-noise proxy.
- `lab13`: Initial loss `8.0` → noisy SGD final loss **0.5494** vs. MARS-M **0.5361** (`1.02×` ratio).

---

## Plane 3: Asynchronous Reasoning Post-Training (RLVR)

*Covers: Pass/fail verifiable-reward reinforcement learning (RLVR), long-tail reasoning trace lengths, synchronous barrier stalls vs. length-capped/async generation, Group Relative Policy Optimization (GRPO) zero-contrast collapse, mid-difficulty prompt selection, and off-peak GPU leasing (`lab05`).*

### Direct Plain-English Mechanism

In **Reinforcement Learning with Verifiable Rewards (RLVR)**, a model generates multiple candidate step-by-step solutions (**rollouts**) for a math or coding task. An automated test checks each finished solution and assigns a binary pass or fail score. In **Group Relative Policy Optimization (GRPO)**, the system generates a group of `G = 8` attempts per prompt and scores each attempt relative to the group's average.

Because reasoning traces vary wildly in length, synchronous training holds a strict barrier: no chip starts the weight-update step until every single rollout in the batch finishes.

### Why This Is a Problem

1. **One slow trace freezes the entire cluster.** In `lab05`, the average rollout finishes at **3,172.5 tokens**, while the longest single trace (**straggler**) runs to **16,000 tokens**. Waiting at a synchronous barrier leaves chips **80.2% idle**, and rollout generation takes **99.2%** of total step wall-clock time (`lab05`).
2. **Extreme prompt difficulty produces zero learning signal.** In GRPO with `G = 8` samples per prompt, a very hard prompt (pass rate `p = 0.05`) causes all 8 samples to fail together **66.3%** of the time. When every sample in a group gets the same score, the relative advantage is zero and the step produces **zero weight update** (`lab05`).

### Why It Is Hard

- **Making the gradient step faster barely saves time.** Because rollout generation takes **99.2%** of wall-clock time, cutting gradient math time in half saves less than 0.4% of step duration.
- **Pushing harder prompts wastes rollout compute.** When prompts sit at `p = 0.05`, two-thirds of all sampled groups yield zero gradient.
- **Uncapped asynchronous drift destabilizes learning.** If rollout chips run too many steps behind the latest model weights, training updates on stale trajectories become noisy and unstable.

### Deep 5-Whys Chain

1. **Why 1:** Why do chips sit **80.2% idle** during synchronous RLVR training?
   *Because every worker stops at a shared barrier waiting for the single **16,000-token** straggler while average traces finish at **3,172.5 tokens** (`lab05`).*
2. **Why 2:** Why do reasoning traces vary so much in length?
   *Because multi-step search, code writing, and backtracking create heavy-tailed token counts where looping or hard problems run 5×–10× longer than typical traces.*
3. **Why 3:** Why do hard prompts (`p = 0.05`) stall group-relative learning?
   *Because GRPO updates depend on contrast between passing and failing attempts inside a group; when all 8 attempts fail (**66.3%** of groups), the contrast is zero.*
4. **Why 4:** Why can the system not grade each token immediately as it is written?
   *Because verifiable tests (unit tests, math solvers) only run after a complete candidate solution finishes.*
5. **Why 5 (Fundamental Limit):** **`waiting_or_movement`** (cluster barriers behind long-tail traces), **`feedback_or_delay`** (scoring only after full traces end), and **`sample_support`** (zero within-group pass/fail contrast at extreme difficulty).

### Why the Solution Works

1. **Length-capped and decoupled rollout engines:** Capping extreme rollout tails (at 4,000 tokens in `lab05`) and decoupling generation workers from weight-update workers removes the global barrier wait. Active chip use climbs to **55.3%**, delivering a **3.91×** step speedup (`lab05`).
2. **Mid-difficulty prompt scheduling:** Selecting prompts near a 45% pass rate (`p ≈ 0.45`) maximizes pass/fail contrast inside each `G = 8` group, cutting zero-advantage group waste from **66.3% down to 1.0%** (`lab05`).
3. **Preemptible off-peak GPU leasing:** Running async rollout workers on idle serving chips only when live user queues are empty (`services/orchestrator/` + `services/router-go/`) uses spare hardware without delaying user replies.

### Where It Breaks (Disproof Condition)

- **High policy staleness:** If async rollout workers lag too many updates behind the learner weights, off-policy bias destabilizes training.
- **Flawed or gameable tests:** If unit tests or math graders have loopholes, RLVR optimizes for passing the broken test instead of solving the task (`incentive_or_proxy_gap`).

### Pinned Lab Numbers (`lab05`)

- Mean rollout length = **3,172.5 tokens**; max straggler = **16,000 tokens**.
- Synchronous rollout chip idle share = **80.2%**; rollout share of step wall-clock time = **99.2%**.
- Length-capped (4k) / async rollout use = **55.3%**; step speedup = **3.91×**.
- GRPO (`G = 8`) zero-advantage group waste: at `p = 0.05` = **66.3%** vs. at `p = 0.45` = **1.0%**.

---

## Plane 4: Split Prompt-Reading & Reply-Writing Serving + Multi-Core Routing

*Covers: Prompt-reading (prefill) vs. reply-writing (decode) interference, 400G RDMA vs. 10G Ethernet saved-note transfer, prefix-cache routing, multi-core Go request routing vs. single-core Python GIL lock, live RLVR preemption, and shadow mirroring (`lab06`, `services/router-go/`).*

### Direct Plain-English Mechanism

Serving a language model involves two physically opposite jobs:

- **Prompt reading (`prefill`):** Processing all words of a new user prompt at once. This saturates the chip's math circuits in one heavy burst (for example, 320 ms for a long prompt).
- **Reply writing (`decode`):** Generating one new word at a time for each active user. This is limited by main memory speed and must repeat every few milliseconds so text streams smoothly.

Before any request reaches a GPU, a host-CPU **request router** parses connections, looks up shared prompt prefixes, tracks streaming timing, and assigns requests to GPUs.

### Why This Is a Problem

1. **Sharing one chip between both jobs causes streaming freezes.** When a 320 ms prompt-reading burst runs on the same chip as live reply writing, active users' 99th-percentile time between words (**p99 ITL**, inter-token latency) spikes from **18.0 ms to 338.0 ms** (`lab06`).
2. **Splitting chips fails over slow network cables.** Moving a 16k-token saved word-note block (**4.03 GB** KV cache) from a prompt-reading server to a reply-writing server over **10G Ethernet** takes **3,221.2 ms**—more than 10× slower than recomputing the 320 ms prompt locally (`lab06`).
3. **A single-core Python router starves fast GPUs.** Python's Global Interpreter Lock (**GIL**) forces concurrent request handling onto one CPU core, leaving **62.5%** of downstream GPU capacity starved (`lab06`).

### Why It Is Hard

- **Adding more shared chips does not remove freezes.** As long as each chip mixes long prompt reads with active reply writes, whichever users share a chip with a long prompt still hit 338.0 ms delays.
- **Splitting pools blindly over slow cables hurts latency.** If sending the 4.03 GB saved-note block across the wire takes longer than computing it locally, splitting adds seconds of delay.
- **Faster GPU kernels cannot bypass a blocked CPU router.** High-concurrency streaming, prefix lookups, tracing, and shadow copies quickly saturate a single-core router.

### Deep 5-Whys Chain

1. **Why 1:** Why does one user's long prompt spike other users' p99 word delay from **18.0 ms to 338.0 ms**?
   *Because prompt reading and reply writing share one chip execution queue, so a 320 ms prompt burst blocks every reply step behind it (`lab06`).*
2. **Why 2:** Why do prompt reading and reply writing clash on one chip?
   *Because prompt reading fills all math circuits with thousands of tokens at once, while reply writing runs one token at a time and needs steady millisecond scheduling.*
3. **Why 3:** Why does splitting them onto separate servers fail over 10G Ethernet?
   *Because sending the **4.03 GB** saved-note block across a 10G link takes **3,221.2 ms**, which is 10× slower than the 320 ms prompt read itself.*
4. **Why 4:** Why do fast GPUs still sit **62.5% starved** behind a Python router?
   *Because Python's GIL serializes concurrent network parsing, prefix-tree lookups, and scheduling onto one CPU core.*
5. **Why 5 (Fundamental Limit):** **`waiting_or_movement`** (head-of-line queuing, network byte transfer, and single-core CPU lock contention) and **`boundary_constraint`** (link speed ceiling: 400G RDMA vs. 10G Ethernet).

### Why the Solution Works

1. **Link-aware Prefill-Decode disaggregation:** Over **400G RDMA** (fast direct-memory networking), sending the 4.03 GB 16k saved-note block takes **80.5 ms**—well under the 320 ms prompt read. Dedicated reply-writing chips hold p99 word delay at **18.0 ms**, an **18.8×** reduction (`lab06`). When live measurements detect a slow link (`kv_transfer_ms > prefill_ms`), the router automatically falls back to shared mode.
2. **Multi-core Go request router (`services/router-go/`):** Moving routing out of single-core Python into concurrent Go removes lock serialization, delivering **2.43×** throughput over GIL routing in `lab06` (and >97k–100k local mock routes/sec under `go test -race`). It handles prefix-cache affinity, instant preemption of off-peak RLVR leases, W3C `traceparent` tracing, real streaming latency tracking (TTFT/TPOT), and non-blocking shadow copies.

### Where It Breaks (Disproof Condition)

- **Slow network links:** Whenever `kv_transfer_ms > prefill_ms` (such as 10G Ethernet at **3,221.2 ms** vs. 320 ms prefill), splitting makes latency worse and must collapse back to shared mode.
- **Very short prompts:** When prompts take under 1 ms to read, network handoff overhead costs more than any queuing delay it avoids.

### Pinned Lab Numbers (`lab06`)

- Shared-chip p99 word delay (ITL) = **338.0 ms** vs. Split-pool p99 ITL = **18.0 ms** (**18.8×** cut).
- 16k saved-note block = **4.03 GB**; transfer over 400G RDMA = **80.5 ms** (faster than 320 ms prefill) vs. 10G Ethernet = **3,221.2 ms** (breaks disaggregation).
- Single-core Python GIL router GPU starvation = **62.5%**; multi-core non-GIL router throughput gain = **2.43×**.

---

## Plane 5: Checked Agent Loops, Log Trimming & Layered Safety

Plane 5 governs what happens when a model runs inside a multi-step software loop (**5A**) and faces hostile inputs, untrusted documents, external tools, and open-weight fine-tuning (**5B**).

---

### Plane 5A: Step-Checked Agent Loops & Structured Log Trimming

*Covers: Compounding error math ($p^T$), test-checked retry loops, structured context compaction, full retry-attributed cost tracking with Wilson 95% confidence intervals, and automatic rollback circuit breakers (`lab07`, `app/backend/shadow_evaluator.py`).*

#### Direct Plain-English Mechanism

An automated agent completes a multi-step job by calling tools (reading files, editing code, running commands) across many turns. Without a check after each step, every turn depends on the unverified output of the previous turn. If the probability of getting one step right is `p = 0.90`, the probability of finishing `T = 20` independent steps without a single mistake is $0.90^{20} = 12.2\%$ (`lab07`).

At the same time, appending every full tool log to the conversation prompt makes prompt length grow quadratically across turns, burning tokens and diluting the facts needed for the next action.

#### Why This Is a Problem

1. **Small per-step errors compound into near-certain job failure.** At **90%** per-step reliability, a 20-step unchecked loop fails **87.8%** of the time (**12.2%** success in `lab07`).
2. **Replaying raw tool logs explodes token volume.** Keeping uncompacted logs across 20 turns consumes **325,000 prompt tokens** per run (`lab07`).
3. **Hiding failed retries misstates real cost.** Dashboards that count only the winning attempt hide the compute spent on failed retries and blocked tool calls.

#### Why It Is Hard

- **Small base-model gains cannot beat exponential decay.** Raising single-step reliability from 90% to 95% still leaves a 20-step unchecked loop failing 64.2% of the time ($0.95^{20} = 35.8\%$).
- **Cutting off old turns blindly deletes key requirements.** Dropping the earliest messages saves tokens but erases the user's goal, file paths, and constraints.
- **Unchecked retries waste budget.** Retrying without a deterministic pass/fail test or a spending cap burns tokens without proving progress.

#### Deep 5-Whys Chain

1. **Why 1:** Why does a 90%-reliable model fail **87.8%** of 20-step agent tasks?
   *Because without step-level checks, all 20 steps must succeed in sequence ($0.9^{20} = 12.2\%$ in `lab07`).*
2. **Why 2:** Why does one early mistake ruin the entire run?
   *Because later turns build on the corrupted output of the broken step, spreading the error forward.*
3. **Why 3:** Why do raw agent logs burn **325,000 prompt tokens** over 20 turns?
   *Because resending every previous terminal dump and file listing on every turn makes total prompt tokens grow with the square of the turn count.*
4. **Why 4:** Why do oversized raw logs also lower step reliability?
   *Because stale error dumps and boilerplate crowd out the compact working state needed for the next tool call.*
5. **Why 5 (Fundamental Limit):** **`feedback_or_delay`** (missing or late error checks allowing mistakes to multiply) and **`information`** (useful working state buried inside bloated raw history).

#### Why the Solution Works

1. **Test-checked local retry loops:** Checking each step with an objective test (unit test, linter, schema check) catches mistakes before they propagate, lifting 20-step task success **7.24×** (**12.2% → 88.0%** in `lab07`).
2. **Structured context compaction:** Replacing raw tool dumps with a compact, structured state summary cuts 20-step prompt tokens **6.5×** (**325,000 → 50,000 tokens**). Combined, step checks plus compaction cut total prompt cost per verified success by **40.9×** (`lab07`).
3. **Full retry-attributed evaluation and reversible circuit breakers (`app/backend/shadow_evaluator.py`):** Counting every retry and guardrail-blocked call, reporting 95% Wilson confidence intervals, and triggering automatic rollback recommendations when latency, cost multiplier, block rate, or error limits trip prevents silent production regressions.

#### Where It Breaks (Disproof Condition)

- **Single-step tasks (`T = 1`):** Compaction and multi-step retry loops add overhead with zero compounding-error benefit.
- **Tasks without objective tests:** When no automated checker can verify intermediate progress, retry loops cannot reliably separate fixes from drift.

#### Pinned Lab Numbers (`lab07`)

- Steps = **20**; per-step reliability = **0.90**.
- Unchecked open-loop success = **12.2%** vs. Test-checked harness success = **88.0%** (**7.24×** gain).
- Raw 20-step prompt tokens = **325,000** vs. Compacted = **50,000** (**6.5×** token cut).
- Combined cost-per-verified-success reduction = **40.9×**.

---

### Plane 5B: Layered Runtime Safety, Tamper-Resistant Weights & External Custody

*Covers: Single-layer refusal bypass rates, four-layer runtime guardrails (`services/guardrails/`), open-weight fine-tuning safeguard collapse vs. Tamper-Attack Resistance (TAR), and external WORM Object-Lock & KMS custody contracts (`lab08`, `services/audit_retention/custody_adapters.py`).*

#### Direct Plain-English Mechanism

A hosted language model processes trusted system instructions, untrusted user text, and untrusted retrieved documents inside the exact same token stream. Standard safety training teaches the model to output a refusal phrase when it recognizes a harmful request. Because that refusal runs inside the same token predictor—with no external enforcement boundary—encoding tricks, hidden document instructions (indirect **RAG** prompt injection), and tool-argument manipulation bypass it.

When model weights are released openly, anyone with the files can run a short fine-tuning job that updates the weights and erases standard refusal behavior. Separately, storing audit hashes only on the same local server proves nothing if an actor with server write access alters or rolls back both the logs and their hashes.

#### Why This Is a Problem

1. **Single-layer refusal fails often.** Across four synthetic attack probes (direct jailbreak, encoding tricks, indirect document injection, and tool misuse), base-model refusal alone suffers a **37.5%** average bypass rate (`lab08`).
2. **Standard open-weight refusal collapses quickly under fine-tuning.** Standard preference-tuned (**RLHF**) refusal drops to **3.6%** survival after just **50 fine-tuning steps** (`lab08`).
3. **Local hashes do not prove external record custody.** Self-signed hashes in a local database cannot stop silent deletion or rollback by a compromised host.

#### Why It Is Hard

- **Stricter refusal tone does not create a security boundary.** A token predictor cannot reliably separate trusted system rules from untrusted retrieved text in the same context window, nor can it enforce least-privilege tool permissions by itself.
- **Hardening open weights reduces benign task accuracy.** Training weights to resist adversarial fine-tuning carries a **10.6%** benign accuracy cost (`lab08`) and still offers no mathematical guarantee against unrestricted white-box retraining.

#### Deep 5-Whys Chain

1. **Why 1:** Why does a refusal-trained model still suffer a **37.5%** average bypass rate?
   *Because refusal runs inside the same next-token predictor that reads untrusted text and retrieved files, with no separate layer enforcing tool permissions (`lab08`).*
2. **Why 2:** Why does hidden text inside retrieved documents hijack the model?
   *Because attention processes untrusted document tokens and trusted instruction tokens inside the same shared window.*
3. **Why 3:** Why do open-weight refusals collapse to **3.6%** survival after 50 fine-tuning steps?
   *Because standard RLHF suppresses harmful outputs on the surface without removing the underlying capability weights, so a few gradient steps undo the suppression.*
4. **Why 4:** Why are local SQLite audit hashes insufficient for safety governance?
   *Because any actor with write access to the local host can overwrite or roll back both the log rows and their self-signed hashes.*
5. **Why 5 (Fundamental Limit):** **`incentive_or_proxy_gap`** (surface refusal replies and local self-signed hashes diverge from true adversarial resilience and independent custody) and **`boundary_constraint`** (loss of runtime control once weight files leave hosted servers).

#### Why the Solution Works

1. **Four-layer runtime guardrails (`services/guardrails/`):** Stacking four independent checks—input jailbreak screening, encoding normalization, indirect-document quarantine, and strict least-privilege tool allowlists—cuts hosted bypass **20.6×**, from **37.5% down to 1.8%** (`lab08`).
2. **Tamper-Attack Resistance (`TAR`) for open weights:** Training weights specifically to resist gradient-based unlearning holds **64.1%** safeguard survival at **200 fine-tuning steps** (compared with **3.6%** at 50 steps for standard RLHF), at an explicit **10.6%** benign accuracy cost (`lab08`).
3. **External append-only custody contracts (`WORM` Object-Lock and `KMS` signing in `services/audit_retention/custody_adapters.py`):** Publishing monotonic create-only checkpoints to externally managed Write-Once-Read-Many (**WORM**) storage signed by an independent Key Management Service (**KMS**) separates operational servers from audit custody.

#### Where It Breaks (Disproof Condition)

- **White-box open-weight retraining:** Even with TAR (**64.1%** survival at 200 steps), no weight-level method provides an absolute guarantee against well-resourced white-box retraining.
- **Unprovisioned external custody:** Until real owner-provisioned WORM buckets, KMS keys, and enterprise OIDC identities exist outside this repository, `external_durability_verified` and `anti_rollback_verified` must stay `false`.

#### Pinned Lab Numbers (`lab08`)

- Hosted base refusal average bypass = **37.5%** vs. 4-layer runtime guardrails = **1.8%** (**20.6×** risk cut).
- Open-weight RLHF survival at 50 fine-tuning steps = **3.6%** vs. TAR survival at 200 fine-tuning steps = **64.1%** (at **10.6%** benign accuracy cost).

---

## Hype vs. Reality vs. Engineering Rule Board

| Plane | Common Industry Claim | First-Principles Reality (Pinned Labs) | Engineering Rule |
| :--- | :--- | :--- | :--- |
| **Plane 1** | "Near-1,000 TFLOP/s chips make decoding instant." | Single-token (`M = 1`) 16-bit decoding sits below the **295.2 FLOP/byte** H100 balance point at **0.3%** math use (`lab01`). | Measure math-per-byte first; cut main memory trips (tiling, 4-bit weights, aligned MoE) before chasing peak math specs. |
| **Plane 2A** | "Sparse MoE cuts active parameters 10×, so it fits small GPUs." | A 30B-A3B MoE cuts active math **10.0×**, yet all **55.9 GiB** of weights stay in chip memory and routing skew causes **2.31×** slowdowns (`lab02`). | Budget chip memory for *all* weights plus saved word notes; compress notes with MLA/Hybrid (`240 → 8.44 / 3.05 GiB`) and balance experts with bias updates (`lab11`). |
| **Plane 2B** | "Spread Tensor Parallelism across every server in the cluster." | `TP = 8` over InfiniBand takes **18.79 ms** against **7.17 ms** layer math (**2.62×** stall), whereas NVLink takes **2.09 ms** (`lab03`). | Keep TP inside NVLink servers; shard static state across servers with FSDP (**16.3 GiB/GPU**); scale PP microbatches (`M = 64` → **9.9%** gap). |
| **Plane 2C** | "Chinchilla `D = 20N` is always the right training recipe." | Over a 20T serving lifetime, over-trained smaller models cut total lifetime compute **2.16×** (`lab04`) and **1.15×** (`lab12`). | Size models for total lifetime compute (training plus serving), unless lifetime serving volume stays `<= 0.1T` tokens. |
| **Plane 3** | "Harder reasoning benchmarks always train stronger RL models." | Synchronous RLVR leaves chips **80.2%** idle on 16k stragglers, and `p = 0.05` prompts waste **66.3%** of `G = 8` GRPO groups (`lab05`). | Cap or decouple rollouts (**3.91×** speedup) and schedule mid-difficulty prompts near `p ≈ 0.45` (**1.0%** waste). |
| **Plane 4** | "Always split prefill and decode on every serving cluster." | Splitting cuts p99 word delay **18.8×** on 400G RDMA (**80.5 ms** note transfer), yet breaks on 10G Ethernet (**3,221.2 ms**); Python GIL routers starve **62.5%** of GPUs (`lab06`). | Split only when `kv_transfer_ms < prefill_ms`; auto-collapse on slow links; run routing in multi-core Go (`services/router-go/`). |
| **Plane 5** | "Refusal training, raw chat logs, and local hash logs are production-ready." | Unchecked 20-step agents fail **87.8%** of the time (`lab07`), base refusal has **37.5%** bypass (`lab08`), and local hashes cannot prove external custody. | Combine test-checked retries with compaction (**40.9×** cost/success cut), 4-layer guardrails (**20.6×** bypass cut), and independent WORM/KMS custody. |

---

## Honest Trust Boundaries & Governance

Disciplined systems engineering separates **deterministic first-principles math models** from **live production proof**. This repository enforces that boundary explicitly:

- **Meaning Review Gate:** All 12 concept packets in `mml/` remain `review_status: "draft_awaiting_meaning_review"` with **`claims_allowed: false`** until a human completes Meaning Review (`Accept / Revise / Reject`).
- **Zero-GPU Model Scope:** All numbers from `lab01`–`lab13` are fixed-input deterministic Zero-GPU calculations pinned in `data/exports/lab-verification-results.json`. They verify causal mechanics and crossover points; they are **not** live multi-server cluster runs. In particular, `lab09` separates vendor-pinned H100 SXM specs (`3.35 TB/s`, derived `989 TFLOP/s` dense BF16) from illustrative scenario assumptions (`62%` / `28%` success, `0.035` cost ratio, `35%` verifier noise) that require matched, permissioned held-out calibration.
- **External & Production Authorization Gates:** Every external gate remains strictly **`false`** until independently reviewable external owner evidence exists:
  - `claims_allowed: false`
  - `production_authorized: false`
  - `data_rights_authorized: false`
  - `held_out_execution_authorized: false`
  - `external_durability_verified: false`
  - `anti_rollback_verified: false`

---

*Prepared for `berkeley-ee290-scalable-ai-concepts-research` — Signal-Desk First-Principles Edition.*
