# From Slow Memory to Checked Agents: First-Principles Scalable AI

> **Conference Deck & Speaker Script** — Berkeley EE290 Scalable AI Research Atlas (`berkeley-ee290-scalable-ai-concepts-research`)
> **Interactive Deck:** [`slides/index.html`](./index.html) (16:9 widescreen, keyboard navigation, speaker notes drawer, overview grid, light/dark theme, offline print-to-PDF)
> **Governance & Evidence Boundary:** Every number in this deck comes from fixed-input Zero-GPU calculations (`labs/lab01`–`lab13`) and local surveys (`research/SOTA-LANDSCAPE-AND-PROBLEM-SOLUTION-ATLAS.md`). All 12 concept packets remain `draft_awaiting_meaning_review` with `claims_allowed: false`. All five external release gates—`data_rights_authorized`, `held_out_execution_authorized`, `external_durability_verified`, `anti_rollback_verified`, and `production_authorized`—remain strictly `false`.

---

## Slide 01 — Cover: From Slow Memory to Checked Agents

![Five-Plane Scalable AI System](../research/assets/illustrations/hero_five_plane_flywheel_25d.jpg)

**Subtitle:** Plain-English Guide to Why Fast AI Chips Wait, Why Memory Fills Up, and How Checked Systems Scale

### How Any AI Text System Works (Four Plain Steps)
1. **Split text into word pieces:** Breaks your message into short word pieces (`tokens`).
2. **Multiply by learned numbers:** Multiplies each piece against billions of stored learned numbers (`weights`).
3. **Save working notes:** Stores per-word notes so it never re-reads earlier text (`KV cache`).
4. **Write one piece at a time:** Picks and prints the next word piece, then repeats.

- **Deck Scope:** 5 Engineering Planes · 8 Illustrated Course Units · 12 Deep Surveys · 13 Fixed-Input Zero-GPU Labs
- **Core Rule:** Scaling AI is rarely a shortage of raw math speed. It is a chain of data-movement, memory-size, waiting, and checking limits.
- **Honest Status:** `claims_allowed: false` · `production_authorized: false` · Fixed-Input Zero-GPU Lab Evidence Only

### Speaker Notes (Slide 01)
Welcome, everyone. You do not need an AI hardware background for this talk. Every AI text system does four simple things. First, it splits your text into short word pieces. Second, it multiplies those pieces against billions of stored learned numbers. Third, it saves working notes on earlier word pieces so it does not re-read the whole chat. Fourth, it writes one reply word piece at a time. Every slowdown, memory cliff, and safety failure in modern AI comes directly from those four steps. Today we trace all five linked layers of an AI system—from chip memory wires up to multi-step software agents and audit logs. First, an honest boundary: every number in this deck comes from repeatable Zero-GPU calculations in `labs/lab01` through `lab13`, not live cluster measurements. All 12 concept packets keep `claims_allowed: false`, and all five external release gates keep `production_authorized: false`.

---

## Slide 02 — The Big Picture: Six Physical Limits Govern Every Plane

Every slowdown or failure across chips, training, reasoning, serving, and agents comes down to **six physical limits**:

1. **Waiting or Movement (`waiting_or_movement`)** — Moving stored numbers from main chip memory or over cables takes far longer than doing math (`0.3%` chip math active for one user, `lab01`; `80.2%` idle wait in reasoning training, `lab05`).
2. **Boundary Constraint (`boundary_constraint`)** — Fixed chip memory, finite working-note storage, and fixed math block widths create hard stops (`240.0 GiB` long-chat notes, `lab02`; `1,043.1 GiB` 70B training state, `lab03`).
3. **Feedback or Delay (`feedback_or_delay`)** — Skipping checks between steps multiplies small errors (`0.9^20 = 12.2%`, `lab07`), and delayed updates train on old learned numbers.
4. **Sample Support (`sample_support`)** — Repeating old training text adds less learning (`8 passes → 6.59T` effective word pieces, `lab04`), and impossible tasks give zero learning signal (`66.3%` wasted groups, `lab05`).
5. **Information (`information`)** — Raw tool logs bury useful facts inside **325,000** word pieces (`lab07`), and flat step sizes stall on uneven error slopes (`lab04`, `lab13`).
6. **Incentive or Proxy Gap (`incentive_or_proxy_gap`)** — Weak stand-in checks fail under pressure: refusal wording alone fails **37.5%** of probes (`lab08`), and local file hashes cannot prove external custody.

### Speaker Notes (Slide 02)
When someone claims a new AI method speeds things up without saying why, ask one plain question: which physical limit did it change? Every verified gain in this atlas removes or tightens one of six limits. First, waiting or movement: math circuits run much faster than memory wires or network cables can feed them. Second, boundary constraint: fixed chip memory fills up long before math speed runs out. Third, feedback or delay: skipping checks between steps lets small errors multiply across long jobs. Fourth, sample support: repeating the same training text or running tasks that always fail adds little or no learning. Fifth, information: dumping raw logs hides the few facts a model needs. Sixth, incentive or proxy gap: relying on a weak stand-in—such as refusal wording or local file hashes—breaks under real attacks or audits. Every slide ahead maps directly to these six limits.

---

## Slide 03 — The 5-Plane Closed System

How the five engineering planes connect the four basic AI steps into one closed loop:

- **Plane 1 — Chip Memory & Small-Block Math:** Cut slow main-memory trips (`28.6×` less traffic) and fill fixed hardware math blocks (`98.46%` fill, `lab01`, `lab10`).
- **Plane 2 — Compact Notes, Multi-Chip Splitting & Full-Life Sizing:** Shrink working-note memory (`28.4×`), match chip splits to wire speed, and size models for total serving volume (`lab02`–`lab04`, `lab09`, `lab11`–`lab13`).
- **Plane 3 — Independent Reasoning Workers:** Stop fast chips from waiting on the single longest answer (`3.91×` faster steps) and focus on medium-difficulty checked tasks (`lab05`).
- **Plane 4 — Separate Reader & Writer Chips + Fast Routing:** Separate prompt reading from word writing over fast **400G** links (`18.8×` lower delay) and lend idle chips back to Plane 3 (`lab06`, `services/router-go/`).
- **Plane 5 — Checked Agent Loop, Four Safety Checks & Audit Custody:** Summarize long logs, run automatic tests after each step, stack four safety checks, and feed verified failures back to Plane 3 (`lab07`, `lab08`, `services/guardrails/`, `services/audit_retention/`).

### Speaker Notes (Slide 03)
Here is the full map of the system. Read it as a closed loop, not five isolated silos. Plane 1 frees real chip speed by cutting wasted main-memory reads. Plane 2 uses that speed to train compact-memory models sized for their full serving life. Plane 3 teaches those models to pass automatic tests—such as code or math checks—without letting one long answer stall every other chip. Plane 4 keeps chat replies steady by separating prompt reading from word writing. When user demand drops, its Go router lends spare chips back to Plane 3 and reclaims them the instant users return. Plane 5 wraps the model in a test-checked loop with short summaries and four safety checks, then sends verified failure cases back into the next training round.

---

## Slide 04 — Plane 1: Why Fast Chips Sit Waiting on Memory

![Plane 1 Silicon Roofline and Kernel Tiling](../research/assets/illustrations/plane1_silicon_roofline_25d.jpg)

**Core Question:** *Why does a fast AI chip sit waiting?* (`waiting_or_movement`)

- **Math Speed vs. Memory Speed (`lab01`):** An H100 chip runs **295.2** math steps while its main chip memory (`HBM`) sends one byte.
- **Single-User Reply Stall (`lab01`):** Writing one word piece for one user (`M = 1`) loads billions of learned numbers once—leaving **99.7%** of math circuits idle (**0.3%** active).
- **Small-Block On-Chip Math (`FlashAttention`, `lab01`):** Standard 32,000-word attention writes a **2.0 GiB** score table to main memory; keeping small blocks in fast on-chip memory (`SRAM`) cuts main-memory traffic **28.6×**.
- **Aligned Expert Blocks (`SonicMoE`, `lab10`, `lab01`):**
  - Unaligned routing leaves empty zeros in fixed math blocks (**43.3%** wasted math in `lab01`; **9.86%** padded word pieces in `lab10`).
  - Rounding expert counts to block edges lifts block fill **90.14% → 98.46%**, cuts stored working numbers **45.0%**, and reduces grouped math work **1.77×**.

### Speaker Notes (Slide 04)
An H100 chip runs 295.2 math steps in the time its main chip memory (`HBM`) takes to send one byte (`lab01`). When one user asks for one reply word piece (`M = 1`), the chip loads billions of stored learned numbers just to multiply each number once. As a result, 99.7% of its math circuits sit idle, leaving only 0.3% active. Standard word-comparing attention makes this worse: at 32,000 words, it writes a 2.0 GiB score table to slow main memory and reads it right back. Small-block on-chip attention (`FlashAttention`) keeps small pieces inside fast on-chip memory (`SRAM`) and updates running totals, cutting main-memory traffic 28.6× with the exact same math result. For specialist-team models (`MoE`), `SonicMoE` rounds each specialist's word-piece count to match hardware block widths and overlaps memory reads with math. That lifts block fill from 90.14% to 98.46%, cuts stored working numbers by 45.0%, and reduces grouped math work 1.77×.

---

## Slide 05 — Plane 1 Deep 5-Whys: When Fast Math Circuits Sit Idle

1. **Why 1 — Symptom:** Single-user replies are slow because math circuits run far faster than main chip memory (`HBM`) delivers learned numbers—leaving H100 math active only **0.3%** at batch `M = 1` (`lab01`).
2. **Why 2 — Score Table:** Standard 32,000-word attention writes and re-reads a **2.0 GiB** word-pair score table in slow main memory on every layer.
3. **Why 3 — Empty Slots:** Uneven specialist routing leaves half-empty hardware math blocks—wasting **43.3%** of grouped math (`lab01`) or **9.86%** padded word pieces (`lab10`).
4. **Why 4 — Direct Fix:** Keeping small blocks in fast on-chip memory (`SRAM`) cuts main-memory traffic **28.6×**, while block-aligned rounding lifts block fill **90.14% → 98.46%** and cuts working numbers **45.0%** (`lab10`).
5. **Why 5 — Physical Limit & Disproof Test:** Bottoms out in `waiting_or_movement`. **Disproof (`lab01`):** Once batch size reaches **`M >= 1024`** (**100%** math active) or short prompts fit in on-chip memory, extra tiling gives **zero** wall-clock speedup.

### Speaker Notes (Slide 05)
Every concept in this atlas climbs a five-step Why-Ladder down to a physical limit, then states the exact test that disproves it. Here is the disproof test for Plane 1: small-block tiling and memory overlap only help while memory speed is the bottleneck. In `lab01`, once the batch size reaches `M >= 1024`, math work per byte crosses the 295.2 ratio and math circuits already run at 100%. At that point, or on short prompts that already fit in on-chip memory, complex tiled code gives zero wall-clock gain. Always measure whether your workload is waiting on memory or busy with math before writing custom chip code.

---

## Slide 06 — Plane 2A: The 240 GiB Working-Notes Wall & Sparse Specialists

![Plane 2 Sparse Architecture and Parallelism](../research/assets/illustrations/plane2_sparse_parallelism_25d.jpg)

**Core Question:** *Why can a smaller model still fill the chip's memory?* (`boundary_constraint`, `waiting_or_movement`)

- **128,000-Word Working Notes (`KV cache`, `lab02`):**
  - Standard separate notes (`MHA`): **240.0 GiB** per chat (**0** chats fit in a 40 GiB budget).
  - Shared compressed notes (`MLA`): **8.44 GiB** (**28.4×** smaller; **56.89×** / `2.145 GiB` at 32k words in `lab11`).
  - Mixed short-window + running-summary notes (`Hybrid`): **3.05 GiB** (**13** concurrent 128k chats fit in 40 GiB).
- **Sparse Specialist Sub-Models (`MoE`, `lab02`, `lab11`):**
  - Uses only 3B of 30B learned numbers per word piece (**10.0×** less active math), yet all **55.9 GiB** of learned numbers must stay loaded in chip memory (`VRAM`).
  - Uneven routing overloads one specialist and slows the layer **2.31×** (`lab02`).
  - **Bias-only load balancing (`aux-loss-free`, `lab11`):** Balances specialists without a competing penalty, cutting training error **`0.16` → `3e-6`**.

### Speaker Notes (Slide 06)
Even after fixing slow memory reads, long chats hit a hard storage wall. To avoid re-reading past text, models save working notes for every earlier word piece (`KV cache`). At 128,000 words, standard attention (`MHA`) needs 240.0 GiB for one chat, so zero chats fit in a 40 GiB budget (`lab02`). Shared compressed notes (`MLA`) shrink those notes into a smaller list, cutting memory 28.4× down to 8.44 GiB. Mixed short-window and running-summary attention drops it to 3.05 GiB, fitting 13 simultaneous 128k chats. On the math side, sparse specialist sub-models (`MoE`) run 10× less active math per word piece, but two limits remain: all 55.9 GiB of learned numbers still sit in chip memory, and uneven routing slows the layer 2.31× (`lab02`). Adjusting routing bias directly without an extra penalty (`aux-loss-free`, `lab11`) balances specialists while dropping training error from 0.16 to 3e-6.

---

## Slide 07 — Plane 2B: Splitting Training Across Chips & Cable Speed

**Core Question:** *Why can adding more machines make training slower?* (`waiting_or_movement`, `boundary_constraint`)

- **Full Training Memory (`lab03`):** Training a 70B model stores **1,043.1 GiB** of learned numbers, update slopes, and optimizer history—far above one 80 GiB chip.
- **Splitting Stored State (`FSDP`, `lab03`):** Dividing that state across 64 chips drops per-chip memory from **1,043.1 GiB → 16.3 GiB/GPU** (fits inside 80 GiB chip memory).
- **Splitting One Layer Across 8 Chips (`Tensor Parallelism`, `TP=8`, `lab03`):**
  - Layer math time: **7.17 ms**
  - Over fast inside-server links (`NVLink`): **2.09 ms** sync wait (chips stay busy)
  - Over slower between-server cables (`InfiniBand`): **18.79 ms** sync wait (**2.62×** stall!)
- **Chaining Layers Across 8 Chips (`Pipeline Parallelism`, `PP=8`, `lab03`):**
  - 8 small batches (`M = 8`): **46.7%** idle startup and finish wait (`bubble`)
  - 64 small batches (`M = 64`): **9.9%** idle wait

### Speaker Notes (Slide 07)
Adding more chips slows training down whenever sending numbers over cables takes longer than doing math. Training a 70-billion-number model requires 1,043.1 GiB of stored training state (`lab03`). Dividing that state across 64 chips (`FSDP`) drops memory to 16.3 GiB per chip, fitting comfortably inside 80 GiB. The costly mistake is splitting a single layer across slower cables between servers (`Tensor Parallelism`, `TP=8`). One layer needs 7.17 ms of math. Inside one server over fast links (`NVLink`), syncing 8 chips takes 2.09 ms, so math stays busy. Between servers over `InfiniBand`, syncing takes 18.79 ms—a 2.62× stall where chips wait on cables. For chained layers (`Pipeline Parallelism`, `PP=8`), feeding 64 small batches instead of 8 cuts idle waiting from 46.7% to 9.9%. Always match every chip split to the speed of the wire carrying it.

---

## Slide 08 — Plane 2C: Full-Life Sizing, Checked Retries & Matrix Updates

**Core Question:** *Why do teams train smaller models for longer?* (`sample_support`, `information`, `boundary_constraint`)

- **Total Training + Serving Work (`lab04`, `lab12`):**
  - Training-only sizing (`Chinchilla`, `10B` at `D/N ≈ 69.9`) ignores 20T+ future reply word pieces.
  - Training a **`3B`** model longer (`D/N = 1560.2`) saves **2.16×** total training-plus-serving work (`lab04`).
  - Training **`8B` on `15T` word pieces** beats **`70B` at `20N`** by **1.15×** total lifecycle work (`lab12`).
  - *Disproof (`lab04`):* Extra training loses its edge if total serving stays low (`<= 0.1T` word pieces).
- **Repeated Text & 4-Bit Checked Serving (`lab04`, `lab09`):**
  - Repeating 1T unique word pieces 8 times yields only **6.59T** effective word pieces (**0.82** yield).
  - Compact 4-bit learned numbers (`W4A16`) lift interactive chip use **21.7% → 86.7%**. Running multiple test-checked tries (`pass@k`) cuts cost per verified solve **12.9×** (`lab09`; drops to **60.3%** proxy pass rate if the checker is noisy).
- **Slope-Balanced Weight Updates (`Muon / MARS-M`, `lab04`, `lab13`):**
  - Balancing update steps across matrix directions drops uneven-slope error from **`0.1492` → `0.0083`**.

### Speaker Notes (Slide 08)
Training-only sizing (`Chinchilla`) picks the model size that hits the lowest error for a fixed training budget. Real teams serve that model for tens of trillions of reply word pieces. Counting training and serving work together, `lab04` shows training a smaller `3B` model longer saves 2.16× total compute over a `10B` training-only model. Likewise, `lab12` shows `8B` trained on 15T word pieces beats `70B` at `20N` by 1.15×. That advantage vanishes if total serving stays below 0.1T word pieces (`lab04`). Storing learned numbers in 4 bits (`W4A16`) cuts memory traffic fourfold and lifts interactive chip use from 21.7% to 86.7% (`lab09`). Pairing a small model with multiple test-checked tries (`pass@k`) cuts cost per verified solve 12.9×, unless checker noise grows. Watch two more limits: repeating 1T word pieces for 8 passes yields only 6.59T effective word pieces, and flat step sizes stall at 0.1492 error where matrix-direction updates (`Muon`, `MARS-M`) reach 0.0083 (`lab04`, `lab13`).

---

## Slide 09 — Plane 3: Why Reasoning Training Leaves 80% of Chips Idle

![Plane 3 Asynchronous RLVR Reasoning](../research/assets/illustrations/plane3_async_rlvr_25d.jpg)

**Core Question:** *Why is teaching a model to reason mostly a waiting problem?* (`waiting_or_movement`, `feedback_or_delay`, `sample_support`)

- **Lockstep Waiting Wall (`synchronous RLVR`, `lab05`):**
  - Average answer length: **3,172.5 word pieces** · Single longest answer: **16,000 word pieces**.
  - Every chip waits for the single longest answer before updating learned numbers: chips sit **80.2% idle**, and answer writing takes **99.2%** of step time.
- **Length Caps & Separate Workers (`async rollouts`, `lab05`):**
  - Capping answer length and separating answer writing from weight updates lifts chip use to **55.3%** and speeds up steps **3.91×**.
- **Zero Learning Signal in Group Scoring (`GRPO`, `lab05`):**
  - On very hard prompts (`p = 0.05`, `8` tries each), **66.3%** of groups have all 8 tries fail—leaving zero difference between tries and zero update.
  - Focusing on medium-difficulty prompts (`p ≈ 0.45`) cuts wasted groups from **66.3% → 1.0%**.
- **Breakpoint:** If answer workers lag too many weight versions behind, updates turn unstable; noisy checkers reward shortcuts (`incentive_or_proxy_gap`).

### Speaker Notes (Slide 09)
Teaching a model to solve tasks checked by automatic tests (`RLVR`) runs into a severe waiting limit. In lockstep training, every chip finishes its answers and waits for the single longest reply before updating learned numbers. In `lab05`, when the average reply is 3,172.5 word pieces and one straggler runs to 16,000 word pieces, chips sit 80.2% idle and writing answers takes 99.2% of step time. Capping length and separating answer writers from weight updaters raises chip use to 55.3% and speeds up training steps 3.91×. A second waste hides inside group scoring (`GRPO`, 8 tries): when a task is so hard that all 8 tries fail (`p = 0.05`), every try gets the same zero score, wasting 66.3% of groups. Focusing compute on medium-difficulty tasks near `p ≈ 0.45` cuts wasted groups to 1.0%.

---

## Slide 10 — Plane 4: Why Reading a Long Prompt Stalls Every Active Chat

![Plane 4 Disaggregated Serving](../research/assets/illustrations/plane4_disaggregated_serving_25d.jpg)

**Core Question:** *Why does one long prompt make everyone else's chat pause?* (`waiting_or_movement`, `boundary_constraint`)

- **Shared-Chip Blocking (`colocated serving`, `lab06`):**
  - Reading a new prompt (`prefill`) uses heavy math in one **320 ms** burst. Writing reply words (`decode`) waits on memory and needs steady timing.
  - Sharing one chip spikes active users' worst-case word gap (`p99 ITL`) from **18.0 ms → 338.0 ms**.
- **Separate Reader & Writer Pools + Cable Limit (`lab06`):**
  - Over **400G direct-memory links (`RDMA`):** Sending 16,000-word notes takes **80.5 ms** → cuts worst-case word gap **18.8×** back to **18.0 ms**.
  - Over **10G office cables (`Ethernet`):** Sending the same notes takes **3,221.2 ms** → router falls back to shared chips (`auto-collapse`).
- **Multi-Core Router (`services/router-go/`, `lab06`):**
  - A single-thread Python router (`GIL`) starves downstream chips by **62.5%**.
  - Our multi-core Go router lifts request rate **2.43×** (`>97k–100k` local mock routes/sec) and pauses background training leases the instant chat traffic arrives.

### Speaker Notes (Slide 10)
Chat replies pause mid-sentence because reading a new prompt (`prefill`) and writing one reply word (`decode`) have opposite chip demands. Reading a long prompt occupies math circuits for a 320 ms burst. When active chats share that chip, their worst-case gap between reply words (`p99 ITL`) jumps from 18.0 ms to 338.0 ms (`lab06`). Separating prompt readers and word writers onto dedicated pools over fast 400G direct-memory links (`RDMA`) transfers 16,000-word notes in 80.5 ms, cutting worst-case word delay 18.8× back to 18.0 ms. Here is the physical limit: over 10G office cables (`Ethernet`), transferring those notes takes 3,221.2 ms—far slower than re-reading the prompt—so our router automatically falls back to shared chips. Also, never route high-rate traffic through a single-thread Python process (`GIL`): `lab06` shows 62.5% chip starvation, whereas our multi-core Go router lifts request rate 2.43× and pauses idle-chip training jobs instantly.

---

## Slide 11 — Plane 5: Multiplying Agent Errors & Four Safety Checks

![Plane 5 Agent Harness and Layered Safety](../research/assets/illustrations/plane5_harness_safety_25d.jpg)

**Core Question:** *Why do long agent jobs fail and single refusals break?* (`feedback_or_delay`, `information`, `incentive_or_proxy_gap`)

- **Multiplying Errors & Raw Log Bloat (`lab07`):**
  - At 90% per-step success, a 20-step unchecked agent finishes cleanly only **12.2%** of the time (`0.9^20`) and sends **325,000** raw log word pieces.
  - Automatic test checks + retries + short state summaries (`compaction`): **12.2% → 88.0%** pass rate (**7.24×**), **325k → 50k** word pieces (**6.5×** shorter), **40.9×** lower cost per verified solve.
- **Four Runtime Safety Checks & Tamper-Resistant Weights (`lab08`):**
  - Model refusal alone is bypassed **37.5%** of the time across jailbreak, hidden-encoding, retrieved-text injection, and tool probes.
  - Four runtime checks (`services/guardrails/`): **37.5% → 1.8%** bypass (**20.6×** cut).
  - On open weights, standard refusal training (`RLHF`) drops to **3.6%** survival after 50 fine-tuning steps; tamper-resistant training (`TAR`) holds **64.1%** at 200 steps (**10.6%** normal-task accuracy cost).
- **Honest Cost & Audit Custody:** Full retry + blocked-call cost with Wilson 95% confidence intervals (`app/backend/shadow_evaluator.py`) + write-once (`WORM`) and key-signed (`KMS`) custody contracts (`services/audit_retention/custody_adapters.py`).

### Speaker Notes (Slide 11)
At the top of the system, two concrete mechanisms cause agent failures. First, errors multiply across unchecked steps: 90% per-step reliability yields only 12.2% success across 20 unchecked steps (`0.9^20`), while replaying raw logs burns 325,000 prompt word pieces (`lab07`). Adding automatic test checks, retries, and short state summaries raises success 7.24× to 88.0%, cuts prompt size 6.5× to 50,000 word pieces, and cuts cost per verified solve 40.9×. Second, safety cannot rely on model refusal alone. In `lab08`, base refusal fails 37.5% of synthetic probes. Stacking four runtime checks—input filtering, hidden-encoding checks, retrieved-text isolation, and tool allowlists—cuts bypass 20.6× to 1.8%. For open-weight models, standard refusal training (`RLHF`) drops to 3.6% survival after 50 fine-tuning steps, whereas tamper-resistant training (`TAR`) holds 64.1% at 200 steps for a 10.6% normal-task accuracy cost. Shadow evaluation counts every retry and blocked call rather than hiding failed spend.

---

## Slide 12 — Hype vs. Measured Reality vs. Engineering Rule

| Common AI Marketing Claim | Measured First-Principles Reality | Engineering Rule to Ship By |
| :--- | :--- | :--- |
| **"Faster peak math = faster chat"** | H100 uses **0.3%** of math circuits for one user (`295.2` math/byte ratio, `lab01`) | Cut memory bytes per word (on-chip tiling, 4-bit weights, batching) before buying peak math speed. |
| **"Sparse specialists fit huge models in tiny chip RAM"** | Active math drops **10×**, yet all **55.9 GiB** of weights stay in chip memory; skew slows **2.31×** (`lab02`) | Budget chip memory for *all* specialist weights and use bias-only balancing (`lab11`). |
| **"Always size models for training only (20N)"** | Smaller **3B** trained longer saves **2.16×** total work over 20T reply words (`lab04`) | Size models for *training + full serving life* whenever serving exceeds 0.1T word pieces. |
| **"Split prompt reading & word writing everywhere"** | Cuts worst-case word gap **18.8×** on 400G links (`80.5 ms`), stalls at **3,221.2 ms** on 10G (`lab06`) | Split pools only when note transfer time is faster than prompt reading; fall back to shared chips otherwise. |
| **"Model refusal + local hashes = safe audit"** | Base refusal bypassed **37.5%** (`lab08`); local file hashes cannot stop rollback | Stack 4 runtime safety checks, count retry cost, and require external write-once (`WORM`) + key-signed (`KMS`) custody. |

### Speaker Notes (Slide 12)
Use this table whenever you review a hardware pitch or system design. Every row compares a common claim against numbers measured in `labs/lab01` through `lab13`. Peak math speed matters little when single-user replies use 0.3% of math circuits. Sparse specialists cut active math, not total memory footprint. Training-only sizing misprices models served trillions of times. Splitting prompt reading from word writing cuts tail word delay 18.8× on 400G direct-memory links and breaks on 10G cables. Model refusal and local file hashes never replace four runtime safety checks and external write-once custody. Every rule on the right can be tested before spending money on hardware.

---

## Slide 13 — The AetherStack Reference Platform

Every plane maps to inspectable, tested services inside this repository:

- **Multi-Core Request Router (`services/router-go/`):** Parallel Go router (no single-thread Python lock) with shared-prefix cache matching, W3C request tracing, live first-word and per-word timing, shadow traffic mirroring, and instant pause of background training leases (`>97k–100k` local mock routes/sec).
- **Idle-Chip Lease Controller (`services/orchestrator/`):** Lends idle Plane 4 serving chips to Plane 3 reasoning jobs (`flywheel_daemon.py`, `server.py`, serving metrics adapters) and returns them the moment chat queues grow.
- **Four-Layer Safety Sidecar (`services/guardrails/`):** Runtime checks (`nemo_rails.py`, `sidecar.py`, `garak_probes.py`) for jailbreaks, hidden encodings, retrieved-text isolation, and tool allowlists.
- **Audit Retention & Custody (`services/audit_retention/`):** Create-only write-once (`WORM`) checkpoints and key-signed (`KMS`) envelopes (`custody_adapters.py`, `external_sink.py`) that block false durability claims on local storage.
- **Control Plane & Workbench (`app/backend/` + PostgreSQL 16):** FastAPI control plane (`main.py`, `shadow_evaluator.py`, `production_gates.py`, `oidc_review_bindings.py`) with per-tenant database row isolation (`RLS`) and automatic circuit breakers.

### Speaker Notes (Slide 13)
Each plane in this talk maps to real code in this repository. `services/router-go/` runs the multi-core Go router with shared-prefix cache matching, W3C trace IDs, live streaming word timing, shadow mirroring, and instant preemption of background training leases. `services/orchestrator/` lends idle serving chips to Plane 3 reasoning jobs only when user queues are empty. `services/guardrails/` runs the four-layer runtime safety sidecar and automated probe checks. `services/audit_retention/` defines write-once (`WORM`) and key-signed (`KMS`) custody contracts. `app/backend/` connects everything with PostgreSQL 16 per-tenant row isolation, signed human review bindings, and retry-counted shadow evaluation with automatic circuit breakers.

---

## Slide 14 — Honest Trust Boundaries: What Synthetic Labs Never Authorize

Sound engineering separates **local math checks** from **production release**:

- **Human Meaning Review Gate:** All 12 concept packets stay `draft_awaiting_meaning_review` with **`claims_allowed: false`** until a human completes meaning review.
- **Synthetic Lab Scope:** `labs/lab01`–`lab13` are fixed-input Zero-GPU calculations—they verify equations and trade-offs, **not** live multi-node cluster guarantees.
- **Five External Release Gates (All Strictly `false`):**
  1. `data_rights_authorized: false` — Local tests never prove legal dataset rights.
  2. `held_out_execution_authorized: false` — Local probes never replace owner-run blind trials.
  3. `external_durability_verified: false` — Local file hashes do not prove independent write-once storage.
  4. `anti_rollback_verified: false` — Self-signed logs cannot stop local rollback.
  5. `production_authorized: false` — Passing unit tests and dashboards never authorize live user traffic.

### Speaker Notes (Slide 14)
Honest engineering states plainly what its tests do not prove. Passing unit tests, clean dashboards, and repeatable Zero-GPU labs catch math and design errors early. They never authorize live traffic, legal data rights, or compliance audits. In `app/backend/production_gates.py`, all five external gates remain strictly `false` until real, independently run owner evidence exists: real enterprise sign-in identity, real owner-controlled write-once storage and signing keys, and real blind held-out trials. Keeping `claims_allowed: false` and `production_authorized: false` as hard defaults stops local demos from being mistaken for production readiness.

---

## Slide 15 — The 5-Minute Operator Checklist

Five plain-language checks to run before buying chips or shipping an agent:

1. **Memory vs. Math Check (Plane 1):** *At our real serving batch size, are chips waiting on memory bytes or math speed, and do on-chip tiling, block rounding, or 4-bit weights cut bytes per word?*
2. **Capacity & Lifetime Check (Plane 2):** *Do long-chat working notes fit our concurrent user target, do layer splits stay inside fast server links, and is model size priced over full serving volume?*
3. **Waiting & Signal Check (Plane 3):** *What share of reasoning training hours sit idle waiting on long answers, and what share of try groups produce zero learning signal?*
4. **Cable & Router Check (Plane 4):** *Does our network send working notes faster than re-reading prompts (with shared-chip fallback on slow links), and is routing off single-thread Python?*
5. **Checking & Custody Check (Plane 5):** *Do multi-step agents run automatic tests with short summaries, full retry-counted cost, 4 safety checks, and honest `false` gates until external custody exists?*

### Speaker Notes (Slide 15)
Before approving a cluster purchase, model change, or agent launch, run these five checks—one per plane. First, check whether your real batch size is waiting on memory speed or busy with math. Second, verify long-chat note capacity, keep single-layer splits inside fast server links, and size the model for full serving volume. Third, measure straggler idle time and zero-signal group waste in reasoning training. Fourth, confirm your network moves working notes faster than re-reading prompts, and keep routing off single-thread Python. Fifth, check agent steps with automatic tests, count every retry dollar, stack four runtime safety checks, and keep release gates `false` until real external custody is verified.

---

## Slide 16 — Takeaways, Open Problems & Pinned References

### Three Core Takeaways
1. **Six physical limits govern every plane**—real speedups cut waiting, byte movement, memory cliffs, delayed checks, weak sample support, or proxy gaps.
2. **Planes reinforce each other**—on-chip tiling, compressed working notes, 4-bit weights, fast **400G** split serving, and test-checked summaries add up from silicon to agents.
3. **Honest boundaries protect teams**—repeatable Zero-GPU math speeds up design, while explicit `false` gates block premature production claims.

### Open Frontier Problems
- **Independent Worker Lag vs. Speed:** Keeping outdated reasoning answers stable without bringing back lockstep waiting.
- **Open-Weight Tamper Resistance:** Cutting the **10.6%** normal-task accuracy cost while holding up under stronger fine-tuning attacks.
- **Low-Noise Checkers Beyond Code & Math:** Building reliable automatic verifiers for open-ended tasks so compact checked retries keep their **12.9×** cost advantage.

### Pinned Repository References
- **Master Atlas:** [`research/SOTA-LANDSCAPE-AND-PROBLEM-SOLUTION-ATLAS.md`](../research/SOTA-LANDSCAPE-AND-PROBLEM-SOLUTION-ATLAS.md)
- **Deep Surveys & Whitepaper:** `research/deep-surveys/` (12 SHA-256 pinned surveys) · `whitepaper/`
- **Fixed-Input Zero-GPU Labs:** `labs/lab01`–`lab13` (`python3 labs/run_all_labs.py`)
- **Illustrated Course Site & Concept Packets:** `site/unit-1.html`–`unit-8.html` · `mml/` (12 packets, `claims_allowed: false`)
- **Reference Services:** `services/router-go/`, `services/orchestrator/`, `services/guardrails/`, `services/audit_retention/`, `app/backend/`

### Speaker Notes (Slide 16)
To close: scaling AI from first principles means measuring six physical limits and designing all five planes together. Every number in this deck reproduces in seconds with zero GPUs via `python3 labs/run_all_labs.py`. Every topic is explained in plain language across the eight course units in `site/`, twelve deep surveys in `research/deep-surveys/`, and `whitepaper/`. Three hard open problems remain: bounding weight lag in independent reasoning workers, lowering the normal-task accuracy cost of open-weight tamper resistance, and building low-noise automatic checkers beyond code and math. Thank you for listening.
