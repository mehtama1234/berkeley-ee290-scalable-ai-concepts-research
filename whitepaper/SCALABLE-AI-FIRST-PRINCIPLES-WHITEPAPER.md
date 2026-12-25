# Fast Math Circuits Outran Memory, Cables, Step Checks, and Safety

> **Document Scope & Trust Boundary:** Every number in this 5-Whys whitepaper comes from verified local files in `berkeley-ee290-scalable-ai-concepts-research`. Sources include `research/SOTA-LANDSCAPE-AND-PROBLEM-SOLUTION-ATLAS.md`, `data/exports/lab-verification-results.json`, `labs/lab01`–`lab13`, `research/deep-surveys/`, and `mml/`. All 12 concept packets remain `draft_awaiting_meaning_review` (`claims_allowed: false`). All lab numbers are fixed-input Zero-GPU math models, not live multi-server cluster runs. All external governance gates (`data_rights_authorized`, `held_out_execution_authorized`, `external_durability_verified`, `anti_rollback_verified`, and `production_authorized`) remain `false`.

---

## One Physical Imbalance Drives Every Bottleneck Across All Five Planes

Large AI systems often appear to be a tangle of unrelated technical labels. Strip away the labels, and one physical fact drives all five layers:

**Fast math circuits on modern chips outran memory speed, network cables, step-by-step error checks, and single-layer safety filters.**

Here is what happens physically at every layer:

- A graphics chip multiplies numbers hundreds of times faster than its main memory sends them. When a model writes one word for one user, **99.7%** of math circuits sit idle (**0.3%** active in `lab01`).
- Saving per-word notes for long conversations fills chip memory faster than the model's own stored numbers (`lab02`).
- Splitting one model layer across separate servers stalls the chips. Cables between servers move data much more slowly than wires inside one server (`lab03`).
- Training rules that ignore future user traffic pick oversized models. Those large models cost too much to serve across trillions of generated words (`lab04`, `lab12`).
- Teaching a model to reason with pass/fail tests stalls almost the entire cluster. Every chip waits for the single longest answer to finish (`lab05`).
- Running long prompt reads and live reply writes on one chip freezes streaming. Every active user waits whenever a long prompt arrives (`lab06`).
- An automated multi-step tool loop with 90% per-step reliability fails **87.8%** of the time across 20 unchecked steps (`lab07`).
- Relying on one built-in refusal rule fails **37.5%** of the time against encoded prompts, hidden document text, and tool misuse (`lab08`).

Every engineering fix across these five planes targets one or more of **six fundamental limits**:

1. **`waiting_or_movement`** — Time spent moving bytes across chip memory or network cables. It also covers waiting at group barriers while math circuits sit idle.
2. **`boundary_constraint`** — Hard physical caps such as 80 GiB of chip memory, cable speed ceilings, or fixed hardware block sizes.
3. **`sample_support`** — Finite unique training text and shrinking returns from repeated text. It also covers groups of attempts that all pass or all fail with zero contrast.
4. **`information`** — Useful working facts buried inside oversized raw logs, or slow progress along flat slopes of a training error surface.
5. **`feedback_or_delay`** — Small mistakes that multiply across unchecked steps. It also covers tests that return a score only after a full multi-thousand-word answer finishes.
6. **`incentive_or_proxy_gap`** — A gap between a cheap surface check and true system safety. Examples include a refusal reply, a noisy grader, or a local file hash.

---

## Five Physical Facts Explain Every Slowdown in Modern AI

You do not need an AI or computer-hardware background to read this whitepaper. Every bottleneck in this document grows out of five concrete physical facts:

1. **Text is cut into word pieces (tokens).** Before an AI model reads or writes text, software splits it into short word pieces. Each piece is a whole short word or part of a longer word. Software converts each piece into an integer ID. A 128,000-word-piece conversation is roughly the length of a short book.
2. **Knowledge lives inside stored learned numbers (weights).** During training, the system adjusts billions of stored numbers called weights. Each weight controls how strongly one word-piece pattern predicts the next word piece. A 70-billion-weight model holds 70 billion stored numbers.
3. **A graphics chip has fast math circuits and slower main memory.** An AI chip has two main areas. Fast math circuits multiply and add numbers, while a large slower main memory pool stores weights. Right next to the math circuits sits a tiny, very fast on-chip scratch memory. The math circuits finish hundreds of math steps while main memory sends one byte.
4. **Reading a prompt is physically different from writing a reply.**
   - *Reading a prompt* processes all user word pieces together in one large batch. Each loaded weight is reused across hundreds or thousands of word pieces. That reuse keeps the fast math circuits busy.
   - *Writing a reply* produces one new word piece at a time. To pick each word piece, the chip reloads the weights from slower main memory. For one user alone, each weight is used once and math circuits sit mostly idle.
5. **Saving notes for long chats fills up chip memory.** A model must avoid re-reading a full conversation from word one on every new word. Instead, it saves a small summary of numbers for every earlier word piece. On long chats, these saved word notes grow linearly with chat length. They quickly consume more chip memory than the model's own weights.

### Plain Everyday Mechanisms Mapped to Formal Engineering Terms

Throughout this whitepaper, plain everyday names appear first. Formal engineering terms appear as anchored labels to link each physical mechanism to industry papers and codebases:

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

### Twelve Verified Bottlenecks Mapped Across Five Planes and Six Physical Limits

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

## Fast AI Chips Spend Most of Their Time Waiting on Memory, Not Doing Math

*Plane 1 covers math-to-memory speed ratios, main vs. scratch memory, block-by-block attention (`lab01`), and hardware-block word rounding (`lab10`).*

### Main Memory Delivers Bytes Far Too Slowly to Feed Modern Math Circuits

A graphics chip has two distinct parts: fast math circuits and a larger, slower main memory pool (**HBM**). Main memory holds the model's weights and working tables. Right next to the math circuits sits a tiny, very fast on-chip scratch memory (**SRAM**).

On an H100 chip, math circuits run **295.2** math steps while main memory sends one byte (`lab01`). This ratio—295.2 math steps per byte—is the chip's balance point (formally the *roofline ridge point*). When a model writes one word for one user, the chip loads billions of weights just to use each once. Because main memory sends numbers too slowly, **99.7%** of math circuits sit idle (**0.3%** active in `lab01`).

### Single-User Replies, Score Tables, and Uneven Padding Waste Paid Silicon

1. **Single-user writing wastes math hardware.** Running one word (batch 1) on a `4096 × 4096` 16-bit table uses **0.3%** of 989 trillion math steps/s (`lab01`).
2. **Basic attention writes huge temporary tables to main memory.** Comparing every word piece against every earlier piece in a 32,768-word prompt creates a giant score table. Writing that temporary table for just one attention head moves **2.0 GiB** of data (`lab01`).
3. **Uneven specialist batches waste math on empty zeros.** In sparse specialist models (**Mixture-of-Experts**, or MoE), each word goes to only a few small sub-models. Hardware math circuits process fixed-size rectangular blocks (tiles). Uneven word counts per specialist force the chip to pad partial blocks with zeros. That zero-padding wastes **43.3%** of grouped matrix math in `lab01` (**9.86%** padded word pieces in `lab10`).

### Faster Math Alone Worsens Memory Starvation and Hardware Block Mismatch

- **Faster math circuits do not fix slow memory delivery.** Doubling math speed without faster main memory raises the balance point above 295.2 math steps per byte. Small-batch jobs then sit idle an even larger share of the time.
- **Standard attention expects a full row before dividing.** Turning raw word scores into weights normally scans a full row for its max value and sum. Straightforward code therefore writes the whole $N \times N$ score table to main memory first.
- **Fixed hardware blocks clash with uneven word routing.** Matrix math units execute fixed-size blocks. When 128 specialist sub-models get different word counts per step, basic grouping runs half-empty blocks or pads them with zeros.

### 5-Whys Chain: Byte-Transport Speed Caps Small-Batch Compute

1. **Why 1:** Why does a chip rated at 989 trillion math steps per second run at **0.3%** use for one user?
   *Because math circuits multiply each weight block far faster than main memory (3.35 TB/s) delivers the next block.*
2. **Why 2:** Why does so much data cross main memory?
   *Single-word writing uses each weight once. Basic 32,768-word attention writes a **2.0 GiB** score table per head, and unaligned specialist grouping multiplies zero-padded rows.*
3. **Why 3:** Why can the chip not keep the model and score table in fast on-chip scratch memory?
   *Because fast on-chip scratch memory (SRAM) holds only tens of megabytes, while main memory (HBM) holds tens of gigabytes.*
4. **Why 4:** Why is main memory orders of magnitude slower than local math circuits?
   *Moving electrical signals across package wires and external memory banks takes far more time and energy per bit than local transistor switching.*
5. **Why 5 (Fundamental Limit):** **`waiting_or_movement`** — Physical byte-transport speed caps throughput whenever a job runs fewer than **295.2** math steps per byte loaded.

### Keeping Work Inside Fast On-Chip Scratch Memory Ends Slow Main-Memory Trips

1. **Block-by-block fused attention (`FlashAttention`):** The chip loads small word blocks into fast on-chip scratch memory (SRAM). It updates a running maximum and running total one block at a time. Only the final result goes back to main memory. The giant intermediate score table never touches main memory. Avoiding those repeated round trips eliminates the memory-wire bottleneck (`lab01`) while producing the exact same math result.
2. **Block-aligned word rounding and transfer overlap (`SonicMoE`):** Instead of padding uneven batches with dead zeros, the router rounds each specialist's word count to hardware block boundaries. It also loads the next block while multiplying the current one. Block use rises from **90.14% to 98.46%**. Saved intermediate activation memory drops **45.0%** (`550.0 MB` per 1,000 word pieces in `lab10`). Grouped matrix math also stops burning cycles on empty zero-padded rows (`lab01`).

### Disproof Condition: Block Tiling Yields Zero Gain When Batches Already Fill Math Circuits

- **Large batches already fill the math circuits.** At a batch of 1,024 words (`M >= 1024`), a `4096 × 4096` 16-bit multiply hits **100.0%** math use (`lab01`). Extra block-tiling gives zero speedup once memory is no longer the bottleneck.
- **Short prompts already fit on-chip.** When a prompt's score table fits inside fast on-chip caches, block-by-block attention adds control overhead without cutting main memory trips.

### Pinned Lab Mechanics (`lab01`, `lab10`)

- `lab01`: H100 math circuits outrun main memory at **295.2** math steps per byte. A 1-word batch uses **0.3%** of peak math versus **100.0%** at 1,024 words. A 32k single-head basic score table writes **2.0 GiB** to main memory. Block-by-block attention keeps workblocks inside on-chip SRAM to avoid repeated round trips, and block-aligned rounding stops grouped math from multiplying dead zero-padded rows.
- `lab10`: Useful routed word pieces = **16,384**. Basic padding reaches **18,176** (**9.86%** waste) vs. **16,640** block-rounded. Block use rises **90.14% → 98.46%**. Intermediate activation memory drops **45.0%** (`550.0 MB` per 1,000 word pieces).

---

## Long Chats Exhaust Memory Before Compute — Shrinking Notes and Smaller Models Fix Both

Plane 2 covers three linked engineering problems. It examines how a model stores long chats in chip memory (**2A**), splits training across chips (**2B**), and balances training against serving (**2C**).

---

### Why Long Conversations Fill Chip Memory Before Model Weights Do

*Plane 2A covers standard, grouped, and compressed saved notes (MHA, GQA, MLA), mixed layers, specialist memory vs. math, and bias-based balancing (`lab02`, `lab11`).*

#### Per-Word Chat Notes and Full Specialist Weights Compete for Fixed Chip Memory

A language model avoids re-reading a full conversation from word one on every new word. Instead, it saves per-word summary numbers (**saved word notes**, or KV cache) in chip memory. In standard attention (**Multi-Head Attention**, MHA), the model stores separate full summary lists for every head, layer, and word.

In a sparse specialist model (**Mixture-of-Experts**, MoE), each layer holds many small sub-models. A router picks only a few specialists per word. Active math drops sharply, yet every specialist's weights must stay in chip memory so any word can use them.

#### Raw Chat Notes Push Users Off the Chip While Crowded Specialists Stall Every Layer

1. **Saved word notes fill chip memory faster than weights.** At 128,000 word pieces, standard saved notes need **240.0 GiB** for one user (`lab02`). Inside a 40 GiB note budget, **0** concurrent 128,000-word users fit. Even at 32,000 words in `lab11`, standard notes use **122.0 GiB** (`3,904.0 KB` per word piece).
2. **Specialist models cut math yet keep full weight memory.** A 30B-total, 3B-active model cuts active math **10.0×**. Yet all **55.9 GiB** of weights still sit in chip memory (`lab02`). When routing overloads one specialist, other specialists wait, creating a **2.31×** slowdown (`lab02`).
3. **Penalty terms for specialist balance fight next-word prediction.** Adding a balance penalty to the training error pulls weight updates away from language prediction. That tension leaves a **0.16** residual error in `lab11`.

#### Coarse Head Grouping Still Caps Concurrency and Balance Penalties Distort Routing

- **Sharing heads coarsely still hits memory caps.** Sharing summary lists across head groups (**Grouped-Query Attention**, GQA-8) cuts 128,000-word notes to **30.0 GiB** (`lab02`). That still fits only **1** user in 40 GiB.
- **Deleting old words breaks exact lookup.** Dropping early text saves memory only if the user never asks about earlier facts.
- **Strong balancing penalties distort specialization.** Forcing uniform specialist counts through the main training error pushes words into the wrong sub-models.

#### 5-Whys Chain: Linear Note Growth Hits Hard Chip Memory Caps

1. **Why 1:** Why does a 40 GiB note budget serve **0** concurrent 128,000-word users under standard attention?
   *Because one 128,000-word session needs **240.0 GiB** of saved word notes—six times the available space (`lab02`).*
2. **Why 2:** Why are standard saved word notes so large?
   *Standard attention writes separate full summary vectors for every head at every layer (`3,904.0 KB` per word piece in `lab11`). Storage grows linearly with chat length.*
3. **Why 3:** Why do sparse specialist sub-models not remove chip memory pressure?
   *Specialist routing skips math on inactive sub-models. Yet all **55.9 GiB** of total weights must remain in chip memory for per-word routing.*
4. **Why 4:** Why does one crowded specialist slow down the whole layer?
   *Parallel specialists wait at a shared barrier after each routing round. The single busiest specialist sets step time (**2.31×** slowdown).*
5. **Why 5 (Fundamental Limit):** **`boundary_constraint`** (fixed chip memory) paired with **`waiting_or_movement`** (waiting behind crowded specialists and reading large notes every word).

#### Shared Compressed Notes Reclaim Chip Memory and Bias Balancing Ends Specialist Crowding

1. **Compressed shared notes (`MLA`) and mixed layers (`Hybrid Attention`):** Compressed attention (**Multi-Head Latent Attention**, MLA) packs each word piece into one small low-rank shared vector. It rebuilds per-head values during matrix multiplication. In `lab02`, low-rank compressed notes shrink 128,000-word storage from `240.0 GiB` to `8.44 GiB`, fitting **4** concurrent users in 40 GiB. In `lab11` (32k context), low-rank compression shrinks storage from `122.0 GiB` to `2.145 GiB`. Per-word storage drops from `3,904.0 KB` to `68.62 KB`. Mixing local-window and compressed layers (**Hybrid Attention**) drops 128,000-word notes to **3.05 GiB**, fitting **13** concurrent users in 40 GiB (`lab02`).
2. **Penalty-free bias balancing:** Instead of adding a penalty to training error, the router adjusts a small per-specialist bias from recent word counts. Main language-modeling updates stay untouched. Residual objective error drops from **0.16** to **3e-6** (`lab11`) while specialist loads stay even.

#### Disproof Condition: Short Prompts and Sudden Topic Spikes Limit Compression and Bias Gains

- **Short conversations:** On prompts of only a few hundred words, static weights dominate memory. Compression adds work with almost no memory relief.
- **Sudden single-topic traffic spikes:** If live traffic sends 90% of words to one narrow topic, slow routing biases lag behind the spike. Hard per-specialist capacity caps are needed to limit peak load.

#### Pinned Lab Mechanics (`lab02`, `lab11`)

- `lab02`: 128k notes drop from **240.0 GiB** (MHA) and **30.0 GiB** (GQA-8) to **8.44 GiB** (MLA) and **3.05 GiB** (Hybrid). Concurrent 128,000-word users in 40 GiB rise from **0 to 4 to 13**. A 30B-total / 3B-active specialist model activates a tenth of its weights per word. Yet it keeps **55.9 GiB** of weights in chip memory and stalls behind overloaded specialists.
- `lab11`: 32,000-word standard notes take **122.0 GiB** (`3,904.0 KB`/word piece). Low-rank compressed notes (`MLA`) drop storage to **2.145 GiB** (`68.62 KB`/word piece). Penalty-based balancing error = **0.16** vs. bias-only balancing = **3e-6**.

---

### Why Splitting One Layer Across Slow Server Cables Freezes Every Chip Waiting on the Sum

*Plane 2B covers static training table size, full-copy vs. sharded tables (FSDP), layer splits inside (NVLink) vs. across servers (InfiniBand), and stage waiting gaps (`lab03`).*

#### Full Training Tables Exceed One Chip and Force Work to Match Cable Speed

Training a large model requires storing more than its weights. The system also stores update directions (gradients) and running-average tables (optimizer state). Together, static training tables for a 70-billion-weight model take **1,043.1 GiB** (`lab03`). That is over 13 times more than one 80 GiB chip can hold.

Engineers split training work across chips in three primary ways. They divide saved training tables across chips (**FSDP**), split layer matrices across chips (**Tensor Parallelism**), and place consecutive layers on sequential stages (**Pipeline Parallelism**).

#### Cross-Server Layer Splits Spend Longer Waiting on Cables Than Doing Math

1. **Full copies overflow chip memory.** Placing a full copy on every chip requires **1,043.1 GiB per chip**. That cannot fit on an 80 GiB chip (`lab03`).
2. **Splitting one layer across separate servers stalls on cable speed.** Splitting one layer across 8 chips requires combining partial sums on every single layer. Inside one server over fast internal links (**NVLink**), that exchange stays short (**2.09 ms** against **7.17 ms** of math) so chips stay compute-busy. Across separate servers over slower network cables (**InfiniBand**), the same exchange jumps to **18.79 ms**. Chips then stall on every step waiting longer for cables than for math (`lab03`).
3. **Sequential stages create idle gaps.** Splitting a model into 8 stages with 8 small work chunks (microbatches) leaves chips idle **46.7%** of the time (`lab03`).

#### Memory Caps Block Full Copies While Cross-Server Cables Block Layer Splits

- **Memory caps block full copies, while cable speed blocks cross-server layer splits.** One 80 GiB chip cannot hold 1,043.1 GiB. Yet splitting layers across server cables makes communication slower than math.
- **Small training batches starve sequential stages.** If the total batch is small, it cannot split into enough chunks to keep all 8 stages busy.

#### 5-Whys Chain: Optical Server Cables Cannot Hide Per-Layer Sum Exchanges

1. **Why 1:** Why does splitting one layer across 8 chips in separate servers slow down training?
   *Cross-server cable communication takes **18.79 ms** per layer while layer math takes **7.17 ms**, stalling chips on every layer (`lab03`).*
2. **Why 2:** Why must layer splitting communicate on every single layer?
   *Splitting a matrix multiply across chips yields partial sums. All chips must add those sums before the next step starts.*
3. **Why 3:** Why can we not keep a full copy on every chip?
   *A 70-billion-weight model's static training tables take **1,043.1 GiB**, exceeding an 80 GiB chip by more than thirteen times.*
4. **Why 4:** Why are cables between servers much slower than wires inside one server?
   *Optical cables and rack switches have fewer parallel lanes and higher signal delay than short direct copper traces inside one server.*
5. **Why 5 (Fundamental Limit):** **`waiting_or_movement`** (cross-server cable speed and stage startup/drain stalls) paired with **`boundary_constraint`** (80 GiB per-chip memory cap).

#### Keeping Fast Splits Inside One Server Shrinks Both Memory Pressure and Idle Gaps

**Wire-matched splitting** matches each split method to the physical link speed that can carry it:

1. **Divide static training tables across 64 chips (`FSDP`):** Slicing 1,043.1 GiB across 64 chips cuts static memory to **16.3 GiB per chip** (`lab03`). That fits 80 GiB and overlaps fetches with math.
2. **Keep layer splitting strictly inside one server:** Running 8-way layer splits only over fast internal links (NVLink) keeps per-layer communication at **2.09 ms**. That stays well inside the **7.17 ms** math window.
3. **Feed more chunks into sequential stages:** Raising chunks from 8 to 64 across 8 stages cuts the idle gap from **46.7% to 9.9%** (`lab03`).

#### Disproof Condition: Tiny Batches and Degraded Links Reopen Cluster Stalls

- **Tiny total batch sizes:** If a run needs a tiny batch so chunks stay below 64, stage idle gaps stay high (`>= 46.7%`). Weight fetches then cannot hide behind math.
- **Degraded network links:** If one cross-server cable slows down, group synchronization barriers stall every chip in that training group.

#### Pinned Lab Mechanics (`lab03`)

- Static 70-billion-weight training tables = **1,043.1 GiB**. Full copy = **1,043.1 GiB/chip** (overflows 80 GiB). 64-chip sharded state (FSDP) = **16.3 GiB per chip** (fits 80 GiB).
- Layer math = **7.17 ms**. An 8-chip layer split inside one server (NVLink) stays compute-busy at **2.09 ms**, whereas splitting across servers (InfiniBand) stalls every step at **18.79 ms**.
- 8-stage sequential idle gap: 8 work chunks = **46.7%** vs. 64 work chunks = **9.9%**.

---

### Why Training a Smaller Model Longer Beats a Giant Model Once Serving Starts

*Plane 2C covers lifetime sizing (`lab04`, `lab12`), text repetition (`lab04`), 4-bit weights (`lab09`), and matrix updates (`Muon`, `MARS-M` in `lab04`, `lab13`).*

#### Models Pay Compute Twice: Once in Training and Again on Every Served Word

Every AI model pays compute twice: once during training, and again on every served user word. Training-only sizing rules (such as **Chinchilla**, around 20 word pieces per weight) minimize training cost alone. When a model serves trillions of words, every extra billion weights must be read from main memory on every generated word.

Training a smaller model on far more text lowers future serving cost. However, it runs into two math limits. Repeating the same text teaches less on each pass, and single-step-size updates crawl along flat error slopes.

#### Training-Only Sizing Ignores Serving Traffic While Full-Precision Weights Starve Interactive Replies

1. **Training-only sizing wastes lifetime compute.** To hit target error `2.05` in `lab04`, training-only sizing picks a **10.0-billion-weight** model (`69.9` words/weight). Over 20 trillion served words, reading those extra weights on every reply burns far more compute than a **3.0B** model (`1,560.2` words/weight). In `lab12`, a training-balanced 70B model spends `5.880e+23` training steps plus `2.800e+23` serving steps (**32.26%** serving share). An over-trained 8B model (15 trillion words) spends `7.200e+23` training steps plus `3.200e+22` serving steps (**4.26%** serving share). Both reach nearly matched proxy error (`1.9485` vs. `1.9366`).
2. **Repeating text loses value.** Passing over 1 trillion unique word pieces for 8 rounds yields only **6.59 trillion** effective word pieces (**0.82** efficiency in `lab04`).
3. **Single-step-size updates crawl on uneven error slopes.** When some weight directions curve sharply and others stay flat, one global step size must stay tiny to avoid overshooting. In `lab04`, scalar updates stall at **0.1492** error versus **0.0083** for equalized matrix updates. In `lab13`, noisy standard updates end at **0.5494** error versus **0.5361** for variance-reduced matrix updates (**MARS-M**).
4. **16-bit weights starve interactive batches.** At 64 users (`B = 64`), an H100 reading 16-bit weights (balance **295.2**) uses **21.7%** of math circuits (`lab09`).

#### Curvature Imbalance, Finite Unique Text, and Noisy Checkers Cap Simple Scaling

- **Raising a single global step size causes instability.** Without equalizing curvature across matrix directions, larger steps overshoot steep slopes.
- **Duplicating training text adds no new facts.** Repeated passes reinforce memorization instead of new coverage.
- **Sampling multiple tries from a small model fails if the checker makes mistakes.** Eight compact attempts beat one large attempt only when a reliable checker picks the winner. Adding a modeled 35% checker-noise penalty drops the compact pass rate from **92.8%** to **60.3%** (`lab09`). That falls below the **62.0%** single large-model baseline.

#### 5-Whys Chain: Finite Unique Data, Uneven Curvature, and Memory Caps Govern Lifetime Cost

1. **Why 1:** Why do teams train 3-billion to 8-billion-weight models far past 20 word pieces per weight?
   *Serving a smaller model across trillions of words loads far fewer weight bytes per word, cutting total lifetime compute (`lab04`, `lab12`).*
2. **Why 2:** Why can teams not over-train forever on the same text archive?
   *Repeated passes lose novelty (**6.59 trillion** effective words from 8 trillion seen in `lab04`). Single-step-size updates also stall along flat error directions.*
3. **Why 3:** Why does 4-bit weight compression (**W4A16**) pair directly with compact multi-try search?
   *Cutting stored weight size 4× drops the H100 balance batch 4× (**295.2 → 73.8** words). That lifts 64-user math use from **21.7% to 86.7%** (`lab09`) and makes parallel tries cheap.*
4. **Why 4:** Why can compact multi-try search still lose even when attempts are cheap?
   *Picking the winner among 8 tries requires an accurate checker. Noisy checkers pick wrong answers (**60.3%** pass proxy in `lab09`).*
5. **Why 5 (Fundamental Limit):** **`sample_support`** (finite unique text and try diversity), **`information`** (uneven curvature and update noise), and **`boundary_constraint`** (memory speed cap).

#### Serving-First Sizing, Matrix Updates, and Compact Weights Cut Lifetime Compute

1. **Lifetime-aware over-training:** Extra upfront training on smaller models (3.0B in `lab04`; 8B in `lab12`) lowers weight reads on every future served word. Total lifetime compute drops substantially when serving volume reaches trillions of words.
2. **Equalized and variance-reduced matrix updates (`Muon`, `MARS-M`):** Rescaling updates across all matrix directions stops steep slopes from throttling flat slopes. Ill-conditioned error drops from **0.1492 → 0.0083** (`lab04`), and noisy error drops from **0.5494 → 0.5361** (`lab13`).
3. **4-bit stored weights plus checked compact multi-try search:** Cutting weight bytes 4× lifts 64-user math use from **21.7% to 86.7%**. Eight compact tries reach a modeled **92.8%** pass rate versus **62.0%** for one large try (`lab09`).

#### Disproof Condition: Low Serving Traffic or Noisy Checkers Reverse Over-Training Gains

- **Low lifetime serving traffic:** If a model serves `<= 0.1 trillion` total words over its life (`lab04`), extra upfront training never pays back.
- **Noisy or missing checkers:** Under the `lab09` 35% checker-noise model, compact multi-try search drops to **60.3%**, below the **62.0%** single large-model baseline. All `lab09` scenario assumptions remain unverified until matched, permissioned held-out tests run.

#### Pinned Lab Mechanics (`lab04`, `lab09`, `lab12`, `lab13`)

- `lab04`: Target error `2.05` picks training-only 10.0B (`69.9` words/weight) vs. 20T-serving optimum 3.0B (`1,560.2` words/weight). Serving reads weights on every word. Eight passes on 1T unique yield **6.59T** effective words (**0.82** efficiency). Ill-conditioned error is scalar **0.1492** vs. equalized **0.0083**.
- `lab12`: 70B training-balanced uses `5.880e+23` train + `2.800e+23` serving (**32.26%** serving share, proxy error `1.9366`). 8B trained on 15T uses `7.200e+23` train + `3.200e+22` serving (**4.26%** serving share, proxy error `1.9485`).
- `lab09`: H100 16-bit balance batch **295.2** drops to **73.8** with 4-bit weights. 64-user math use rises **21.7% → 86.7%**. Illustrative scenario: large single try **62.0%** vs. compact 8 tries **92.8%**, falling to **60.3%** under a 35% checker-noise proxy.
- `lab13`: Initial error `8.0`. Noisy standard updates finish at **0.5494** vs. MARS-M at **0.5361**.

---

## Why Waiting for One Slow Answer Leaves Almost Every Other Training Chip Idle

*Plane 3 covers pass/fail test reasoning (`RLVR`), long-tail lengths, barrier waits vs. decoupled workers, group-compared (`GRPO`) zero-contrast waste, and chip leasing (`lab05`).*

### Lockstep Reasoning Barriers Freeze Every Chip Until the Longest Answer Ends

In **pass/fail test reasoning training** (*Reinforcement Learning with Verifiable Rewards*, or RLVR), a model writes multiple step-by-step practice answers (**rollouts**) per math or coding question. An automated test checks each finished answer and returns a pass or fail score. In **group-compared training** (*Group Relative Policy Optimization*, or GRPO), the system writes **8 tries** per question. It scores each try relative to its group's average.

Reasoning answers vary wildly in length. Lockstep (synchronous) training holds a strict barrier: no chip updates weights until every single answer in the batch finishes.

### One Long Straggler Freezes the Whole Cluster While All-Right or All-Wrong Groups Teach Nothing

1. **One long answer freezes the entire cluster.** In `lab05`, typical practice answers average **3,172.5 word pieces**, while the longest trace reaches **16,000 word pieces**. Synchronous batches wait at a shared barrier for that single longest straggler, leaving most chips idle while answer writing consumes almost all step wall-clock time (`lab05`).
2. **Overly hard questions yield zero signal.** With 8 tries, a 5%-pass question (`p = 0.05`) fails all 8 tries **66.3%** of the time. When every try gets the same score, contrast is zero and the step makes **zero weight update** (`lab05`).

### Speeding Up Update Math Barely Moves Total Time While Stale Workers Destabilize Learning

- **Faster weight-update math barely saves time.** Answer writing consumes almost all wall-clock time (**99.2%**). Cutting weight-update math in half saves less than 0.4% of step duration.
- **Pushing harder questions wastes practice compute.** At a 5% pass rate, two-thirds of all sampled groups yield zero update.
- **Drifting practice workers destabilize learning.** If decoupled answer generators lag too far behind the latest weights, updates on outdated answers turn noisy and unstable.

### 5-Whys Chain: Heavy-Tailed Answers and End-Only Tests Stall Lockstep Clusters

1. **Why 1:** Why do most chips sit idle during lockstep reasoning training?
   *Every worker stops at a shared barrier waiting for the single **16,000-word-piece** straggler while average answers end at **3,172.5 word pieces** (`lab05`).*
2. **Why 2:** Why do reasoning answers vary so much in length?
   *Multi-step search, code writing, and backtracking create heavy-tailed lengths where looping or hard problems run many times longer than typical answers.*
3. **Why 3:** Why do very hard questions (5% pass rate) stall group-compared learning?
   *Group updates need contrast between passing and failing tries. When all 8 tries fail (**66.3%** of groups), contrast is zero.*
4. **Why 4:** Why can the system not grade each word immediately as it is written?
   *Automated tests (unit tests, math solvers) only run after a complete candidate answer finishes.*
5. **Why 5 (Fundamental Limit):** **`waiting_or_movement`** (cluster barriers behind long tails), **`feedback_or_delay`** (end-only scoring), and **`sample_support`** (zero pass/fail contrast at extreme difficulty).

### Decoupling Practice From Weight Updates Ends Barrier Waits and Mid-Difficulty Selection Ends Zero-Signal Groups

1. **Length-capped and decoupled practice engines:** Capping runaway traces at 4,000 word pieces (`lab05`) and decoupling generation from weight updates ends the barrier stall. Chips immediately start new practice traces instead of sitting idle behind one slow trace (`lab05`).
2. **Mid-difficulty question selection:** Picking questions near a 45% pass rate (`p ≈ 0.45`) maximizes pass/fail contrast inside each 8-try group. Zero-update group waste drops from **66.3% down to 1.0%** (`lab05`).
3. **Preemptible off-peak chip leasing:** Background practice workers run on idle serving chips only when live user queues are empty (`services/orchestrator/` + `services/router-go/`). This uses spare hardware without delaying user replies.

### Disproof Condition: Stale Weights or Loophole Tests Break Decoupled Reasoning Gains

- **High weight staleness:** If decoupled answer writers lag too many updates behind learner weights, outdated-policy bias destabilizes training.
- **Flawed or gameable tests:** If unit tests have loopholes, the model optimizes for the broken test instead of the task (`incentive_or_proxy_gap`).

### Pinned Lab Mechanics (`lab05`)

- Mean practice answer length = **3,172.5 word pieces**. Max runaway straggler = **16,000 word pieces**.
- Lockstep barrier stalls most chips waiting on the longest trace, and answer writing consumes **99.2%** of step wall-clock time.
- Capping runaway lengths at 4,000 word pieces and decoupling generation from weight updates eliminates the barrier stall and keeps chips busy.
- Group-compared (8 tries) zero-update waste: 5% pass rate (`p = 0.05`) = **66.3%** vs. 45% pass rate (`p = 0.45`) = **1.0%**.

---

## Why One Long Prompt Freezes Every Active Chat — and How Splitting Reading From Writing Ends the Stall

*Plane 4 covers prompt-reading vs. reply-writing clash, fast direct-memory links vs. slow cables, multi-core routing vs. single-core locks, preemption, and shadow copies (`lab06`, `services/router-go/`).*

### Prompt Reading and Reply Writing Make Opposite Demands on Chip Hardware

Serving a language model involves two physically opposite jobs:

- **Prompt reading (prefill):** Processing all words of a new prompt at once. This fills math circuits in one heavy burst (such as 320 ms for a long prompt).
- **Reply writing (decode):** Generating one new word at a time for each active user. Main memory speed limits this step, which must repeat every few milliseconds for smooth streaming.

Before any request reaches a graphics chip, a CPU **request router** parses connections, checks shared prompt prefixes, tracks streaming timing, and assigns requests.

### Shared Chips Stall Every Active Reply While Single-Core Routers Starve Downstream Chips

1. **Sharing one chip between both jobs causes streaming freezes.** When a 320 ms prompt-reading burst shares a chip with live reply writing, active users stall. The slowest 1% wait between reply words (**p99 inter-token latency**) spikes from **18.0 ms to 338.0 ms** (`lab06`).
2. **Splitting chips fails over slow network cables.** Moving a 16,000-word saved-note block (**4.03 GB**) across servers over **10G Ethernet** takes **3,221.2 ms**. That is over 10× slower than recomputing the 320 ms prompt locally (`lab06`).
3. **A single-core Python router starves fast graphics chips.** Python's single-core interpreter lock (**GIL**) forces concurrent request handling onto one CPU core. That single-core serialization starves most downstream graphics-chip capacity (`lab06`).

### Adding Shared Chips Keeps Freezes Alive and Slow Cables Break Blind Splitting

- **More shared chips do not stop freezes.** While a chip mixes long prompts with replies, users sharing that chip still hit 338.0 ms delays.
- **Splitting pools blindly over slow cables hurts latency.** If sending the 4.03 GB saved-note block takes longer than computing it locally, splitting adds seconds of delay.
- **Faster chip math cannot bypass a blocked CPU router.** Live streaming, shared-prefix lookups, tracing, and shadow copies quickly saturate a single-core router.

### 5-Whys Chain: Head-of-Line Queuing, Cable Caps, and CPU Locks Govern Tail Latency

1. **Why 1:** Why does one long prompt spike other users' slowest 1% word wait from **18.0 ms to 338.0 ms**?
   *Prompt reading and reply writing share one chip execution queue. A 320 ms prompt burst blocks every reply step behind it (`lab06`).*
2. **Why 2:** Why do prompt reading and reply writing clash on one chip?
   *Prompt reading fills math circuits with thousands of words at once. Reply writing runs one word at a time and needs steady millisecond scheduling.*
3. **Why 3:** Why does splitting them onto separate servers fail over 10G Ethernet?
   *Sending the **4.03 GB** note block over 10G takes **3,221.2 ms**, far slower than the 320 ms prompt read.*
4. **Why 4:** Why do fast graphics chips still sit starved behind a Python router?
   *Python's single-core lock (GIL) serializes concurrent network parsing, prefix lookups, and scheduling onto one CPU core.*
5. **Why 5 (Fundamental Limit):** **`waiting_or_movement`** (head-of-line queuing, network transfer, and CPU lock contention) and **`boundary_constraint`** (400G direct-memory link vs. 10G Ethernet).

### Fast-Link Split Pools Keep Replies Smooth and Multi-Core Routing Keeps Chips Fed

1. **Cable-aware split serving (Prefill-Decode disaggregation):** Over a fast direct-memory link (**400G RDMA**), sending the 4.03 GB saved-note block takes **80.5 ms**. That stays well under the 320 ms prompt read. Separate read and write pools isolate both workloads, holding the slowest 1% reply wait at **18.0 ms** instead of freezing at **338.0 ms** (`lab06`). When live checks detect a slow cable (`note transfer time > prompt read time`), the router automatically falls back to shared mode.
2. **Multi-core Go request router (`services/router-go/`):** Moving routing from Python to concurrent Go removes lock serialization (`lab06`). It keeps downstream chips fed (>97k–100k local mock routes/sec under `go test -race`). It handles shared-prefix routing, instant lease preemption, request tracing, streaming timing, and non-blocking shadow copies.

### Disproof Condition: Slow Cables and Sub-Millisecond Prompts Erase Split-Pool Gains

- **Slow network links:** Whenever saved-note transfer time exceeds prompt-read time (10G Ethernet at **3,221.2 ms** vs. 320 ms), splitting worsens latency. The router must collapse back to shared mode.
- **Very short prompts:** When prompts take under 1 ms to read, network handoff overhead costs more than any queuing delay it avoids.

### Pinned Lab Mechanics (`lab06`)

- Shared-chip slowest 1% word wait (p99) hits **338.0 ms** because prompt bursts freeze live replies. Separate read and write pools hold reply wait at **18.0 ms**.
- 16,000-word saved-note block = **4.03 GB**. Fast direct-memory link (400G RDMA) = **80.5 ms** (under 320 ms read). Slow cable (10G Ethernet) = **3,221.2 ms** (breaks split serving).
- Single-core Python router serializes requests onto one core and starves downstream chips; a concurrent multi-core Go router removes that CPU bottleneck.

---

## Why Cheaper Models Still Produce Higher Monthly Bills When Multi-Step Loops Retry Silently

Plane 5 governs multi-step software loops (**5A**). It also governs defense against hostile inputs, untrusted documents, external tools, and open-weight fine-tuning (**5B**).

---

### Why Unchecked Multi-Step Loops Collapse Exponentially — and How Local Step Checks Cap Waste

*Plane 5A covers compounding error math ($p^T$), test-checked retries, structured state summaries, retry-attributed cost tracking, and rollback triggers (`lab07`, `app/backend/shadow_evaluator.py`).*

#### Unverified Steps Compound Exponentially While Raw Tool Logs Explode Quadratically

An automated agent finishes a multi-step job by calling tools (reading files, editing code, running commands) across many turns. Without a check after each step, every turn depends on unverified prior output. If one step succeeds **90%** of the time (`0.90`), finishing **20** independent steps cleanly drops to $0.90^{20} = 12.2\%$ (`lab07`).

Appending every full tool log to the prompt also explodes prompt length quadratically across turns. That wastes word budget and buries the facts needed for the next action.

#### Unchecked Multi-Step Jobs Fail Most Runs and Bury Working State Under Raw Tool Logs

1. **Small per-step errors compound into near-certain job failure.** At **90%** per-step reliability, a 20-step unchecked loop fails **87.8%** of the time (**12.2%** success in `lab07`).
2. **Replaying raw tool logs explodes word volume.** Keeping uncompacted logs across 20 turns consumes **325,000 prompt word pieces** per run (`lab07`).
3. **Hiding failed retries misstates real cost.** Dashboards that count only the winning attempt hide compute spent on failed retries and blocked tool calls.

#### Modest Model Gains Cannot Outrun Exponential Failure Decay

- **Small base-model gains cannot beat exponential decay.** Raising single-step reliability from 90% to 95% still leaves a 20-step unchecked loop failing 64.2% of the time ($0.95^{20} = 35.8\%$).
- **Cutting off old turns blindly deletes key requirements.** Dropping earliest messages saves words yet erases the user's goal, file paths, and constraints.
- **Unchecked retries waste budget.** Retrying without an objective pass/fail test or spending cap burns words without proving progress.

#### 5-Whys Chain: Missing Step Feedback Multiplies Errors and Buries Working State

1. **Why 1:** Why does a 90%-reliable model fail **87.8%** of 20-step tool jobs?
   *Without step-level checks, all 20 steps must succeed in sequence ($0.90^{20} = 12.2\%$ in `lab07`).*
2. **Why 2:** Why does one early mistake ruin the entire run?
   *Later turns build on the corrupted output of the broken step, spreading the error forward.*
3. **Why 3:** Why do raw tool logs burn **325,000 prompt word pieces** over 20 turns?
   *Resending every previous terminal dump and file listing on every turn makes prompt length grow with the square of turn count.*
4. **Why 4:** Why do oversized raw logs also lower step reliability?
   *Stale error dumps and boilerplate crowd out the compact working state needed for the next tool call.*
5. **Why 5 (Fundamental Limit):** **`feedback_or_delay`** (missing or late error checks let mistakes multiply) and **`information`** (working state buried in bloated raw logs).

#### Test-Checked Local Retries Stop Error Compounding and State Summaries Shrink Prompt Growth

1. **Test-checked local retry loops:** Checking each step with an objective test (unit test, linter, schema check) catches mistakes before they spread. Twenty-step task success climbs from **12.2% to 88.0%** (`lab07`).
2. **Structured state summaries (context compaction):** Replacing raw tool dumps with a compact summary trims 20-step prompt volume from **325,000 to 50,000 word pieces**. Together, step checks and log trimming stop wasted retries and bloated logs from inflating spend far beyond raw word prices (`lab07`).
3. **Full retry-attributed tracking and reversible rollback triggers (`app/backend/shadow_evaluator.py`):** The evaluator counts every retry and safety-blocked call with 95% Wilson confidence bounds. It recommends automatic rollback whenever latency, cost multiplier, block rate, or error limits trip.

#### Disproof Condition: Single-Step or Unverifiable Tasks Gain Nothing From Retry Scaffolding

- **Single-step tasks (`T = 1`):** Log trimming and multi-step retry loops add overhead with zero compounding-error benefit.
- **Tasks without objective tests:** When no automated checker can verify intermediate progress, retry loops cannot reliably separate fixes from drift.

#### Pinned Lab Mechanics (`lab07`)

- Steps = **20**. Per-step reliability = **0.90**.
- Unchecked open-loop success decays as `0.90^20` (**12.2%**) vs. test-checked local retry success (**88.0%**).
- Raw 20-step prompt volume = **325,000 word pieces** vs. trimmed structured summary = **50,000 word pieces**.
- Step checks and log trimming eliminate compounding retry waste so cost tracks real progress instead of failed replays.

---

### Why One Built-In Refusal Wall Cannot Hold — and Why Safety Needs Separate Runtime Layers

*Plane 5B covers single-layer refusal bypass rates, four-layer runtime checks (`services/guardrails/`), tamper-resistant open weights (TAR), and external record custody (`lab08`, `services/audit_retention/custody_adapters.py`).*

#### One Shared Word Stream Gives Built-In Refusal No Separate Permission Boundary

A hosted model reads trusted system rules, untrusted user text, and untrusted retrieved documents inside one word stream. Standard safety training teaches the model to print a refusal phrase when it spots a harmful request. Because refusal runs inside that same word predictor, there is no separate permission boundary. Encoding tricks, hidden document instructions (indirect document injection), and tool-argument manipulation bypass it.

When weights are released openly, anyone with the files can run a short fine-tuning job that erases standard refusal. Separately, storing audit hashes only on the same local server proves nothing. An actor with server write access can alter or roll back both logs and hashes.

#### Single-Layer Refusal Leaks Attacks While Short Open-Weight Fine-Tuning Erases Guardrails

1. **Single-layer refusal fails often.** Across four synthetic attack probes (direct jailbreak, encoding tricks, hidden document text, tool misuse), built-in refusal averages a **37.5%** bypass rate (`lab08`).
2. **Standard open-weight refusal collapses quickly under fine-tuning.** Standard preference-tuned (**RLHF**) refusal drops to **3.6%** survival after just **50 fine-tuning steps** (`lab08`).
3. **Local hashes do not prove independent record custody.** Self-signed hashes in a local database cannot stop silent deletion or rollback by a compromised host.

#### Stricter Prompts Cannot Enforce Tool Permissions and Hardened Weights Carry a Capability Trade-Off

- **Stricter refusal wording does not create a security boundary.** A word predictor cannot reliably separate trusted rules from untrusted text in one input window. It also cannot enforce least-privilege tool permissions alone.
- **Hardening open weights reduces normal task accuracy.** Training weights to resist fine-tuning carries a **10.6%** normal-task accuracy cost (`lab08`). It still offers no mathematical guarantee against unrestricted retraining.

#### 5-Whys Chain: Surface Refusals and Local Hashes Diverge From True Security Boundaries

1. **Why 1:** Why does a refusal-trained model still suffer a **37.5%** average bypass rate?
   *Refusal runs inside the same word predictor that reads untrusted text and retrieved files, with no separate tool-permission layer (`lab08`).*
2. **Why 2:** Why does hidden text inside retrieved documents hijack the model?
   *Attention processes untrusted document words and trusted system-rule words inside the same shared window.*
3. **Why 3:** Why do open-weight refusals collapse to **3.6%** survival after 50 fine-tuning steps?
   *Standard preference tuning suppresses harmful outputs on the surface without removing underlying capability weights. A few update steps undo that suppression.*
4. **Why 4:** Why are local database audit hashes insufficient for safety records?
   *Any actor with write access to the local server can overwrite or roll back both log rows and self-signed hashes.*
5. **Why 5 (Fundamental Limit):** **`incentive_or_proxy_gap`** (surface refusals and local hashes diverge from true safety) and **`boundary_constraint`** (loss of control over open weights).

#### External Runtime Layers Block Tool Bypass While Tamper-Hardened Weights Resist Fine-Tuning

1. **Four-layer runtime safety checks (`services/guardrails/`):** Four independent layers run outside the model: input jailbreak screening, encoding normalization, document quarantine, and strict tool allowlists. Multi-stage checks close single-point bypasses, dropping hosted bypass from **37.5% down to 1.8%** (`lab08`).
2. **Tamper-resistant open weights (`TAR`):** Training weights against unlearning holds **64.1%** safeguard survival at **200 steps** versus **3.6%** at 50 steps. This carries an explicit **10.6%** normal-task accuracy cost (`lab08`).
3. **Independent write-once record custody (`WORM` / `KMS` in `custody_adapters.py`):** External Write-Once-Read-Many storage signed by an independent Key Management Service separates operational servers from audit custody.

#### Disproof Condition: Unrestricted Retraining and Unprovisioned External Custody Remain Open Risks

- **Full open-weight retraining:** Even with tamper-resistant weights (**64.1%** survival at 200 steps), no weight-level method guarantees safety against well-resourced retraining.
- **Unprovisioned external custody:** Real owner-provisioned write-once buckets, independent signing keys, and enterprise identities must exist outside this repo. Until then, `external_durability_verified` and `anti_rollback_verified` must stay `false`.

#### Pinned Lab Mechanics (`lab08`)

- Hosted base refusal leaks whenever phrasing shifts (**37.5%** average bypass); four-layer runtime checks close single-point bypasses down to **1.8%**.
- Open-weight standard tuning (RLHF) survival at 50 steps = **3.6%**. Tamper-resistant (TAR) survival at 200 steps = **64.1%** (**10.6%** normal-task accuracy cost).

---

## Seven Common Scaling Claims Tested Against Verified First-Principles Math

| Plane | Common Industry Claim | First-Principles Reality (Pinned Labs) | Engineering Rule |
| :--- | :--- | :--- | :--- |
| **Plane 1** | "Chips with near-1,000 trillion math steps per second make reply writing instant." | Writing one word for one user in 16-bit sits far below the **295.2 math steps per byte** balance point at **0.3%** active use (`lab01`). | Measure math-per-byte first; cut main memory trips (block attention, 4-bit weights, aligned specialists) before chasing peak math specs. |
| **Plane 2A** | "Sparse specialist models cut active weights 10×, so they fit small chips." | A 30B-total / 3B-active specialist model cuts active math **10.0×**, yet all **55.9 GiB** of weights stay in chip memory and uneven routing causes **2.31×** slowdowns (`lab02`). | Budget chip memory for *all* weights plus saved word notes; compress notes (`240 → 8.44 / 3.05 GiB`) and balance specialists with bias updates (`lab11`). |
| **Plane 2B** | "Split every layer across every server in the cluster." | 8-chip layer splits across servers take **18.79 ms** against **7.17 ms** math and stall every step, whereas intra-box links take **2.09 ms** (`lab03`). | Keep layer splits inside one server; divide training tables across servers (**16.3 GiB/chip**); feed 64 work chunks into 8 stages (**9.9%** idle gap). |
| **Plane 2C** | "20 words per weight is always the right training recipe." | Over a 20-trillion-word serving life, smaller models trained on more text load far fewer weight bytes per reply (`lab04`, `lab12`). | Size models for total lifetime compute (training plus serving), unless lifetime serving volume stays `<= 0.1 trillion` words. |
| **Plane 3** | "Harder reasoning questions always train stronger models." | Lockstep training stalls every chip behind the single 16,000-word straggler, and 5%-pass questions waste **66.3%** of 8-try groups (`lab05`). | Cap runaway lengths, decouple practice workers from weight updates, and schedule mid-difficulty questions near a 45% pass rate (**1.0%** waste). |
| **Plane 4** | "Always split prompt reading and reply writing everywhere." | Separate read/write pools isolate reply wait at **18.0 ms** over fast 400G links (**80.5 ms** transfer), yet break over slow 10G cables (**3,221.2 ms**); single-core Python routers starve downstream chips (`lab06`). | Split only when note transfer time is shorter than prompt-read time; auto-collapse on slow cables; route in multi-core Go (`services/router-go/`). |
| **Plane 5** | "Built-in refusals, raw logs, and local hashes are production-ready." | Unchecked 20-step tool loops fail **87.8%** of the time (`lab07`), single-layer refusal leaks **37.5%** of probes (`lab08`), and local hashes cannot prove independent custody. | Combine test-checked retries with log trimming to stop compounding retry spend, 4-layer safety checks to close single-point bypasses, and independent write-once custody. |

---

## Where AI Infrastructure Bottlenecks Shift Through 2031 — and Where Independent Value Opens

*All 2026–2031 trajectories below are 3–5 year engineering projections tied to verified physical limits (`lab01`–`lab13`). Full commercial analysis lives in `research/FUTURE-OUTLOOK-AND-COMMERCIAL-OPPORTUNITIES.md`. Governance remains `review_status: draft_awaiting_meaning_review`, `claims_allowed: false`, and `production_authorized: false`.*

### Memory Compression, Checkable Training, and Outcome Billing Become Standard Over 3–5 Years

1. **Plane 1 — Chip Math & Memory (`waiting_or_movement`):**
   Today, H100 math circuits outrun main memory at **295.2 math steps per byte**, so on-chip workblocks (`FlashAttention`) must avoid repeated main-memory round trips (`lab01`). Over the next 3–5 years, 4-bit stored weights (**FP4** / **W4A16**) become standard. In `lab09`, 4-bit weights cut the active-use batch threshold fourfold (`295.2` to `73.8` word pieces). On-chip memory stacking and hardware-software block compilers shrink zero-padding waste (**43.3%** in `lab01`; **9.86%** in `lab10`).
2. **Plane 2 — Sparse Models & Parallelism (`boundary_constraint`, `sample_support`):**
   Today, full attention notes outgrow weights on long chats. Low-rank compressed notes (**MLA**) shrink 128k storage from `240.0` to `8.44 GiB` (`lab02`). Dividing training tables across 64 chips (**FSDP**) cuts memory to **16.3 GiB/chip** (`lab03`). Serving-first sizing trains smaller models longer to cut per-word weight reads over trillions of replies (`lab04`). Over 2026–2031, ultra-sparse specialist routing, compressed or hybrid conversation notes, and optical server-to-server links become baseline datacenter practice.
3. **Plane 3 — Checkable-Answer Training (`feedback_or_delay`, `waiting_or_movement`):**
   Today, lockstep reasoning batches wait at a shared barrier for the single longest 16,000-word trace (`lab05`). Capping runaway lengths and decoupling generation from weight updates eliminates that barrier stall, while mid-difficulty scheduling cuts zero-contrast waste from **66.3%** to **1.0%** (`lab05`). Over the next 3–5 years, automated pass/fail checkers expand beyond code and math into spreadsheets, database queries (`SQL`), hardware design, and formal proofs.
4. **Plane 4 — Split-Phase Serving (`waiting_or_movement`, `boundary_constraint`):**
   Today, prompt bursts saturate math units and freeze live replies at **338.0 ms** on shared chips. Separate read and write pools isolate streaming at **18.0 ms** (`lab06`). Multi-core non-blocking routing stops single-core CPU locks from starving downstream chips (`lab06`). Over 2026–2031, split serving pools, cross-server shared note caches, and link-aware multi-core routers become the standard serving layout.
5. **Plane 5 — Task Harness, Cost & Safety (`feedback_or_delay`, `incentive_or_proxy_gap`):**
   Today, unchecked 20-step workflows compound errors as `p^20`, while step checks and log trimming stop wasted retries (`lab07`). Multi-stage runtime safety checks close single-point refusal bypasses from `37.5%` down to `1.8%` (`lab08`). Over 2026–2031, commercial contracts shift from raw word-piece billing to verified solved tasks. Automated context trimming, external runtime safety sidecars, and tenant-owned write-once audit custody (**WORM** / **KMS**) become mandatory enterprise infrastructure.

### Independent Platforms Win Where Buyers Leak Budget Across Clouds and Retries

#### Four Verified Budget Leaks Buyers Pay to Fix Today

- **Failed retries multiplying bills (`lab07`):** Unchecked 20-step workflows fail **87.8%** of the time and replay **325,000 word pieces** of raw logs.
- **Memory-bound idle chips (`lab01`, `lab09`):** Small-batch 16-bit reply generation leaves **99.7%** (batch 1) to **78.3%** (batch 64) of paid math circuits idle.
- **Tail-latency timeouts (`lab06`):** Shared prompt/reply chips stall live typing at **338.0 ms**, and single-core routers serialize requests and starve downstream chips.
- **Unverified agent edits (`lab08`):** Built-in refusal fails **37.5%** of synthetic attack probes, exposing production tools to hidden document instructions.

#### Four Neutral Capabilities Where Independent Platforms Beat Single-Cloud Vendors

1. **Cross-model policy evaluation:** Independent platforms grade open weights and hosted APIs under one neutral rubric and one external safety sidecar.
2. **Tenant-owned audit custody (`WORM` / `KMS`):** Buyers keep append-only audit checkpoints inside their own write-once storage signed by their own keys.
3. **Neutral cost-per-solved-task measurement:** Independent evaluators count every failed retry, blocked call, and replayed log against each solved task.
4. **Hybrid multi-cloud routing:** Multi-core routers shift traffic across clouds, share note caches, and auto-collapse onto local chips over slow cables (`lab06`).

#### Why Per-Verified-Outcome Billing Beats Raw Word-Piece Discounts

Raw per-word-piece billing rewards verbose retries. Commercial value shifts to lowering **Cost per Verified Outcome**:

```text
Cost per Verified Outcome = (Prompt Words + Reply Words) × Price per Word / Task Success Rate
```

In a 20-step workflow (`lab07`), even **90%** per-step reliability compounds into frequent failures (`0.90^20 = 12.2%`). That retry tax inflates spend far beyond raw word prices. Cutting unit word-piece price by **20%** barely dents it. Adding step checks (`12.2% → 88.0%`) and log trimming (`325,000 → 50,000` words) stops wasted retries and dominates raw price discounts (`lab07`).

#### Five Standalone Commercial Product Wedges and One Cross-Plane Control Plane

| Plane | Commercial Product Wedge | Target Buyer Persona | Disproof Condition |
| :--- | :--- | :--- | :--- |
| **Plane 1** | **Block-Aligned 4-Bit Kernel Compiler** (`lab01`, `lab09`, `lab10`) | Inference Infrastructure Lead | Chip makers bundle open-source 4-bit block compilers matching custom kernels across all shapes. |
| **Plane 2** | **Memory-Budgeted Model & KV Optimizer** (`lab02`, `lab04`, `lab11`) | VP of ML Engineering | Open-weight releases ship with built-in compressed notes and pre-sized small variants for every workload. |
| **Plane 3** | **Domain Verifier & Async RLVR Studio** (`lab05`) | Head of Applied AI (Vertical SaaS) | Base models solve domain tasks on the first try without domain-specific pass/fail fine-tuning. |
| **Plane 4** | **Link-Aware Multi-Core Serving Router** (`lab06`) | Platform Engineering / SRE Director | Open-source serving engines absorb link-aware split routing and multi-cloud cache sharing cleanly. |
| **Plane 5** | **Verified Harness & Runtime Safety Sidecar** (`lab07`, `lab08`) | CISO & VP of Engineering | Base models eliminate compounding step errors and prompt injection internally without external gates. |
| **Unified** | **Cross-Plane Outcome & Custody Control Plane** (`lab01`–`lab13`) | CTO / Enterprise AI Governance | Buyers lock into one cloud hyperscaler and accept vendor-owned logs and per-token billing forever. |

---

## What Offline Math Proves Today vs. What Requires Live Customer Sign-Off

Disciplined systems engineering separates **deterministic first-principles math models** from **live production proof**. This repository enforces that boundary explicitly:

- **Meaning Review Gate:** All 12 concept packets in `mml/` remain `review_status: "draft_awaiting_meaning_review"` with **`claims_allowed: false`**. A human must complete Meaning Review (`Accept / Revise / Reject`) first.
- **Zero-GPU Model Scope:** All numbers from `lab01`–`lab13` are fixed-input Zero-GPU calculations pinned in `data/exports/lab-verification-results.json`. They verify causal mechanics and crossover points; they are **not** live multi-server cluster runs. `lab09` separates vendor-pinned H100 SXM specs (`3.35 TB/s`, derived `989 TFLOP/s`) from scenario assumptions (`62%` / `28%` success, `0.035` cost ratio, `35%` noise). Those assumptions require matched, permissioned held-out calibration.
- **External & Production Authorization Gates:** Every external gate remains strictly **`false`** until independently reviewable external owner evidence exists:
  - `claims_allowed: false`
  - `production_authorized: false`
  - `data_rights_authorized: false`
  - `held_out_execution_authorized: false`
  - `external_durability_verified: false`
  - `anti_rollback_verified: false`

---

*Prepared for `berkeley-ee290-scalable-ai-concepts-research` — Signal-Desk First-Principles Edition.*
