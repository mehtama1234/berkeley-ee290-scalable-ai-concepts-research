# Scalable AI From First Principles: A 5-Whys Engineering Whitepaper

> **Document Scope & Trust Boundary:** Every number in this whitepaper comes from verified local files in `berkeley-ee290-scalable-ai-concepts-research` (`research/SOTA-LANDSCAPE-AND-PROBLEM-SOLUTION-ATLAS.md`, `data/exports/lab-verification-results.json`, `labs/lab01`–`lab13`, `research/deep-surveys/`, and `mml/`). All 12 concept packets remain `draft_awaiting_meaning_review` (`claims_allowed: false`). All lab numbers are fixed-input Zero-GPU math models, not live multi-server cluster runs. All external governance gates (`data_rights_authorized`, `held_out_execution_authorized`, `external_durability_verified`, `anti_rollback_verified`, and `production_authorized`) remain `false`.

---

## Executive Summary: What Physically Happens Inside Scalable AI

Large AI systems often appear to be a tangle of unrelated technical labels. Strip away the labels, and one physical fact drives all five layers of the system:

**Fast math circuits on modern chips outran memory speed, network cables, step-by-step error checks, and single-layer safety filters.**

Here is what happens physically at every layer:

- A graphics chip multiplies numbers hundreds of times faster than its main memory can send those numbers. When a model writes one word for one user, **99.7%** of the chip's math circuits sit idle (**0.3%** active in `lab01`).
- Saving per-word notes for long conversations fills chip memory faster than the model's own stored numbers (`lab02`).
- Splitting one model layer across separate servers stalls the chips because cables between servers move data much more slowly than wires inside one server (`lab03`).
- Training rules that ignore future user traffic pick models that are too large to serve cheaply across trillions of generated words (`lab04`, `lab12`).
- Teaching a model to reason with pass/fail tests stalls almost the entire cluster while waiting for the single longest answer to finish (`lab05`).
- Running long prompt reads and live reply writes on the same chip makes every active user wait whenever a long prompt arrives (`lab06`).
- An automated multi-step tool loop with 90% per-step reliability fails **87.8%** of the time across 20 unchecked steps (`lab07`).
- Relying on one built-in refusal rule fails **37.5%** of the time against encoded prompts, hidden document text, and tool misuse (`lab08`).

Every engineering fix across these five planes targets one or more of **six fundamental limits**:

1. **`waiting_or_movement`** — Time spent moving bytes across chip memory or network cables, or waiting at group barriers while math circuits sit idle.
2. **`boundary_constraint`** — Hard physical caps such as 80 GiB of chip memory, cable speed ceilings, or fixed hardware block sizes.
3. **`sample_support`** — Finite unique training text, shrinking returns from repeating the same text, or groups of attempts that all pass or all fail with zero contrast.
4. **`information`** — Useful working facts buried inside oversized raw logs, or slow progress along flat slopes of a training error surface.
5. **`feedback_or_delay`** — Small mistakes that multiply across unchecked steps, or tests that only return a score after a full multi-thousand-word answer finishes.
6. **`incentive_or_proxy_gap`** — A gap between a cheap surface check (a refusal reply, a noisy grader, or a local file hash) and true system safety or independent record custody.

---

## Start Here: What an AI System Actually Does (No Background Needed)

You do not need an AI or computer-hardware background to read this whitepaper. Every engineering bottleneck in the rest of this document grows directly out of five concrete physical facts:

1. **Text is cut into word pieces (tokens).** Before an AI model reads a question or writes a reply, software splits the text into short word pieces—whole short words or parts of longer words. Every piece is converted into an integer ID. A 128,000-word-piece conversation is roughly the length of a short book.
2. **Knowledge lives inside stored learned numbers (weights).** During training, the system adjusts billions of stored numbers called weights. Each weight controls how strongly one pattern of word pieces predicts the next word piece. A 70-billion-weight model holds 70 billion of these stored numbers.
3. **A graphics chip has fast math circuits and slower main memory.** An AI chip contains two distinct areas: fast math circuits that multiply and add numbers, and a large, slower main memory pool that stores the model's weights. Right next to the math circuits sits a tiny, very fast on-chip scratch memory. The math circuits can finish hundreds of math steps in the time main memory takes to send one byte of data.
4. **Reading a prompt is physically different from writing a reply.**
   - *Reading a prompt* processes all of the user's word pieces together in one large batch. Each weight loaded from main memory gets reused across hundreds or thousands of word pieces, keeping the fast math circuits busy.
   - *Writing a reply* produces one new word piece at a time. To pick each single word piece, the chip must load the model's weights from slower main memory again. For one user alone, each weight is used once and the math circuits sit mostly idle.
5. **Saving notes for long chats fills up chip memory.** To avoid re-reading an entire conversation from word one every time it writes a new word, the model saves a small summary of numbers for every earlier word piece. On long chats, these saved word notes grow linearly with conversation length and quickly consume more chip memory than the model's own weights.

### Plain Words → Engineering Terms Glossary

Throughout this whitepaper, plain everyday names appear first. Formal engineering terms appear only as anchored labels so you can connect the physical mechanism to industry papers and codebases:

| Plain Everyday Name | Formal Engineering Term | What It Physically Is |
| :--- | :--- | :--- |
| Word piece | Token | A short chunk of text (part of a word or a whole word) converted into a number. |
| Stored learned numbers | Weights / Parameters | The billions of numbers adjusted during training to predict the next word piece. |
| Large main chip memory | HBM / VRAM | High-capacity memory pool (such as 80 GiB) on a graphics chip; large but slower to read. |
| Fast on-chip scratch memory | SRAM | Tiny memory sitting right next to the math circuits; holds tens of megabytes at high speed. |
| Math steps per byte sent | Arithmetic intensity (FLOP/byte) | How many multiply-add steps the chip runs for each byte loaded from main memory. |
| Saved word notes | KV Cache | Per-word summary numbers stored in chip memory so the model avoids re-reading old text. |
| Reading a prompt | Prefill | Processing all input word pieces at once in a heavy math burst. |
| Writing a reply | Decode | Generating one new word piece at a time, limited by main memory speed. |
| Wait between reply words | Inter-token latency (ITL) | Milliseconds a user waits between one printed word piece and the next. |
| Specialist sub-models | Mixture-of-Experts (MoE) | Many small sub-networks inside a layer where each word uses only a few of them. |
| Splitting a layer across chips | Tensor Parallelism (TP) | Dividing one layer's matrix math across multiple chips and summing partial results every layer. |
| Splitting training tables across chips | FSDP / ZeRO | Slicing saved weights, update directions, and optimizer tables across many chips. |
| Stage-by-stage chip chain | Pipeline Parallelism (PP) | Placing consecutive layers on separate chips so batches flow from stage to stage. |
| 4-bit stored weights | W4A16 Quantization | Compressing stored weights to 4 bits (4× smaller than 16-bit) while keeping math at 16-bit. |
| Step-by-step practice attempt | Rollout | A complete candidate reasoning solution written by the model during practice. |
| Pass/fail test training | RLVR / GRPO | Training on automated tests (math or code) by comparing a group of attempts per question. |

### Master Map: 5 Planes, 12 Topics, 13 Verified Labs

| Plane | Plain Question | Topics Covered | Fundamental Limits | Pinned Labs |
| :--- | :--- | :--- | :--- | :--- |
| **Plane 1: Chip Memory & Block Math** | Why does a fast chip sit idle? | Math-to-memory speed ratio, main vs. scratch memory, block-by-block attention, block-aligned specialist batching | `waiting_or_movement` | `lab01`, `lab10` |
| **Plane 2A: Compact Notes & Specialist Models** | Why can a smaller model still fill chip memory? | Full vs. grouped vs. compressed saved word notes, mixed layers, specialist sub-models, bias-based load balancing | `boundary_constraint`, `waiting_or_movement` | `lab02`, `lab11` |
| **Plane 2B: Multi-Chip Splitting & Cables** | Why can more servers make training slower? | Dividing saved training tables across chips, splitting layers inside vs. across servers, stage-by-stage idle gaps | `waiting_or_movement`, `boundary_constraint` | `lab03` |
| **Plane 2C: Lifetime Cost, Data Limits & Updates** | Why do teams train smaller models for longer? | Training-only vs. lifetime compute, repeated text decay, 4-bit weights with multi-try checks, equalized matrix updates | `sample_support`, `information`, `boundary_constraint` | `lab04`, `lab09`, `lab12`, `lab13` |
| **Plane 3: Training Models to Reason Without Waiting** | Why is teaching a model to reason mostly waiting? | Long-tail answer lengths, decoupled practice workers, zero-contrast group waste, mid-difficulty question selection | `waiting_or_movement`, `feedback_or_delay`, `sample_support` | `lab05` |
| **Plane 4: Split Serving & Multi-Core Routing** | Why does one long prompt stall everyone else? | Prompt-reading vs. reply-writing clash, fast vs. slow cable note transfer, multi-core request routing | `waiting_or_movement`, `boundary_constraint` | `lab06` |
| **Plane 5A: Checked Tool Loops & Log Trimming** | Why does a 20-step job fail when each step is 90% right? | Compounding failure math ($p^T$), test-checked retries, structured state summaries, full retry cost tracking | `feedback_or_delay`, `information` | `lab07` |
| **Plane 5B: Layered Safety, Hardened Weights & Records** | Why is a refusal reply not enough for safety? | Four-layer runtime checks, fine-tuning resistant open weights, append-only external record custody | `incentive_or_proxy_gap`, `boundary_constraint` | `lab08` |

---

## Plane 1: Chip Memory Speed & Block-Level Math

*Covers: Math-to-memory speed ratio, main chip memory vs. fast on-chip scratch memory, block-by-block attention (`lab01`), and hardware-block word rounding (`lab10`).*

### Direct Plain-English Mechanism

A graphics chip has two distinct parts: fast math circuits that multiply numbers, and a larger, slower main memory pool (**HBM**) that holds the model's weights and working tables. Right next to the math circuits sits a tiny, very fast on-chip scratch memory (**SRAM**).

On an H100 chip, the math circuits can run **295.2** math steps in the time main memory takes to send one byte (`lab01`). This ratio—295.2 math steps per byte—is the chip's balance point (formally called the *roofline ridge point*). When a model writes one word for one user, the chip loads billions of weights from main memory just to use each weight once. Because main memory cannot deliver numbers fast enough, **99.7%** of the math circuits sit idle (**0.3%** active in `lab01`).

### Why This Is a Problem

1. **Single-user word writing wastes almost all math hardware.** Running one user's single word (batch size 1) through a `4096 × 4096` 16-bit weight table uses only **0.3%** of the chip's 989 trillion math steps per second (`lab01`).
2. **Basic attention writes huge temporary tables to main memory.** Comparing every word piece against every earlier word piece in a 32,768-word prompt creates a giant score table. Writing that temporary score table to main memory for just one attention head moves **2.0 GiB** of data (`lab01`).
3. **Uneven specialist batches waste math on empty zeros.** In sparse specialist models (**Mixture-of-Experts**, or MoE), each word goes to only a few small sub-models. Because hardware math circuits process fixed-size rectangular blocks (tiles), uneven word counts per specialist force the chip to pad partial blocks with zeros. That zero-padding wastes **43.3%** of grouped matrix math in `lab01` (and **9.86%** padded word pieces in `lab10`).

### Why It Is Hard

- **Faster math circuits do not fix slow memory delivery.** Doubling math speed without increasing main memory bandwidth raises the balance point above 295.2 math steps per byte. Small-batch jobs then sit idle an even larger share of the time.
- **Standard attention expects a full row before dividing.** Turning raw word-comparison scores into weights normally scans an entire row for its largest value and total sum. Straightforward code therefore writes the whole $N \times N$ score table to main memory first.
- **Fixed hardware blocks clash with uneven word routing.** Matrix math units execute fixed-size blocks. When 128 specialist sub-models receive different word counts on every step, basic grouping either runs half-empty blocks or pads them with useless zeros.

### Deep 5-Whys Chain

1. **Why 1:** Why does a chip capable of 989 trillion math steps per second run at **0.3%** use when writing one word for one user?
   *Because the math circuits finish multiplying each block of weights far faster than main memory (3.35 TB/s) can deliver the next block.*
2. **Why 2:** Why does so much data cross main memory?
   *Because single-word writing uses each fetched weight only once, basic 32,768-word attention writes a **2.0 GiB** temporary score table per head, and unaligned specialist grouping reads and multiplies zero-padded rows.*
3. **Why 3:** Why can the chip not keep the whole model and score table in its fast on-chip scratch memory?
   *Because fast on-chip scratch memory (SRAM) holds only tens of megabytes, while main memory (HBM) holds tens of gigabytes.*
4. **Why 4:** Why is main memory orders of magnitude slower than local math circuits?
   *Moving electrical signals across package wires and external memory banks takes far more time and energy per bit than switching transistors inside a local math unit.*
5. **Why 5 (Fundamental Limit):** **`waiting_or_movement`** — Physical byte-transport speed caps throughput whenever a job performs fewer than **295.2** math steps per byte loaded from main memory.

### Why the Solution Works

1. **Block-by-block fused attention (`FlashAttention`):** The chip loads small blocks of word data into fast on-chip scratch memory (SRAM). It updates a running maximum and running total one block at a time, and writes only the final result back to main memory. Because the giant intermediate score table never touches main memory, main memory traffic drops **28.6×** (`lab01`) while producing the exact same math result.
2. **Block-aligned word rounding and transfer overlap (`SonicMoE`):** Instead of padding uneven specialist batches with dead zeros, the router rounds each specialist's word count to match hardware block boundaries and loads the next block while multiplying the current one. This raises block use from **90.14% to 98.46%**, cuts saved intermediate activation memory by **45.0%** (`550.0 MB` per 1,000 word pieces in `lab10`), and reduces grouped matrix math by **1.77×** (`lab01`).

### Where It Breaks (Disproof Condition)

- **Large batches already fill the math circuits.** At a large batch of 1,024 words (`M >= 1024`), a `4096 × 4096` 16-bit matrix multiply already hits **100.0%** math use (`lab01`). Extra block-tiling code gives zero wall-clock speedup once memory is no longer the bottleneck.
- **Short prompts already fit on-chip.** When a prompt is short enough that its score table stays inside fast on-chip caches, fused block-by-block attention adds control overhead without cutting main memory trips.

### Pinned Lab Numbers (`lab01`, `lab10`)

- `lab01`: H100 balance point = **295.2** math steps per byte; 1-word batch math use = **0.3%** vs. 1,024-word batch = **100.0%**; 32k single-head basic score table = **2.0 GiB**; block-by-block attention main-memory traffic cut = **28.6×**; specialist zero-padding math waste = **43.3%**; block-aligned rounding math cut = **1.77×**.
- `lab10`: Useful routed word pieces = **16,384**; basic padded = **18,176** (**9.86%** waste) vs. block-rounded = **16,640**; block use rises **90.14% → 98.46%** (`1.092×` compute ratio); intermediate activation memory cut = **45.0%** (`550.0 MB` per 1,000 word pieces).

---

## Plane 2: Compact Memory, Multi-Chip Splitting & Lifetime Scaling

Plane 2 covers three linked engineering problems: how a model stores long conversations in limited chip memory (**2A**), how teams split training across dozens or thousands of chips (**2B**), and how teams balance training cost against trillions of future user replies (**2C**).

---

### Plane 2A: Compact Saved Word Notes & Specialist Models

*Covers: Standard vs. grouped vs. compressed saved word notes (MHA, GQA, MLA), mixed attention layers, sparse specialist memory vs. math, uneven routing delays, and bias-based load balancing (`lab02`, `lab11`).*

#### Direct Plain-English Mechanism

To avoid re-reading an entire conversation from word one every time it writes a new word, a language model saves per-word summary numbers (its **saved word notes**, or KV cache) in chip memory. In standard attention (**Multi-Head Attention**, MHA), the model stores separate full summary lists for every attention head at every layer for every single word.

In a sparse specialist model (**Mixture-of-Experts**, MoE), each layer holds many small sub-models, and a router picks only a few specialists for each word. Active math drops sharply, but every specialist's weights must still sit in chip memory so any word can use them on demand.

#### Why This Is a Problem

1. **Saved word notes fill chip memory faster than the model's own weights.** At 128,000 word pieces of context, standard saved notes need **240.0 GiB** for one single user (`lab02`). Inside a 40 GiB memory budget for saved notes, **0** concurrent 128,000-word users fit. Even at 32,000 word pieces in `lab11`, standard saved notes use **122.0 GiB** (`3,904.0 KB` per word piece).
2. **Specialist sub-models cut math but keep full weight memory and create uneven delays.** A model with 30 billion total weights and 3 billion active weights per word cuts active math **10.0×**, yet all **55.9 GiB** of weights still occupy chip memory (`lab02`). When routing sends too many words to one overloaded specialist, all other specialists wait for it, creating a **2.31×** slowdown (`lab02`).
3. **Penalty terms for specialist balance fight next-word prediction.** Adding an extra penalty to the training error to force equal word counts pulls weight updates away from language accuracy, leaving a **0.16** residual error in `lab11`.

#### Why It Is Hard

- **Sharing heads coarsely still hits memory caps.** Sharing summary lists across groups of heads (**Grouped-Query Attention**, GQA-8) cuts 128,000-word saved notes to **30.0 GiB** (`lab02`), which still fits only **1** user in 40 GiB.
- **Deleting old words breaks exact lookup.** Dropping early text saves memory only if the user never asks about facts from the start of the document.
- **Strong balancing penalties distort specialization.** Forcing uniform specialist counts through the main training error pushes words into the wrong sub-models.

#### Deep 5-Whys Chain

1. **Why 1:** Why can a chip with 40 GiB set aside for saved word notes serve **0** concurrent 128,000-word users under standard attention?
   *Because one 128,000-word session needs **240.0 GiB** of saved word notes—six times the available space (`lab02`).*
2. **Why 2:** Why are standard saved word notes so large?
   *Because standard attention writes separate full summary vectors for every head at every layer (`3,904.0 KB` per word piece in `lab11`), growing in direct proportion to conversation length.*
3. **Why 3:** Why does switching to sparse specialist sub-models not remove chip memory pressure?
   *Because specialist routing skips math on inactive sub-models, yet all **55.9 GiB** of total weights must remain loaded in chip memory for per-word routing.*
4. **Why 4:** Why does one crowded specialist slow down the whole layer?
   *Because parallel specialists wait at a shared barrier after each routing round, so the single busiest specialist sets the step time (**2.31×** slowdown).*
5. **Why 5 (Fundamental Limit):** **`boundary_constraint`** (fixed chip memory capacity) paired with **`waiting_or_movement`** (waiting behind overloaded specialists and reading large saved notes from main memory on every generated word).

#### Why the Solution Works

1. **Compressed shared notes (`MLA`) and mixed layers (`Hybrid Attention`):** Instead of saving separate summary vectors for every head, compressed attention (**Multi-Head Latent Attention**, MLA) packs each word piece into one small shared vector and rebuilds per-head values during matrix multiplication. In `lab02`, compressed notes shrink 128,000-word storage **28.4×** (`240.0 GiB → 8.44 GiB`, fitting **4** concurrent users in 40 GiB). In `lab11` (32,000-word setup), compressed notes achieve **56.89×** shrinkage (`122.0 GiB → 2.145 GiB`, `68.62 KB` per word piece). Mixing local-window and compressed layers (**Hybrid Attention**) drops 128,000-word saved notes to **3.05 GiB**, fitting **13** concurrent users in 40 GiB (`lab02`).
2. **Penalty-free bias balancing:** Instead of adding a competing penalty to the training error, the router adjusts a small per-specialist bias number based on recent word counts. Because the main language-modeling updates stay untouched, residual objective error drops from **0.16** to **3e-6** (`lab11`) while specialist loads stay even.

#### Where It Breaks (Disproof Condition)

- **Short conversations:** When prompts are only a few hundred word pieces long, static model weights dominate memory, so compression steps add work with almost no memory relief.
- **Sudden single-topic traffic spikes:** If a burst of live traffic routes 90% of words to one narrow topic, slow-moving routing biases lag behind the spike unless hard per-specialist capacity caps limit peak load.

#### Pinned Lab Numbers (`lab02`, `lab11`)

- `lab02`: 128,000-word saved notes: standard (MHA) = **240.0 GiB**, grouped (GQA-8) = **30.0 GiB**, compressed (MLA) = **8.44 GiB** (**28.4×** smaller), mixed-layer (Hybrid) = **3.05 GiB**; concurrent 128,000-word users in 40 GiB = **0 vs. 4 vs. 13**; 30B-total / 3B-active specialist model active math cut = **10.0×**, weight memory = **55.9 GiB**, uneven-routing slowdown = **2.31×**.
- `lab11`: 32,000-word saved notes: standard (MHA) = **122.0 GiB** (`3,904.0 KB`/word piece) vs. compressed (MLA) = **2.145 GiB** (`68.62 KB`/word piece, **56.89×** smaller); penalty-based balancing error = **0.16** vs. bias-only balancing = **3e-6**.

---

### Plane 2B: Splitting Work Across Chips & Cable Speed

*Covers: Static training table size, full-copy replication vs. dividing tables across chips (FSDP), splitting layers inside one server (NVLink) vs. across servers (InfiniBand), and stage-by-stage waiting gaps (`lab03`).*

#### Direct Plain-English Mechanism

Training a large model requires storing more than its weights. The system also stores update directions (gradients) and running-average tables (optimizer state) used to adjust each weight. Together, these static training tables for a 70-billion-weight model take **1,043.1 GiB** (`lab03`)—over 13 times more than one 80 GiB chip can hold.

To fit and train the model, engineers split the work across chips in three primary ways: dividing saved training tables across chips (**FSDP**), splitting individual layer matrices across chips (**Tensor Parallelism**), and placing consecutive layers on sequential stages (**Pipeline Parallelism**).

#### Why This Is a Problem

1. **Full copies overflow chip memory.** Placing a full copy on every chip requires **1,043.1 GiB per chip**, which cannot fit on an 80 GiB chip (`lab03`).
2. **Splitting one layer across separate servers stalls on cable speed.** When one layer is split across 8 chips, those chips must combine partial sums on every single layer. Inside one server over fast internal links (**NVLink**), that exchange takes **2.09 ms** against **7.17 ms** of layer math. Across separate servers over slower network cables (**InfiniBand**), the exact same exchange jumps to **18.79 ms**—a **2.62×** stall where chips wait more than twice as long as they compute (`lab03`).
3. **Sequential stages create startup and drain gaps.** Splitting a model into 8 sequential stages with only 8 small work chunks (microbatches) leaves chips idle **46.7%** of the time while the chain fills up and drains (`lab03`).

#### Why It Is Hard

- **Memory caps block simple copies, while cable speed blocks arbitrary layer splitting.** You cannot fit 1,043.1 GiB on one 80 GiB chip, yet splitting layers across cross-server cables makes communication slower than math.
- **Small training batches starve sequential stages.** If the total batch is small, you cannot divide it into enough chunks to keep all 8 stages busy at once.

#### Deep 5-Whys Chain

1. **Why 1:** Why does splitting one layer across 8 chips in separate servers make training slower instead of faster?
   *Because cross-server cable communication takes **18.79 ms** per layer while the layer's math takes only **7.17 ms** (**2.62×** stall ratio in `lab03`).*
2. **Why 2:** Why must layer splitting communicate on every single layer?
   *Because splitting a matrix multiply across chips yields partial sums that must be added across all chips before the next step can start.*
3. **Why 3:** Why can we not avoid splitting by keeping a full copy on every chip?
   *Because a 70-billion-weight model's static training tables take **1,043.1 GiB**, exceeding an 80 GiB chip by more than 13×.*
4. **Why 4:** Why are cables between servers much slower than wires inside one server?
   *Because optical cables and network switches between racks have fewer parallel lanes and higher signal delay than short direct copper traces inside one server box.*
5. **Why 5 (Fundamental Limit):** **`waiting_or_movement`** (cross-server cable speed and stage startup/drain stalls) paired with **`boundary_constraint`** (80 GiB per-chip memory cap).

#### Why the Solution Works

**Wire-matched splitting** matches each split method to the physical link speed that can carry it:

1. **Divide static training tables across 64 chips (`FSDP`):** Slicing the 1,043.1 GiB static state across 64 chips cuts static memory to **16.3 GiB per chip** (`lab03`), fitting inside 80 GiB with room left for working data while overlapping weight fetches with layer math.
2. **Keep layer splitting strictly inside one server:** Running 8-way layer splits only over fast internal links (NVLink) keeps per-layer communication at **2.09 ms**, well inside the **7.17 ms** math window.
3. **Feed more work chunks into sequential stages:** Raising small work chunks from 8 to 64 across 8 sequential stages shrinks the idle waiting gap from **46.7% down to 9.9%** (`lab03`).

#### Where It Breaks (Disproof Condition)

- **Tiny total batch sizes:** If a training run requires a small total batch so work chunks cannot reach 64, stage waiting gaps remain high (`>= 46.7%`) and weight fetches cannot hide behind math.
- **Degraded network links:** If a single cross-server cable slows down, group synchronization barriers stall every chip in that training group.

#### Pinned Lab Numbers (`lab03`)

- Static 70-billion-weight training tables = **1,043.1 GiB**; full copy per chip = **1,043.1 GiB** (overflows 80 GiB) vs. 64-chip sharded state (FSDP) = **16.3 GiB per chip** (fits 80 GiB).
- Layer math = **7.17 ms**; 8-chip layer split inside one server (NVLink) = **2.09 ms** vs. across servers (InfiniBand) = **18.79 ms** (**2.62×** stall ratio).
- 8-stage sequential idle gap: 8 work chunks = **46.7%** vs. 64 work chunks = **9.9%**.

---

### Plane 2C: Lifetime Compute Cost, Text Repetition & Matrix Updates

*Covers: Training-only sizing (`Chinchilla`) vs. lifetime serving sizing (`lab04`, `lab12`), repeated text decay (`lab04`), 4-bit stored weights (`W4A16`) with multi-try checking (`lab09`), and equalized matrix weight updates (`Muon`, `MARS-M` in `lab04`, `lab13`).*

#### Direct Plain-English Mechanism

Every AI model pays compute twice: once during training, and again on every single word served to users over its life. Training-only sizing rules (such as **Chinchilla**, which trains about 20 word pieces per weight) minimize training cost alone. When a model serves trillions of user words, every extra billion weights must be read from main chip memory on every generated word.

Training a smaller model on far more text lowers future serving cost, but runs into two mathematical limits: repeating the same text teaches less on each pass, and standard single-step-size weight updates move slowly when error slopes are steep in one direction and flat in another.

#### Why This Is a Problem

1. **Training-only sizing wastes lifetime compute.** To hit target error `2.05` in `lab04`, training-only sizing chooses a **10.0-billion-weight** model (`69.9` word pieces per weight). Over a 20-trillion-word serving lifetime, serving that 10-billion model burns **2.16×** more total compute than an over-trained **3.0-billion-weight** model (`1,560.2` word pieces per weight). In `lab12`, a training-balanced 70-billion model spends `5.880e+23` training math steps plus `2.800e+23` serving math steps (**32.26%** serving share). An over-trained 8-billion model (trained on 15 trillion word pieces) spends `7.200e+23` training steps plus `3.200e+22` serving steps (**4.26%** serving share) at nearly matched proxy error (`1.9485` vs. `1.9366`), saving **1.15×** total lifetime compute.
2. **Repeating text loses value.** Passing over 1 trillion unique word pieces for 8 full rounds produces only **6.59 trillion** effective word pieces (**0.82** efficiency in `lab04`).
3. **Single-step-size updates crawl on uneven error slopes.** When some weight directions curve sharply and others are flat, one global step size must stay tiny to avoid overshooting the steep directions. In `lab04`, standard scalar updates stall at **0.1492** error versus **0.0083** for equalized matrix updates. In `lab13`, noisy standard updates finish at **0.5494** error versus **0.5361** for variance-reduced matrix updates (**MARS-M**).
4. **16-bit weights starve interactive serving batches.** Serving 64 active users at once (`B = 64`), an H100 chip reading 16-bit weights (balance point **295.2**) uses only **21.7%** of its math circuits (`lab09`).

#### Why It Is Hard

- **Raising a single global step size causes instability.** Without equalizing curvature across matrix directions, larger steps overshoot steep slopes.
- **Duplicating training text adds no new facts.** Repeated passes reinforce memorization instead of new coverage.
- **Sampling multiple tries from a small model fails if the checker makes mistakes.** Generating 8 compact attempts beats one large-model attempt only when a reliable checker picks the right answer. Adding a modeled 35% checker-noise penalty drops the compact pass rate from **92.8%** down to **60.3%** (`lab09`)—below the **62.0%** single large-model baseline.

#### Deep 5-Whys Chain

1. **Why 1:** Why do engineering teams train 3-billion to 8-billion-weight models far past 20 word pieces per weight?
   *Because serving a smaller model across trillions of words loads far fewer weight bytes per word, saving **1.15×–2.16×** total lifetime compute (`lab04`, `lab12`).*
2. **Why 2:** Why can teams not over-train forever on the same text archive?
   *Because repeated passes lose marginal novelty (**6.59 trillion** effective word pieces from 8 trillion seen in `lab04`), and single-step-size updates stall along flat error directions.*
3. **Why 3:** Why does 4-bit weight compression (**W4A16**) pair directly with compact multi-try search?
   *Because cutting stored weight size 4× drops the H100 interactive balance batch 4× (**295.2 → 73.8** words), raising 64-user math use from **21.7% to 86.7%** (`lab09`) and making parallel attempts cheap to run.*
4. **Why 4:** Why can compact multi-try search still lose even when attempts are cheap?
   *Because picking the winner among 8 candidates requires an accurate checker; noisy checkers select wrong answers (**60.3%** pass proxy in `lab09`).*
5. **Why 5 (Fundamental Limit):** **`sample_support`** (finite unique text and candidate diversity), **`information`** (uneven curvature and update noise), and **`boundary_constraint`** (main-memory bandwidth cap on interactive batches).

#### Why the Solution Works

1. **Lifetime-aware over-training:** Spending extra upfront training math on a smaller model (3.0B in `lab04`; 8B trained on 15 trillion words in `lab12`) lowers the fixed weight-loading cost paid on every future user word, cutting total lifetime compute **2.16×** (`lab04`) and **1.15×** (`lab12`).
2. **Equalized and variance-reduced matrix updates (`Muon`, `MARS-M`):** Rescaling weight updates across all matrix directions prevents steep slopes from throttling flat slopes, cutting ill-conditioned error from **0.1492 → 0.0083** (`lab04`) and lowering noisy optimization error from **0.5494 → 0.5361** (`1.02×` ratio in `lab13`).
3. **4-bit stored weights plus checked compact multi-try search:** Cutting weight bytes 4× removes memory starvation at 64 active users (**21.7% → 86.7%** math use), letting 8 compact attempts reach a modeled **92.8%** pass rate versus **62.0%** for one large attempt (**12.9×** modeled cost-per-success advantage under clean verification in `lab09`).

#### Where It Breaks (Disproof Condition)

- **Low lifetime serving traffic:** If a model serves `<= 0.1 trillion` total words over its entire life (`lab04`), extra upfront training never pays back.
- **Noisy or missing checkers:** Under the `lab09` 35% checker-noise model, compact multi-try search drops to **60.3%**—worse than the **62.0%** single large-model baseline. All `lab09` scenario assumptions remain unverified until matched, permissioned held-out tests run.

#### Pinned Lab Numbers (`lab04`, `lab09`, `lab12`, `lab13`)

- `lab04`: Target error `2.05` → training-only 10.0B (`69.9` words/weight) vs. 20T-serving optimum 3.0B (`1,560.2` words/weight, **2.16×** lifetime compute cut); 8 passes on 1T unique = **6.59T** effective words (**0.82** efficiency); ill-conditioned error scalar **0.1492** vs. equalized **0.0083**.
- `lab12`: 70B training-balanced (`5.880e+23` train + `2.800e+23` serving, **32.26%** serving share, proxy error `1.9366`) vs. 8B trained on 15T (`7.200e+23` train + `3.200e+22` serving, **4.26%** serving share, proxy error `1.9485`) → **1.15×** total lifetime compute cut for 8B.
- `lab09`: H100 16-bit balance batch **295.2** → 4-bit weights **73.8**; 64-user math use **21.7% → 86.7%**; illustrative scenario: large single try **62.0%** vs. compact 8 tries **92.8%** (**12.9×** cost/success), falling to **60.3%** under 35% checker-noise proxy.
- `lab13`: Initial error `8.0` → noisy standard updates final error **0.5494** vs. MARS-M **0.5361** (`1.02×` ratio).

---

## Plane 3: Training Models to Reason Without Waiting

*Covers: Pass/fail test-based reasoning training (RLVR), long-tail answer lengths, waiting at group barriers vs. length-capped decoupled generation, group-compared training (GRPO) zero-contrast waste, mid-difficulty question selection, and off-peak chip leasing (`lab05`).*

### Direct Plain-English Mechanism

In **pass/fail test-based reasoning training** (formally *Reinforcement Learning with Verifiable Rewards*, or RLVR), a model writes multiple step-by-step practice answers (**rollouts**) for a math or coding question. An automated test checks each finished answer and gives a simple pass or fail score. In **group-compared training** (formally *Group Relative Policy Optimization*, or GRPO), the system writes a group of **8 tries** per question and scores each try relative to its group's average.

Because reasoning answers vary wildly in length, lockstep (synchronous) training holds a strict barrier: no chip starts the weight-update step until every single answer in the batch finishes.

### Why This Is a Problem

1. **One long answer freezes the entire cluster.** In `lab05`, the average practice answer finishes at **3,172.5 word pieces**, while the longest single answer (**straggler**) runs to **16,000 word pieces**. Waiting at a shared barrier leaves chips **80.2% idle**, and writing practice answers takes **99.2%** of total step wall-clock time (`lab05`).
2. **Questions that are too hard produce zero learning signal.** With 8 tries per question, a very hard question (5% pass rate, `p = 0.05`) causes all 8 tries to fail together **66.3%** of the time. When every try in a group gets the same score, there is zero contrast and the step produces **zero weight update** (`lab05`).

### Why It Is Hard

- **Making the weight-update math faster barely saves time.** Because writing practice answers takes **99.2%** of wall-clock time, cutting weight-update math in half saves less than 0.4% of step duration.
- **Pushing harder questions wastes practice compute.** When questions sit at a 5% pass rate, two-thirds of all sampled groups yield zero update.
- **Letting practice workers drift too far behind destabilizes learning.** If decoupled answer generators run too many steps behind the latest model weights, training updates on outdated answers become noisy and unstable.

### Deep 5-Whys Chain

1. **Why 1:** Why do chips sit **80.2% idle** during lockstep reasoning training?
   *Because every worker stops at a shared barrier waiting for the single **16,000-word-piece** straggler while average answers finish at **3,172.5 word pieces** (`lab05`).*
2. **Why 2:** Why do reasoning answers vary so much in length?
   *Because multi-step search, code writing, and backtracking create heavy-tailed lengths where looping or hard problems run 5×–10× longer than typical answers.*
3. **Why 3:** Why do very hard questions (5% pass rate) stall group-compared learning?
   *Because group updates depend on contrast between passing and failing tries inside a group; when all 8 tries fail (**66.3%** of groups), the contrast is zero.*
4. **Why 4:** Why can the system not grade each word immediately as it is written?
   *Because automated tests (unit tests, math solvers) only run after a complete candidate answer finishes.*
5. **Why 5 (Fundamental Limit):** **`waiting_or_movement`** (cluster barriers behind long-tail answers), **`feedback_or_delay`** (scoring only after full answers end), and **`sample_support`** (zero within-group pass/fail contrast at extreme difficulty).

### Why the Solution Works

1. **Length-capped and decoupled practice engines:** Capping extreme answer tails (at 4,000 word pieces in `lab05`) and separating answer-writing workers from weight-update workers removes the global barrier wait. Active chip use climbs to **55.3%**, delivering a **3.91×** step speedup (`lab05`).
2. **Mid-difficulty question selection:** Picking questions near a 45% pass rate (`p ≈ 0.45`) maximizes pass/fail contrast inside each 8-try group, cutting zero-update group waste from **66.3% down to 1.0%** (`lab05`).
3. **Preemptible off-peak chip leasing:** Running background practice workers on idle serving chips only when live user queues are empty (`services/orchestrator/` + `services/router-go/`) uses spare hardware without delaying user replies.

### Where It Breaks (Disproof Condition)

- **High weight staleness:** If decoupled answer writers lag too many updates behind the learner weights, outdated-policy bias destabilizes training.
- **Flawed or gameable tests:** If unit tests or math graders have loopholes, the model optimizes for passing the broken test instead of solving the task (`incentive_or_proxy_gap`).

### Pinned Lab Numbers (`lab05`)

- Mean practice answer length = **3,172.5 word pieces**; max straggler = **16,000 word pieces**.
- Lockstep chip idle share = **80.2%**; answer-writing share of step wall-clock time = **99.2%**.
- Length-capped (4,000 word pieces) / decoupled chip use = **55.3%**; step speedup = **3.91×**.
- Group-compared (8 tries) zero-update group waste: at 5% pass rate (`p = 0.05`) = **66.3%** vs. at 45% pass rate (`p = 0.45`) = **1.0%**.

---

## Plane 4: Split Prompt-Reading & Reply-Writing Serving + Multi-Core Routing

*Covers: Prompt-reading (prefill) vs. reply-writing (decode) clash, fast direct-memory cable (400G RDMA) vs. slow cable (10G Ethernet) saved-note transfer, shared-prefix routing, multi-core Go request routing vs. single-core Python lock (GIL), live practice preemption, and shadow copies (`lab06`, `services/router-go/`).*

### Direct Plain-English Mechanism

Serving a language model involves two physically opposite jobs:

- **Prompt reading (prefill):** Processing all words of a new user prompt at once. This fills the chip's math circuits in one heavy burst (for example, 320 ms for a long prompt).
- **Reply writing (decode):** Generating one new word at a time for each active user. This is limited by main memory speed and must repeat every few milliseconds so text streams smoothly.

Before any request reaches a graphics chip, a CPU **request router** parses connections, looks up shared prompt prefixes, tracks streaming timing, and assigns requests to chips.

### Why This Is a Problem

1. **Sharing one chip between both jobs causes streaming freezes.** When a 320 ms prompt-reading burst runs on the same chip as live reply writing, active users' slowest 1% wait between reply words (**p99 inter-token latency**) spikes from **18.0 ms to 338.0 ms** (`lab06`).
2. **Splitting chips fails over slow network cables.** Moving a 16,000-word saved-note block (**4.03 GB**) from a prompt-reading server to a reply-writing server over standard **10G Ethernet** takes **3,221.2 ms**—more than 10× slower than recomputing the 320 ms prompt locally (`lab06`).
3. **A single-core Python router starves fast graphics chips.** Python's single-core interpreter lock (**GIL**) forces concurrent request handling onto one CPU core, leaving **62.5%** of downstream graphics-chip capacity starved (`lab06`).

### Why It Is Hard

- **Adding more shared chips does not remove freezes.** As long as each chip mixes long prompt reads with active reply writes, whichever users share a chip with a long prompt still hit 338.0 ms delays.
- **Splitting pools blindly over slow cables hurts latency.** If sending the 4.03 GB saved-note block across the wire takes longer than computing it locally, splitting adds seconds of delay.
- **Faster chip math cannot bypass a blocked CPU router.** High-concurrency live streaming, shared-prefix lookups, tracing, and shadow copies quickly saturate a single-core router.

### Deep 5-Whys Chain

1. **Why 1:** Why does one user's long prompt spike other users' slowest 1% wait between reply words from **18.0 ms to 338.0 ms**?
   *Because prompt reading and reply writing share one chip execution queue, so a 320 ms prompt burst blocks every reply step behind it (`lab06`).*
2. **Why 2:** Why do prompt reading and reply writing clash on one chip?
   *Because prompt reading fills all math circuits with thousands of words at once, while reply writing runs one word at a time and needs steady millisecond scheduling.*
3. **Why 3:** Why does splitting them onto separate servers fail over 10G Ethernet?
   *Because sending the **4.03 GB** saved-note block across a 10G cable takes **3,221.2 ms**, which is 10× slower than the 320 ms prompt read itself.*
4. **Why 4:** Why do fast graphics chips still sit **62.5% starved** behind a Python router?
   *Because Python's single-core lock (GIL) serializes concurrent network parsing, prefix lookups, and scheduling onto one CPU core.*
5. **Why 5 (Fundamental Limit):** **`waiting_or_movement`** (head-of-line queuing, network byte transfer, and single-core CPU lock contention) and **`boundary_constraint`** (cable speed ceiling: 400G direct-memory link vs. 10G Ethernet).

### Why the Solution Works

1. **Cable-aware split serving (Prefill-Decode disaggregation):** Over a fast direct-memory link (**400G RDMA**), sending the 4.03 GB saved-note block takes **80.5 ms**—well under the 320 ms prompt read. Dedicated reply-writing chips hold the slowest 1% wait between reply words at **18.0 ms**, an **18.8×** reduction (`lab06`). When live measurements detect a slow cable (`note transfer time > prompt read time`), the router automatically falls back to shared mode.
2. **Multi-core Go request router (`services/router-go/`):** Moving routing out of single-core Python into concurrent Go removes lock serialization, delivering **2.43×** throughput over single-core routing in `lab06` (and >97k–100k local mock routes/sec under `go test -race`). It handles shared-prefix routing, instant preemption of off-peak practice leases, request tracing, live streaming timing, and non-blocking shadow copies.

### Where It Breaks (Disproof Condition)

- **Slow network links:** Whenever saved-note transfer time exceeds prompt-read time (such as 10G Ethernet at **3,221.2 ms** vs. 320 ms prompt read), splitting makes latency worse and must collapse back to shared mode.
- **Very short prompts:** When prompts take under 1 ms to read, network handoff overhead costs more than any queuing delay it avoids.

### Pinned Lab Numbers (`lab06`)

- Shared-chip slowest 1% word wait (p99) = **338.0 ms** vs. Split-pool wait = **18.0 ms** (**18.8×** cut).
- 16,000-word saved-note block = **4.03 GB**; transfer over fast direct-memory link (400G RDMA) = **80.5 ms** (faster than 320 ms prompt read) vs. slow cable (10G Ethernet) = **3,221.2 ms** (breaks split serving).
- Single-core Python router chip starvation = **62.5%**; multi-core Go router throughput gain = **2.43×**.

---

## Plane 5: Checked Tool Loops, Log Trimming & Layered Safety

Plane 5 governs what happens when a model runs inside a multi-step software loop (**5A**) and faces hostile inputs, untrusted documents, external tools, and open-weight fine-tuning (**5B**).

---

### Plane 5A: Step-Checked Tool Loops & Structured Log Trimming

*Covers: Compounding error math ($p^T$), test-checked retry loops, structured state summaries, full retry-attributed cost tracking with 95% confidence bounds, and automatic rollback triggers (`lab07`, `app/backend/shadow_evaluator.py`).*

#### Direct Plain-English Mechanism

An automated agent finishes a multi-step job by calling tools (reading files, editing code, running commands) across many turns. Without a check after each step, every turn depends on the unverified output of the previous turn. If the chance of getting one step right is **90%** (`0.90`), the chance of finishing **20** independent steps without a single mistake is $0.90^{20} = 12.2\%$ (`lab07`).

At the same time, appending every full tool log to the conversation prompt makes prompt length grow quadratically across turns, burning word budget and burying the facts needed for the next action.

#### Why This Is a Problem

1. **Small per-step errors compound into near-certain job failure.** At **90%** per-step reliability, a 20-step unchecked loop fails **87.8%** of the time (**12.2%** success in `lab07`).
2. **Replaying raw tool logs explodes word volume.** Keeping uncompacted logs across 20 turns consumes **325,000 prompt word pieces** per run (`lab07`).
3. **Hiding failed retries misstates real cost.** Dashboards that count only the winning attempt hide the compute spent on failed retries and blocked tool calls.

#### Why It Is Hard

- **Small base-model gains cannot beat exponential decay.** Raising single-step reliability from 90% to 95% still leaves a 20-step unchecked loop failing 64.2% of the time ($0.95^{20} = 35.8\%$).
- **Cutting off old turns blindly deletes key requirements.** Dropping the earliest messages saves words but erases the user's goal, file paths, and constraints.
- **Unchecked retries waste budget.** Retrying without an objective pass/fail test or a spending cap burns words without proving progress.

#### Deep 5-Whys Chain

1. **Why 1:** Why does a 90%-reliable model fail **87.8%** of 20-step tool jobs?
   *Because without step-level checks, all 20 steps must succeed in sequence ($0.90^{20} = 12.2\%$ in `lab07`).*
2. **Why 2:** Why does one early mistake ruin the entire run?
   *Because later turns build on the corrupted output of the broken step, spreading the error forward.*
3. **Why 3:** Why do raw tool logs burn **325,000 prompt word pieces** over 20 turns?
   *Because resending every previous terminal dump and file listing on every turn makes total prompt length grow with the square of the turn count.*
4. **Why 4:** Why do oversized raw logs also lower step reliability?
   *Because stale error dumps and boilerplate crowd out the compact working state needed for the next tool call.*
5. **Why 5 (Fundamental Limit):** **`feedback_or_delay`** (missing or late error checks allowing mistakes to multiply) and **`information`** (useful working state buried inside bloated raw history).

#### Why the Solution Works

1. **Test-checked local retry loops:** Checking each step with an objective test (unit test, linter, schema check) catches mistakes before they spread, lifting 20-step task success **7.24×** (**12.2% → 88.0%** in `lab07`).
2. **Structured state summaries (context compaction):** Replacing raw tool dumps with a compact, structured state summary cuts 20-step prompt word count **6.5×** (**325,000 → 50,000 word pieces**). Combined, step checks plus log trimming cut total prompt cost per verified success by **40.9×** (`lab07`).
3. **Full retry-attributed tracking and reversible rollback triggers (`app/backend/shadow_evaluator.py`):** Counting every retry and safety-blocked call, reporting 95% Wilson confidence bounds, and triggering automatic rollback recommendations when latency, cost multiplier, block rate, or error limits trip prevents silent regressions.

#### Where It Breaks (Disproof Condition)

- **Single-step tasks (`T = 1`):** Log trimming and multi-step retry loops add overhead with zero compounding-error benefit.
- **Tasks without objective tests:** When no automated checker can verify intermediate progress, retry loops cannot reliably separate fixes from drift.

#### Pinned Lab Numbers (`lab07`)

- Steps = **20**; per-step reliability = **0.90**.
- Unchecked open-loop success = **12.2%** vs. Test-checked loop success = **88.0%** (**7.24×** gain).
- Raw 20-step prompt volume = **325,000 word pieces** vs. Trimmed summary = **50,000** (**6.5×** cut).
- Combined cost-per-verified-success reduction = **40.9×**.

---

### Plane 5B: Layered Safety Checks, Hardened Weights & Independent Records

*Covers: Single-layer refusal bypass rates, four-layer runtime safety checks (`services/guardrails/`), open-weight fine-tuning safeguard collapse vs. tamper-resistant weights (TAR), and external write-once record custody (`lab08`, `services/audit_retention/custody_adapters.py`).*

#### Direct Plain-English Mechanism

A hosted language model reads trusted system rules, untrusted user text, and untrusted retrieved documents inside the exact same word stream. Standard safety training teaches the model to output a refusal phrase when it recognizes a harmful request. Because that refusal runs inside the same word predictor—with no separate permission boundary—encoding tricks, hidden document instructions (indirect document injection), and tool-argument manipulation bypass it.

When model weights are released openly, anyone with the files can run a short fine-tuning job that updates the weights and erases standard refusal behavior. Separately, storing audit hashes only on the same local server proves nothing if an actor with server write access alters or rolls back both the logs and their hashes.

#### Why This Is a Problem

1. **Single-layer refusal fails often.** Across four synthetic attack probes (direct jailbreak, encoding tricks, hidden document text, and tool misuse), built-in refusal alone suffers a **37.5%** average bypass rate (`lab08`).
2. **Standard open-weight refusal collapses quickly under fine-tuning.** Standard preference-tuned (**RLHF**) refusal drops to **3.6%** survival after just **50 fine-tuning steps** (`lab08`).
3. **Local hashes do not prove independent record custody.** Self-signed hashes in a local database cannot stop silent deletion or rollback by a compromised host.

#### Why It Is Hard

- **Stricter refusal wording does not create a security boundary.** A word predictor cannot reliably separate trusted system rules from untrusted retrieved text in the same input window, nor can it enforce least-privilege tool permissions by itself.
- **Hardening open weights reduces normal task accuracy.** Training weights to resist adversarial fine-tuning carries a **10.6%** normal-task accuracy cost (`lab08`) and still offers no mathematical guarantee against unrestricted retraining.

#### Deep 5-Whys Chain

1. **Why 1:** Why does a refusal-trained model still suffer a **37.5%** average bypass rate?
   *Because refusal runs inside the same word predictor that reads untrusted text and retrieved files, with no separate layer enforcing tool permissions (`lab08`).*
2. **Why 2:** Why does hidden text inside retrieved documents hijack the model?
   *Because attention processes untrusted document words and trusted system-rule words inside the same shared window.*
3. **Why 3:** Why do open-weight refusals collapse to **3.6%** survival after 50 fine-tuning steps?
   *Because standard preference tuning suppresses harmful outputs on the surface without removing the underlying capability weights, so a few update steps undo the suppression.*
4. **Why 4:** Why are local database audit hashes insufficient for safety records?
   *Because any actor with write access to the local server can overwrite or roll back both the log rows and their self-signed hashes.*
5. **Why 5 (Fundamental Limit):** **`incentive_or_proxy_gap`** (surface refusal replies and local self-signed hashes diverge from true adversarial resilience and independent custody) and **`boundary_constraint`** (loss of runtime control once weight files leave hosted servers).

#### Why the Solution Works

1. **Four-layer runtime safety checks (`services/guardrails/`):** Stacking four independent checks—input jailbreak screening, encoding normalization, retrieved-document quarantine, and strict least-privilege tool allowlists—cuts hosted bypass **20.6×**, from **37.5% down to 1.8%** (`lab08`).
2. **Tamper-resistant open weights (`TAR`):** Training weights specifically to resist gradient-based unlearning holds **64.1%** safeguard survival at **200 fine-tuning steps** (compared with **3.6%** at 50 steps for standard tuning), at an explicit **10.6%** normal-task accuracy cost (`lab08`).
3. **Independent write-once record custody (`WORM` storage and `KMS` key signing in `services/audit_retention/custody_adapters.py`):** Publishing create-only checkpoints to externally managed Write-Once-Read-Many storage signed by an independent Key Management Service separates operational servers from audit custody.

#### Where It Breaks (Disproof Condition)

- **Full open-weight retraining:** Even with tamper-resistant weights (**64.1%** survival at 200 steps), no weight-level method provides an absolute guarantee against well-resourced retraining.
- **Unprovisioned external custody:** Until real owner-provisioned write-once storage buckets, independent signing keys, and enterprise identities exist outside this repository, `external_durability_verified` and `anti_rollback_verified` must stay `false`.

#### Pinned Lab Numbers (`lab08`)

- Hosted base refusal average bypass = **37.5%** vs. 4-layer runtime safety checks = **1.8%** (**20.6×** risk cut).
- Open-weight standard tuning (RLHF) survival at 50 fine-tuning steps = **3.6%** vs. tamper-resistant (TAR) survival at 200 fine-tuning steps = **64.1%** (at **10.6%** normal-task accuracy cost).

---

## Common Claims vs. First-Principles Reality Board

| Plane | Common Industry Claim | First-Principles Reality (Pinned Labs) | Engineering Rule |
| :--- | :--- | :--- | :--- |
| **Plane 1** | "Chips with near-1,000 trillion math steps per second make reply writing instant." | Writing one word for one user in 16-bit sits far below the **295.2 math steps per byte** balance point at **0.3%** active use (`lab01`). | Measure math-per-byte first; cut main memory trips (block attention, 4-bit weights, aligned specialists) before chasing peak math specs. |
| **Plane 2A** | "Sparse specialist models cut active weights 10×, so they fit small chips." | A 30B-total / 3B-active specialist model cuts active math **10.0×**, yet all **55.9 GiB** of weights stay in chip memory and uneven routing causes **2.31×** slowdowns (`lab02`). | Budget chip memory for *all* weights plus saved word notes; compress notes (`240 → 8.44 / 3.05 GiB`) and balance specialists with bias updates (`lab11`). |
| **Plane 2B** | "Split every layer across every server in the cluster." | 8-chip layer splits across servers take **18.79 ms** against **7.17 ms** math (**2.62×** stall), whereas links inside one server take **2.09 ms** (`lab03`). | Keep layer splits inside one server; divide training tables across servers (**16.3 GiB/chip**); feed 64 work chunks into 8 stages (**9.9%** idle gap). |
| **Plane 2C** | "20 words per weight is always the right training recipe." | Over a 20-trillion-word serving life, smaller models trained on more text cut total lifetime compute **2.16×** (`lab04`) and **1.15×** (`lab12`). | Size models for total lifetime compute (training plus serving), unless lifetime serving volume stays `<= 0.1 trillion` words. |
| **Plane 3** | "Harder reasoning questions always train stronger models." | Lockstep training leaves chips **80.2%** idle waiting for 16,000-word answers, and 5%-pass questions waste **66.3%** of 8-try groups (`lab05`). | Cap or decouple practice answers (**3.91×** speedup) and schedule mid-difficulty questions near a 45% pass rate (**1.0%** waste). |
| **Plane 4** | "Always split prompt reading and reply writing everywhere." | Splitting cuts slowest 1% word wait **18.8×** over fast 400G links (**80.5 ms** note transfer), yet breaks over slow 10G cables (**3,221.2 ms**); single-core Python routers starve **62.5%** of chips (`lab06`). | Split only when note transfer time is shorter than prompt-read time; auto-collapse on slow cables; route in multi-core Go (`services/router-go/`). |
| **Plane 5** | "Built-in refusals, raw logs, and local hashes are production-ready." | Unchecked 20-step tool loops fail **87.8%** of the time (`lab07`), base refusal has **37.5%** bypass (`lab08`), and local hashes cannot prove independent custody. | Combine test-checked retries with log trimming (**40.9×** cost/success cut), 4-layer safety checks (**20.6×** bypass cut), and independent write-once custody. |

---

## Honest Trust Boundaries & Governance

Disciplined systems engineering separates **deterministic first-principles math models** from **live production proof**. This repository enforces that boundary explicitly:

- **Meaning Review Gate:** All 12 concept packets in `mml/` remain `review_status: "draft_awaiting_meaning_review"` with **`claims_allowed: false`** until a human completes Meaning Review (`Accept / Revise / Reject`).
- **Zero-GPU Model Scope:** All numbers from `lab01`–`lab13` are fixed-input deterministic Zero-GPU calculations pinned in `data/exports/lab-verification-results.json`. They verify causal mechanics and crossover points; they are **not** live multi-server cluster runs. In particular, `lab09` separates vendor-pinned H100 SXM specs (`3.35 TB/s`, derived `989 TFLOP/s` dense 16-bit) from illustrative scenario assumptions (`62%` / `28%` success, `0.035` cost ratio, `35%` checker noise) that require matched, permissioned held-out calibration.
- **External & Production Authorization Gates:** Every external gate remains strictly **`false`** until independently reviewable external owner evidence exists:
  - `claims_allowed: false`
  - `production_authorized: false`
  - `data_rights_authorized: false`
  - `held_out_execution_authorized: false`
  - `external_durability_verified: false`
  - `anti_rollback_verified: false`

---

*Prepared for `berkeley-ee290-scalable-ai-concepts-research` — Signal-Desk First-Principles Edition.*
