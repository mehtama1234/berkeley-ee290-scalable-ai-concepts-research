# From Slow Memory to Checked Agents: First-Principles Scalable AI

> **Conference Deck & Speaker Script** — Berkeley EE290 Scalable AI Research Atlas (`berkeley-ee290-scalable-ai-concepts-research`)
> **Interactive Deck:** [`slides/index.html`](./index.html) (16:9 widescreen, keyboard navigation, speaker notes drawer, overview grid, light/dark theme, offline print-to-PDF)
> **Governance & Evidence Boundary:** Every number in this deck comes from fixed-input Zero-GPU calculations (`labs/lab01`–`lab13`) and local surveys (`research/SOTA-LANDSCAPE-AND-PROBLEM-SOLUTION-ATLAS.md`). All 12 MML packets remain `draft_awaiting_meaning_review` with `claims_allowed: false`. All five external release gates—`data_rights_authorized`, `held_out_execution_authorized`, `external_durability_verified`, `anti_rollback_verified`, and `production_authorized`—remain strictly `false`.

---

## Slide 01 — Cover: From Slow Memory to Checked Agents

![Five-Plane Scalable AI System](../research/assets/illustrations/hero_five_plane_flywheel_25d.jpg)

**Subtitle:** First-Principles Scalable AI — Why Fast Chips Wait, Why Memory Fills Up, and How Checked Systems Close the Loop

- **Scope:** 5 Engineering Planes · 8 Illustrated Course Units · 12 Deep Surveys · 13 Fixed-Input Zero-GPU Labs
- **Core Point:** Scaling AI is rarely a shortage of raw math speed. It is a chain of data-movement, memory-size, waiting, and checking limits.
- **Honest Status:** `claims_allowed: false` · `production_authorized: false` · Synthetic Zero-GPU Lab Evidence Only

### Speaker Notes (Slide 01)
Welcome, everyone. Today we trace the full AI system from top to bottom. We start with bytes moving off a GPU chip and end with multi-step software agents and audit logs. Most talks treat chip kernels, distributed training, reasoning training, chat serving, and agent safety as five separate topics. In real systems, they are directly linked. How you store numbers in Plane 1 decides whether chat replies stall in Plane 4. It also decides whether an agent in Plane 5 can afford to check and retry its own work. First, an honest boundary: every number in this deck comes from repeatable Zero-GPU calculations in `labs/lab01` through `lab13`. None are live cluster measurements or marketing claims. All 12 concept packets keep `claims_allowed: false`, and all production gates keep `production_authorized: false`.

---

## Slide 02 — The Big Picture: Six Physical Limits Govern Every Plane

Every slowdown or failure across chips, training, reasoning, serving, and agents comes down to **six physical limits**:

1. **Waiting or Movement (`waiting_or_movement`)** — Moving bytes from main chip memory (`HBM`), sending data over network cables, or waiting for the slowest reply takes far longer than doing math.
2. **Boundary Constraint (`boundary_constraint`)** — Fixed chip memory (`VRAM`), finite word-history caches, and fixed hardware tile sizes create hard capacity stops.
3. **Feedback or Delay (`feedback_or_delay`)** — Unchecked agent steps multiply small error rates (`0.9^20 = 12.2%`), and delayed training updates use outdated model weights.
4. **Sample Support (`sample_support`)** — Repeating the same training text adds less learning each pass (`8 epochs → 6.59T` effective tokens), and prompts that always fail give zero learning signal.
5. **Information (`information`)** — Feeding raw tool logs buries useful facts in **325,000** words, and flat step sizes ignore how steeply error slopes curve.
6. **Incentive or Proxy Gap (`incentive_or_proxy_gap`)** — Training on a noisy score leads to shortcuts, single-layer refusal fails **37.5%** of probes, and local file hashes cannot prove external audit custody.

### Speaker Notes (Slide 02)
When someone pitches a new AI method and claims it speeds things up without saying how, ask one plain question: which physical limit did it change? Every verified gain in this atlas removes or tightens one of six limits. First, waiting or movement: math circuits run much faster than memory wires can feed them. Second, boundary constraint: chip memory fills up long before math speed runs out. Third, feedback or delay: skipping checks between steps lets small errors multiply. Fourth, sample support: repeating old text or running impossible tests adds little or no learning. Fifth, information: dumping raw logs hides the few facts a model actually needs. Sixth, incentive or proxy gap: relying on a weak stand-in—like model refusal wording or local log hashes—fails under real pressure. Every slide ahead maps back to these six limits.

---

## Slide 03 — The 5-Plane Closed System

How the five engineering planes connect into one repeatable loop:

- **Plane 1 — Chip Memory & Kernel Tiling:** Keep math circuits busy by cutting main-memory (`HBM`) trips and rounding expert batches to hardware tile sizes (`lab01`, `lab10`).
- **Plane 2 — Compact Memory, 5D Splitting & Full-Life Sizing:** Shrink past-word memory (`MLA`), match chip splitting to wire speed, and size models for total serving volume (`lab02`, `lab03`, `lab04`, `lab09`, `lab11`, `lab12`, `lab13`).
- **Plane 3 — Asynchronous Reasoning Training (`RLVR`):** Stop fast chips from waiting on the longest answer and spend training compute on medium-difficulty verifiable prompts (`lab05`).
- **Plane 4 — Split Serving & Multi-Core Routing:** Separate prompt reading (`prefill`) from word writing (`decode`) over fast **400G RDMA** links, and lend idle serving chips back to Plane 3 (`lab06`, `services/router-go/`).
- **Plane 5 — Checked Agent Loop, Guardrails & Audit Custody:** Summarize long logs, check each step with deterministic tests, stack four safety checks, and send verified failures back into Plane 3 training (`lab07`, `lab08`, `services/guardrails/`, `services/audit_retention/`).

### Speaker Notes (Slide 03)
Here is the full map of the system. Read it as a closed loop, not a one-way line. Plane 1 frees up real chip capacity by cutting wasted memory reads. Plane 2 uses that capacity to train compact-memory models sized for their full serving life. Plane 3 teaches those models to solve verifiable tasks—like passing code tests—without letting one long answer stall every other chip. Plane 4 serves users with steady word timing by splitting prompt reading from word writing. When user demand drops, its Go router lends spare chips back to Plane 3 and takes them back the moment users return. Plane 5 wraps the model in a checked agent loop with short state summaries and four safety layers, then feeds verified failure cases back into the next training round.

---

## Slide 04 — Plane 1: Why Fast Chips Sit Waiting on Memory

![Plane 1 Silicon Roofline and Kernel Tiling](../research/assets/illustrations/plane1_silicon_roofline_25d.jpg)

**Core Question:** *Why does a fast chip sit waiting?* (`waiting_or_movement`)

- **Math Speed vs. Memory Speed (`lab01`):** An H100 chip runs **295.2** math steps in the time its main memory (`HBM`) sends one byte (`roofline ridge`). For one user asking for one word (`M = 1`), the chip loads billions of weights and uses each weight once. So **99.7%** of its math circuits sit idle (**0.3%** active).
- **Standard 32,000-Word Attention (`lab01`):** Writing and re-reading a full word-pair score table takes **2.0 GiB** of main-memory traffic. Keeping small blocks in fast on-chip memory (`SRAM` tiling, `FlashAttention`) cuts main-memory traffic **28.6×** with the exact same math result.
- **Unaligned Expert Batches (`lab01`, `lab10`):** Uneven token counts per expert leave empty slots in fixed hardware tiles—wasting **43.3%** of grouped-matrix math (`lab01`) or **9.86%** padded tokens (`lab10`).
- **Tile-Aware Rounding & Overlap (`SonicMoE`, `lab10`, `lab01`):**
  - Hardware tile use: **90.14% → 98.46%**
  - Stored intermediate numbers (`activation memory`): **-45.0%**
  - Grouped-matrix math work cut: **1.77×**

### Speaker Notes (Slide 04)
An H100 chip runs 295.2 math steps in the time its main memory takes to send one byte (`lab01`). That balance ratio is called the roofline ridge. When one user asks for one reply word at batch size `M = 1`, the chip must load billions of stored weights from main memory (`HBM`) just to multiply each weight once. As a result, 99.7% of the math circuits sit idle, leaving only 0.3% active. Standard attention makes this worse: at 32,000 words, it writes a 2.0 GiB score table to main memory and reads it right back. Tiled attention (`FlashAttention`) keeps small blocks inside fast on-chip memory (`SRAM`) and updates running totals, cutting main-memory traffic 28.6× without changing the output. For Mixture-of-Experts layers, `SonicMoE` rounds expert token counts to match hardware tile widths and overlaps memory reads with math. That lifts tile use from 90.14% to 98.46%, cuts activation memory by 45.0%, and reduces grouped-matrix compute 1.77×.

---

## Slide 05 — Plane 1 Deep 5-Whys: When Fast Math Circuits Sit Idle

1. **Why 1 — Symptom:** Why is single-user reply generation slow on a fast chip? Because math circuits run far faster than main memory (`HBM`) can deliver stored weights—leaving H100 math use at **0.3%** at batch `M = 1` (`lab01`).
2. **Why 2 — Attention:** Why does standard attention add more waiting? Because writing and re-reading a full `N × N` score table (**2.0 GiB** at 32k words) adds repeated slow trips to main memory.
3. **Why 3 — Expert Tiles:** Why do sparse expert layers still waste cycles? Because uneven routing leaves half-empty hardware tiles—wasting **43.3%** of grouped-matrix math on zero-padding (`lab01`) or **9.86%** padded tokens (`lab10`).
4. **Why 4 — Causal Fix:** Why do on-chip tiling and tile-aware rounding remove the wait? Keeping blocks in fast on-chip memory (`SRAM`) cuts main-memory traffic **28.6×**, and rounding token counts to tile edges raises tile use **90.14% → 98.46%** while cutting activation memory **45.0%** (`lab10`).
5. **Why 5 — Physical Limit & Disproof Test:** Bottoms out in `waiting_or_movement`. **Disproof condition (`lab01`):** Once batch size reaches **`M >= 1024`** (**100%** math use) or short sequences already fit in on-chip cache, extra tiling adds **zero** wall-clock speed.

### Speaker Notes (Slide 05)
Every concept in this atlas follows a five-step Why-Ladder down to a physical limit, then names the exact condition that disproves it. Here is the disproof test for Plane 1: tiling and memory overlap only help while memory speed is the limit. In `lab01`, once the batch size reaches `M >= 1024`, math work per byte crosses the 295.2 FLOP/byte ridge and math circuits already run at 100%. At that point, or on short prompts that already fit in on-chip cache, complex tiled kernels give zero wall-clock gain. Measure which side of the roofline your workload sits on before writing custom kernels.

---

## Slide 06 — Plane 2A: The 240 GiB Past-Word Wall & Sparse Experts

![Plane 2 Sparse Architecture and Parallelism](../research/assets/illustrations/plane2_sparse_parallelism_25d.jpg)

**Core Question:** *Why can a smaller model still fill the chip's memory?* (`boundary_constraint`, `waiting_or_movement`)

- **128,000-Word History Memory (`KV cache`, `lab02`):**
  - Standard Multi-Head Attention (`MHA`): **240.0 GiB** per chat (**0** chats fit in a 40 GiB cache budget).
  - Compressed shared cache (`Multi-Head Latent Attention`, `MLA`): **8.44 GiB** (**28.4×** smaller; **56.89×** / `2.145 GiB` at 32k words in `lab11`).
  - Mixed local-window and linear attention (`Hybrid`): **3.05 GiB** (**13** concurrent 128k chats fit in 40 GiB).
- **Sparse Experts (`MoE`, `lab02`, `lab11`):**
  - Activates only 3B of 30B weights per word (**10.0×** fewer active math steps), yet all **55.9 GiB** of weights must still stay loaded in chip memory (`VRAM`).
  - Uneven word routing overloads one expert and slows the layer **2.31×** (`lab02`).
  - **Bias-only load balancing (`aux-loss-free`, `lab11`):** Balances experts without adding a competing loss penalty, cutting residual training error from **`0.16` → `3e-6`**.

### Speaker Notes (Slide 06)
Even after fixing kernel memory reads, long chats hit a hard memory limit. To avoid recomputing past words, models store per-word memory (`KV cache`). At 128,000 words, standard Multi-Head Attention (`MHA`) needs 240.0 GiB for one user, so zero chats fit in a 40 GiB budget (`lab02`). Multi-Head Latent Attention (`MLA`) compresses keys and values into a smaller shared list of numbers, cutting memory 28.4× down to 8.44 GiB. Hybrid local-window and linear attention drops it to 3.05 GiB, fitting 13 concurrent 128k chats. On the math side, Sparse Mixture-of-Experts (`MoE`) runs 10× fewer active math steps per word, but two limits remain: all 55.9 GiB of weights still sit in chip memory, and skewed routing slows the layer 2.31× (`lab02`). Adjusting routing bias directly without an extra loss penalty (`aux-loss-free`, `lab11`) balances experts while dropping residual objective error from 0.16 to 3e-6.

---

## Slide 07 — Plane 2B: Splitting Training Across Chips & Wire Limits

**Core Question:** *Why can adding more machines make training slower?* (`waiting_or_movement`, `boundary_constraint`)

- **Static Training Memory (`lab03`):** Training a 70B model stores **1,043.1 GiB** of weights, gradients, and optimizer numbers—far above one 80 GiB chip.
- **Splitting Stored State (`FSDP / ZeRO`, `lab03`):** Dividing static state across 64 chips drops per-chip memory from **1,043.1 GiB → 16.3 GiB/GPU** (fits inside 80 GiB `VRAM`).
- **Splitting One Layer Across 8 Chips (`Tensor Parallelism`, `TP=8`, `lab03`):**
  - Layer math time: **7.17 ms**
  - Over inside-server links (`NVLink`): **2.09 ms** sync time (stays math-bound)
  - Over between-server cables (`InfiniBand`): **18.79 ms** sync time (**2.62×** wait!)
- **Chaining Layers Across 8 Chips (`Pipeline Parallelism`, `PP=8`, `lab03`):**
  - 8 small batches (`M = 8`): **46.7%** idle startup/drain wait (`bubble`)
  - 64 small batches (`M = 64`): **9.9%** idle wait

### Speaker Notes (Slide 07)
Adding more GPUs can slow training down when communication takes longer than math. A 70-billion-weight model holds 1,043.1 GiB of static training state (`lab03`). Splitting that state across 64 GPUs with `FSDP` drops memory to 16.3 GiB per chip, fitting comfortably in 80 GiB. The costly mistake is splitting one layer across slow inter-server cables (`Tensor Parallelism`, `TP=8`). One layer needs 7.17 ms of math. Inside a single server over `NVLink`, syncing 8 GPUs takes 2.09 ms, so math stays busy. Across servers over `InfiniBand`, syncing takes 18.79 ms—a 2.62× stall where chips wait on cables. For chained layers (`Pipeline Parallelism`, `PP=8`), increasing in-flight microbatches from `M = 8` to `M = 64` cuts idle waiting from 46.7% to 9.9%. Match every split to the speed of the wire carrying it.

---

## Slide 08 — Plane 2C: Full-Life Model Sizing, Test-Time Checks & Matrix Updates

**Core Question:** *Why do teams train smaller models for longer?* (`sample_support`, `information`, `boundary_constraint`)

- **Total Training + Serving Cost (`lab04`, `lab12`):**
  - Training-only sizing (`Chinchilla`, `10B` at `D/N ≈ 69.9`) ignores 20T+ reply tokens.
  - Training a **`3B`** model longer (`D/N = 1560.2`) saves **2.16×** total training-plus-serving compute (`lab04`).
  - Training **`8B` on `15T` tokens** beats **`70B` at `20N`** by **1.15×** total lifecycle compute (`lab12`).
  - *Disproof (`lab04`):* Extra training loses its advantage if lifetime serving stays low (`<= 0.1T` tokens).
- **Repeated Data & 4-Bit Checked Serving (`lab04`, `lab09`):**
  - Repeating 1T unique tokens for 8 passes yields only **6.59T** effective tokens (**0.82** yield).
  - Storing weights in 4 bits (`W4A16`) lifts interactive chip use **21.7% → 86.7%**. Running multiple checked tries (`pass@k`) cuts cost per verified solve **12.9×** (`lab09`; drops to **60.3%** proxy pass rate if the checker is noisy).
- **Curvature-Aware Weight Updates (`Muon / MARS-M`, `lab04`, `lab13`):**
  - Equalizing update steps across matrix directions drops ill-conditioned loss from **`0.1492` → `0.0083`**.

### Speaker Notes (Slide 08)
Training-only scaling (`Chinchilla`) picks the model size that hits the lowest error for a fixed training budget. Real teams serve that model for tens of trillions of reply words. When you add training and serving compute together, `lab04` shows that training a smaller `3B` model longer saves 2.16× total compute over a `10B` Chinchilla model. Likewise, `lab12` shows `8B` trained on 15T tokens beats `70B` at `20N` by 1.15×. That advantage disappears if total serving stays below 0.1T tokens (`lab04`). Storing weights in 4 bits (`W4A16`) cuts memory traffic fourfold and lifts interactive chip use from 21.7% to 86.7% (`lab09`). Pairing a small model with multiple test-checked tries (`pass@k`) cuts cost per verified solve 12.9×, unless verifier noise grows. Watch two more limits: repeating 1T tokens for 8 epochs yields only 6.59T effective tokens, and flat scalar step sizes stall at 0.1492 loss where matrix optimizers (`Muon`, `MARS-M`) reach 0.0083 (`lab04`, `lab13`).

---

## Slide 09 — Plane 3: Why Reasoning Training Leaves 80% of Chips Idle

![Plane 3 Asynchronous RLVR Reasoning](../research/assets/illustrations/plane3_async_rlvr_25d.jpg)

**Core Question:** *Why is teaching a model to reason mostly a waiting problem?* (`waiting_or_movement`, `feedback_or_delay`, `sample_support`)

- **Lockstep Waiting Wall (`synchronous RLVR`, `lab05`):**
  - Average answer length: **3,172.5 tokens** · Single longest answer: **16,000 tokens**.
  - Every chip waits for the longest answer before updating weights: chips sit **80.2% idle**, and answer generation takes **99.2%** of step time.
- **Length Caps & Separate Workers (`async rollouts`, `lab05`):**
  - Capping trace length and separating answer generation from weight updates raises chip use to **55.3%** and speeds up training steps **3.91×**.
- **Zero Learning Signal in Group Scoring (`GRPO`, `lab05`):**
  - On very hard prompts (`p = 0.05`, `G = 8` tries), **66.3%** of groups have all 8 tries fail—leaving zero difference between tries and zero weight update.
  - Selecting medium-difficulty prompts (`p ≈ 0.45`) cuts zero-signal groups from **66.3% → 1.0%**.
- **Breakpoint:** If async workers lag too many weight versions behind, updates turn unstable; noisy checkers reward shortcuts (`incentive_or_proxy_gap`).

### Speaker Notes (Slide 09)
Teaching a model to solve verifiable tasks—like code or math problems checked by tests (`RLVR`)—runs into a severe waiting limit. In lockstep training, every chip finishes its answers and waits for the single longest trace before the weight update starts. In `lab05`, when the mean trace is 3,172.5 tokens and one straggler runs to 16,000 tokens, chips sit 80.2% idle and generation takes 99.2% of step time. Capping length and decoupling answer generation from weight updates (`async rollouts`) raises chip use to 55.3% and speeds up steps 3.91×. A second waste hides inside group scoring (`GRPO`, `G = 8`): when a prompt is so hard that all 8 tries fail (`p = 0.05`), every try gets the same zero score, wasting 66.3% of groups. Focusing compute on medium-difficulty prompts near `p ≈ 0.45` cuts wasted groups to 1.0%.

---

## Slide 10 — Plane 4: Why Reading a Long Prompt Stalls Every Active Chat

![Plane 4 Disaggregated Serving](../research/assets/illustrations/plane4_disaggregated_serving_25d.jpg)

**Core Question:** *Why does one long prompt make everyone else's chat pause?* (`waiting_or_movement`, `boundary_constraint`)

- **Shared-Chip Blocking (`colocated serving`, `lab06`):**
  - Reading a new prompt (`prefill`) uses heavy math in one **320 ms** burst. Writing reply words (`decode`) waits on memory and needs steady timing.
  - Running both on one chip spikes active users' worst-case word delay (`p99 ITL`) from **18.0 ms → 338.0 ms**.
- **Splitting Pools & Network Speed Limit (`lab06`):**
  - Over **400G RDMA:** Sending a 16,000-word cache takes **80.5 ms** → cuts `p99 ITL` **18.8×** back to **18.0 ms**.
  - Over **10G Ethernet:** Sending that same cache takes **3,221.2 ms** → router drops back to shared chips (`auto-collapse`).
- **Multi-Core Router (`services/router-go/`, `lab06`):**
  - A single-thread Python router (`GIL`) starves downstream GPUs by **62.5%**.
  - Our Go prefix-cache router delivers **2.43×** throughput (`>97k–100k` local mock routes/sec in `go test -race`) and pauses background `RLVR` leases the instant interactive traffic arrives.

### Speaker Notes (Slide 10)
Chat replies pause mid-sentence because reading a prompt (`prefill`) and writing one reply word (`decode`) have opposite hardware demands. Reading a long prompt occupies the chip's math units for a 320 ms burst. When active reply streams share that chip, their worst-case word delay (`p99 ITL`) jumps from 18.0 ms to 338.0 ms (`lab06`). Separating prompt reading and reply writing onto dedicated chip pools over 400G RDMA transfers a 16k-word KV cache in 80.5 ms, cutting word delay 18.8× back to 18.0 ms. Here is the physical limit: over 10G Ethernet, transferring that cache takes 3,221.2 ms—far slower than recomputing it—so our router automatically falls back to shared chips whenever transfer time exceeds prefill time. Also, never route high-rate GPU traffic through a single-threaded Python process (`GIL`): `lab06` shows 62.5% GPU starvation, whereas our Go router lifts throughput 2.43× and preempts idle-chip `RLVR` jobs atomically.

---

## Slide 11 — Plane 5: Multiplying Agent Errors & Layered Runtime Safety

![Plane 5 Agent Harness and Layered Safety](../research/assets/illustrations/plane5_harness_safety_25d.jpg)

**Core Question:** *Why do long agent jobs fail and single refusals break?* (`feedback_or_delay`, `information`, `incentive_or_proxy_gap`)

- **Multiplying Errors & Log Bloat (`lab07`):**
  - At 90% per-step success, a 20-step unchecked agent finishes cleanly only **12.2%** of the time (`0.9^20`) and sends **325,000** prompt tokens replaying raw tool logs.
  - Deterministic test checks + retries + short state summaries (`compaction`): **12.2% → 88.0%** success (**7.24×**), **325k → 50k** tokens (**6.5×** smaller), **40.9×** lower cost per verified solve.
- **Layered Safety & Open-Weight Tamper Resistance (`lab08`):**
  - Model refusal alone is bypassed **37.5%** of the time across jailbreak, encoding, retrieved-text injection, and tool probes.
  - Four runtime checks (`services/guardrails/`): **37.5% → 1.8%** bypass (**20.6×** cut).
  - On open weights, standard refusal training (`RLHF`) drops to **3.6%** survival after 50 fine-tuning steps; tamper-resistant training (`TAR`) holds **64.1%** at 200 steps (**10.6%** accuracy cost on normal tasks).
- **Honest Cost & Audit Custody:** Full retry + blocked-call cost with Wilson 95% confidence intervals (`app/backend/shadow_evaluator.py`) + write-once (`WORM`) and key-signed (`KMS`) custody contracts (`services/audit_retention/custody_adapters.py`).

### Speaker Notes (Slide 11)
At the top of the system, two concrete mechanisms cause agent failures. First, errors multiply across unchecked steps: 90% per-step reliability yields only 12.2% success across 20 open-loop steps (`0.9^20`), while replaying raw logs burns 325,000 prompt tokens (`lab07`). Adding automatic test checks, retries, and structured state summaries raises success 7.24× to 88.0%, cuts prompt tokens 6.5× to 50,000, and cuts cost per verified solve 40.9×. Second, safety cannot rely on model refusal alone. In `lab08`, base refusal fails 37.5% of synthetic probes. Stacking four runtime checks—input filtering, encoding checks, retrieved-text isolation, and tool allowlists—cuts bypass 20.6× to 1.8%. For open-weight releases, standard `RLHF` drops to 3.6% survival after 50 fine-tuning steps, whereas Tamper-Attack Resistance (`TAR`) holds 64.1% at 200 steps at a 10.6% benign accuracy cost. Shadow evaluation counts every retry and blocked call rather than hiding failed spend.

---

## Slide 12 — Hype vs. Measured Reality vs. Engineering Rule

| Common AI Marketing Claim | Measured First-Principles Reality | Engineering Rule to Ship By |
| :--- | :--- | :--- |
| **"More peak TFLOPS = faster chat"** | H100 uses **0.3%** of math circuits at `M = 1` (`295.2 FLOP/byte` ridge, `lab01`) | Cut memory bytes per word (`SRAM` tiling, `W4A16`, batching) before buying raw math speed. |
| **"Sparse MoE makes big models tiny in VRAM"** | Active math drops **10×**, yet all **55.9 GiB** of weights stay in `VRAM`; skew slows **2.31×** (`lab02`) | Budget chip memory for *all* expert weights and use bias-only balancing (`lab11`). |
| **"Always train at Chinchilla 20N"** | Over-trained `3B` saves **2.16×** total compute over 20T serving tokens (`lab04`) | Size models for *training + full serving life* whenever serving exceeds 0.1T tokens. |
| **"Split prefill & decode everywhere"** | Cuts `p99 ITL` **18.8×** on 400G RDMA (`80.5 ms`), stalls at **3,221.2 ms** on 10G (`lab06`) | Split pools only when `kv_transfer_ms < prefill_ms`; fall back to shared chips otherwise. |
| **"Model refusal + local hashes = safe audit"** | Base refusal bypassed **37.5%** (`lab08`); local SQLite hashes cannot stop rollback | Stack 4 runtime safety checks, count retry cost, and require external `WORM/KMS` custody. |

### Speaker Notes (Slide 12)
Use this table whenever you review a hardware pitch or system design. Every row compares a common claim against the numbers measured in `labs/lab01` through `lab13`. Peak math speed matters little when single-user replies use 0.3% of math circuits. Sparse experts cut active math, not total memory footprint. Training-only ratios misprice models served trillions of times. Splitting prompt reading from reply writing cuts tail delay 18.8× on 400G RDMA and breaks on 10G Ethernet. Model refusal and local log hashes never replace layered runtime checks and external write-once custody. Every rule on the right can be tested before spending money on hardware.

---

## Slide 13 — The AetherStack Reference Platform

Every plane maps to inspectable, tested services inside this repository:

- **Multi-Core Router (`services/router-go/`):** Non-GIL Go data plane with prefix-cache routing (`radix tree`), W3C `traceparent` IDs, real streaming `TTFT/TPOT` timing, non-blocking shadow mirroring, and instant preemption of background `RLVR` leases (`>97k–100k` local mock routes/sec).
- **Chip-Lease Controller (`services/orchestrator/`):** Lends idle Plane 4 serving chips to Plane 3 async `RLVR` jobs (`flywheel_daemon.py`, `server.py`, `vLLM/SGLang` metrics adapters) and yields immediately when user queues grow.
- **Four-Layer Safety Sidecar (`services/guardrails/`):** Runtime checks (`nemo_rails.py`, `sidecar.py`, `garak_probes.py`) for jailbreaks, hidden encodings, retrieved-text isolation, and tool allowlists.
- **Audit Retention & Custody (`services/audit_retention/`):** Create-only checkpoint publishing and `KMS`-signed envelopes (`custody_adapters.py`, `external_sink.py`) that block false durability claims on local storage.
- **Control Plane & Workbench (`app/backend/` + PostgreSQL 16 `RLS`):** FastAPI control plane (`main.py`, `shadow_evaluator.py`, `production_gates.py`, `oidc_review_bindings.py`) with per-tenant database Row-Level Security (`RLS`) and automatic circuit breakers.

### Speaker Notes (Slide 13)
Each plane in this talk maps to real code in this repository. `services/router-go/` implements the multi-core Go router with prefix-cache matching, W3C trace IDs, streaming token timing, shadow mirroring, and instant preemption of background training leases. `services/orchestrator/` lends idle serving GPUs to Plane 3 reasoning jobs only when interactive queues are empty. `services/guardrails/` runs the four-layer runtime sidecar and automated probe checks. `services/audit_retention/` defines write-once (`WORM`) and key-signed (`KMS`) custody contracts. `app/backend/` connects everything with PostgreSQL 16 Row-Level Security, tenant-scoped `OIDC` review bindings, and retry-attributed shadow evaluation with reversible circuit breakers.

---

## Slide 14 — Honest Trust Boundaries: What Synthetic Labs Never Authorize

Sound engineering separates **local math checks** from **production release**:

- **MML Meaning Review Gate:** All 12 concept packets stay `draft_awaiting_meaning_review` with **`claims_allowed: false`** until a human completes meaning review.
- **Synthetic Lab Scope:** `labs/lab01`–`lab13` are fixed-input Zero-GPU calculations—they verify equations and trade-offs, **not** live multi-node cluster guarantees.
- **Five External Release Gates (All Strictly `false`):**
  1. `data_rights_authorized: false` — Local tests never prove legal dataset rights.
  2. `held_out_execution_authorized: false` — Local probes never replace owner-run blind trials.
  3. `external_durability_verified: false` — Local SQLite hashes do not prove independent write-once storage.
  4. `anti_rollback_verified: false` — Self-signed logs cannot stop local rollback.
  5. `production_authorized: false` — Passing unit tests and dashboards never authorize live user traffic.

### Speaker Notes (Slide 14)
Honest engineering states plainly what its tests do not prove. Passing unit tests, clean dashboards, and deterministic Zero-GPU labs catch math and design errors early. They never authorize live traffic, legal data rights, or compliance audits. In `app/backend/production_gates.py`, all five external gates remain strictly `false` until real, independently run owner evidence exists: real enterprise `OIDC` identity, real owner-controlled `WORM` and `KMS` custody, and real blind held-out trials. Keeping `claims_allowed: false` and `production_authorized: false` as hard defaults stops local demos from being mistaken for production readiness.

---

## Slide 15 — The 5-Minute Operator Checklist

Five plain-language checks to run before buying chips or shipping an agent:

1. **Memory vs. Math Check (Plane 1):** *At our real serving batch size `M`, are chips waiting on memory bytes or math speed, and do `SRAM` tiling, `SonicMoE` rounding, or `W4A16` cut bytes per word?*
2. **Capacity & Lifetime Check (Plane 2):** *Does long-context `KV` memory fit our concurrent user target (`MLA`/hybrid), does `TP` stay inside `NVLink`, and is model size chosen for full serving volume?*
3. **Waiting & Signal Check (Plane 3):** *What share of `RLVR` GPU-hours sit idle waiting on long traces, and what share of `GRPO` groups produce zero learning signal?*
4. **Cable & Router Check (Plane 4):** *Is `kv_transfer_ms < prefill_ms` on our real network (with fallback on slow links), and is routing off the single-threaded Python `GIL`?*
5. **Checking & Custody Check (Plane 5):** *Do multi-step agents run deterministic tests with compacted context, full retry-attributed cost, 4 safety layers, and honest `false` release gates until external custody exists?*

### Speaker Notes (Slide 15)
Before approving a cluster purchase, model change, or agent launch, run these five checks—one per plane. First, check whether your real batch size is limited by memory speed or math speed. Second, verify long-context memory, keep Tensor Parallelism inside `NVLink`, and size the model for full serving volume. Third, measure `RLVR` straggler idle time and zero-signal group waste. Fourth, confirm your network moves `KV` caches faster than recomputing prompts, and keep request routing off the Python `GIL`. Fifth, verify agent steps with deterministic tests, count every retry dollar, stack four runtime safety layers, and keep release gates `false` until real external custody is verified.

---

## Slide 16 — Takeaways, Open Problems & Pinned References

### Three Core Takeaways
1. **Six physical limits govern every plane**—real speedups cut waiting, byte movement, memory cliffs, delayed checks, weak sample support, or proxy gaps.
2. **Planes reinforce each other**—`SRAM` tiling, `MLA`, `W4A16`, **400G** split serving, and test-checked compaction add up from silicon to agents.
3. **Honest boundaries protect teams**—repeatable Zero-GPU math speeds up design, while explicit `false` gates block premature production claims.

### Open Frontier Problems
- **Async `RLVR` Lag vs. Speed:** Keeping outdated async rollouts stable without bringing back lockstep waiting.
- **Open-Weight Tamper Resistance:** Cutting the **10.6%** normal-task accuracy cost while holding up under stronger white-box fine-tuning.
- **Low-Noise Checkers Beyond Code & Math:** Building reliable verifiers for open-ended tasks so compact `pass@k` keeps its **12.9×** cost advantage.

### Pinned Repository References
- **Master Atlas:** [`research/SOTA-LANDSCAPE-AND-PROBLEM-SOLUTION-ATLAS.md`](../research/SOTA-LANDSCAPE-AND-PROBLEM-SOLUTION-ATLAS.md)
- **Deep Surveys & Whitepaper:** `research/deep-surveys/` (12 SHA-256 pinned surveys) · `whitepaper/`
- **Fixed-Input Zero-GPU Labs:** `labs/lab01`–`lab13` (`python3 labs/run_all_labs.py`)
- **Illustrated Course Site & MML Briefs:** `site/unit-1.html`–`unit-8.html` · `mml/` (12 packets, `claims_allowed: false`)
- **Reference Services:** `services/router-go/`, `services/orchestrator/`, `services/guardrails/`, `services/audit_retention/`, `app/backend/`

### Speaker Notes (Slide 16)
To close: scaling AI from first principles means measuring six physical limits and designing all five planes together. Every number in this deck reproduces in seconds with zero GPUs via `python3 labs/run_all_labs.py`. Every topic is explained in plain language across the eight course units in `site/`, twelve deep surveys in `research/deep-surveys/`, and `whitepaper/`. Three hard open problems remain: bounding weight lag in async `RLVR`, lowering the benign accuracy cost of open-weight tamper resistance, and building low-noise verifiers beyond code and math. Thank you for listening.
