# Physical Bottlenecks Shift AI Value From Raw Word Pieces to Verified Outcomes (2026–2031)

> **Governance & Evidence Boundary**
> - `review_status: draft_awaiting_meaning_review`
> - `claims_allowed: false`
> - `production_authorized: false`
> - **Evidence Scope:** Every numeric ratio in this analysis comes from verified Zero-GPU models (`lab01`–`lab13`) in `data/exports/lab-verification-results.json`.
> - **Projection Scope:** All 2026–2031 statements are engineering projections tied to physical limits. This document contains zero invented market sizes, dollar revenue forecasts, or unverified commercial claims.

---

## Physical Hardware Limits Dictate Where Engineering Effort and Budget Move Next

AI systems run on physical chips, memory pools, network cables, and automated checkers. Every cost and delay comes from a physical limit. When hardware speeds change unevenly, engineering bottlenecks shift from one layer to another.

This analysis maps two things across all five engineering planes:

1. **Engineering trajectory (2026–2031):** Where each plane is headed as memory, cable, and checking limits tighten.
2. **Commercial value capture:** Which budget leaks buyers pay to fix today, and where independent software beats cloud providers.

Every concept below uses everyday words first. Short technical names appear in parentheses only after the plain physical meaning is clear.

---

## Five-Plane Engineering Trajectory: How Physical Limits Tighten Over the Next 3–5 Years

*All trajectories below are engineering projections derived from the six fundamental limits verified in `lab01`–`lab13`.*

### Low-Precision Weights and Block-Aligned Math Routines Attack the Single-User Memory Wall

**Plane 1 — Verified Baseline Today (`lab01`, `lab09`, `lab10`; limit: `waiting_or_movement`):**
Modern graphics chips multiply numbers far faster than main memory delivers bytes. On an H100 chip, math circuits need **295.2 math steps per byte** to stay busy (`lab01`). Writing one word for one user leaves **99.7%** of math circuits idle (`0.3%` active in `lab01`). Block-by-block scratch memory math keeps quadratic score tables on chip instead of crossing slow memory wires (`lab01`). Uneven specialist grouping still wastes **43.3%** of grouped math on zeros (`lab01`) and pads **9.86%** of routed word pieces (`lab10`).

**Engineering Projection (2026–2031):**
- **Low-bit stored numbers become standard (`FP4` / 4-bit weights):** Storing each learned number in 4 bits instead of 16 bits moves four times fewer bytes. In `lab09`, 4-bit weights cut the active-use batch threshold **4×** (`295.2` down to `73.8` word pieces). At a 64-user batch, chip active use rises from **21.7%** to **86.7%** (`lab09`).
- **On-chip memory stacking grows:** Chip makers place faster memory closer to math circuits to shorten electrical travel paths. Even with stacked memory, math speed still grows faster than off-chip wire speed.
- **Hardware-software routine co-design replaces generic math libraries:** Teams write custom block-aligned routines directly for each chip layout. Rounding word counts to hardware block sizes removes empty zero-padding before math starts (`lab10`).

**Physical Limit That Remains:**
Moving electrical bits across memory banks always costs more time and energy than local transistor math (`waiting_or_movement`).

---

### Ultra-Sparse Specialists, Compressed Chat Notes, and Serving-First Sizing Redefine Model Scale

**Plane 2 — Verified Baseline Today (`lab02`, `lab03`, `lab04`, `lab11`, `lab12`, `lab13`; limits: `boundary_constraint`, `waiting_or_movement`, `sample_support`):**

A 30-billion-weight specialist model (**Mixture-of-Experts**, or MoE) activates 3 billion weights per word (`10.0×` less math). Yet all **55.9 GiB** of weights stay in chip memory, and uneven traffic causes **2.31×** slowdowns (`lab02`). Full saved word notes (**KV Cache**) consume **240.0 GiB** per 128,000-word chat (`lab02`). Compressed saved notes (**MLA**) project per-head notes into one low-rank shared vector before saving, freeing memory for concurrent long chats (`lab02`, `lab11`). Hybrid layer mixes shrink saved history further to **3.05 GiB** (`lab02`).

Across multi-chip clusters, dividing training tables across 64 chips (**FSDP**) cuts memory from **1,043.1 GiB** to **16.3 GiB/chip** (`lab03`). Splitting one layer across servers makes cross-server cable waits exceed layer math time, whereas intra-server wires finish inside the box (`lab03`). Over a 20-trillion-word serving life, smaller models trained on more text read far fewer weights per served word (`lab04`, `lab12`).

**Engineering Projection (2026–2031):**
- **Ultra-sparse specialist routing:** Future models store hundreds of tiny specialist sub-models and activate only a small fraction per word. Bias-based load balancing keeps routing even without distorting word prediction (`lab11`).
- **Compressed conversation history becomes mandatory:** Full uncompressed word notes vanish on long-context workloads. Compressed notes (`MLA`) and hybrid fixed-state layers become the default way to fit concurrent users inside fixed chip memory.
- **Optical server-to-server links narrow the cluster cliff:** Faster light-based cables raise byte transfer speed between racks. Even so, wires inside one server still beat cross-rack links, keeping fine-grained layer splits local (`lab03`).
- **Serving-first model sizing:** Teams routinely train smaller models far past traditional 20-words-per-weight rules to shrink lifetime serving bills (`lab04`, `lab12`).

**Physical Limit That Remains:**
Chip memory capacity is finite (`boundary_constraint`), and unique high-quality human text is finite (`sample_support`).

---

### Asynchronous Practice Workers and Broad Domain Checkers Eliminate Straggler Reasoning Idle Time

**Plane 3 — Verified Baseline Today (`lab05`; limits: `feedback_or_delay`, `waiting_or_movement`, `sample_support`):**

Teaching a model to reason with pass/fail tests (**RLVR**) spends **99.2%** of step wall-clock time generating practice answers (`lab05`). In lockstep training, every finished chip sits idle waiting for the single longest heavy-tail reasoning trace to finish (`lab05`). Decoupling practice workers and capping runaway lengths removes straggler waits so step time tracks average trace length (`lab05`). Sending overly hard questions (`5%` pass rate) wastes **66.3%** of 8-try groups with zero pass/fail contrast. Selecting mid-difficulty questions (`45%` pass rate) drops zero-contrast waste to **1.0%** (`lab05`).

**Engineering Projection (2026–2031):**
- **Automated checkers expand beyond code and math:** Today, automated pass/fail checks work best on unit-tested code and math proofs. Over the next 3–5 years, teams build deterministic checkers for spreadsheets, database queries (`SQL`), hardware circuit designs, API workflows, and formal proofs.
- **Asynchronous worker pools replace lockstep training:** Practice generation and weight updates run on separate server pools. Completed answers stream into update queues as soon as they finish, eliminating straggler waits (`lab05`).
- **Live difficulty routing becomes automatic:** Training schedulers measure pass rates continuously and drop questions that are too easy or too hard. This keeps group-contrast waste near **1.0%** (`lab05`).

**Physical Limit That Remains:**
Any task without a fast, objective pass/fail checker still suffers from late or noisy feedback (`feedback_or_delay`).

---

### Split Read/Write Pools and Shared Cluster Caches Become the Default Serving Layout

**Plane 4 — Verified Baseline Today (`lab06`; limits: `waiting_or_movement`, `boundary_constraint`):**

Reading a long prompt is heavy math; writing reply words is memory-bound. Sharing one chip freezes live typing whenever a long prompt arrives, creating severe head-of-line queueing stalls (`lab06`). Splitting prompt-reading and word-writing pools isolates live reply pacing from incoming prompt bursts (`lab06`). Moving **4.03 GB** of saved word notes takes **80.5 ms** over fast 400G links (`RDMA`), beating prompt recomputation. Over slow 10G cables, the same transfer takes **3,221.2 ms** and breaks split serving (`lab06`). Meanwhile, single-core Python routers hit an interpreter-lock ceiling and starve chips, whereas multi-core non-blocking routing keeps every chip fed (`lab06`).

**Engineering Projection (2026–2031):**
- **Split prompt-reading and word-writing pools become the default datacenter layout:** Almost all large-scale serving clusters separate heavy prompt readers from fast reply writers.
- **Shared memory caches span across servers:** Repeated system prompts, codebases, and company documents stay stored in shared cluster memory pools. New requests reuse those saved word notes instead of re-reading them from word one.
- **Multi-core non-blocking routers manage link-aware fallback:** Compiled routers (such as Go or Rust) monitor cable speed continuously. When cross-server links slow down, routers automatically collapse traffic back onto local chips (`lab06`).

**Physical Limit That Remains:**
Split serving works only when transferring saved word notes takes less time than re-reading the prompt (`waiting_or_movement`).

---

### Verified-Outcome Billing, Automated Log Trimming, and External Custody Anchor Production Agents

**Plane 5 — Verified Baseline Today (`lab07`, `lab08`; limits: `feedback_or_delay`, `information`, `incentive_or_proxy_gap`):**

A 20-step tool loop with 90% per-step reliability fails **87.8%** of the time when unchecked (`12.2%` success in `lab07`). Replaying raw tool logs across 20 turns grows prompt volume quadratically and burns **325,000 prompt word pieces** (`lab07`). Adding step-level tests catches bad steps before errors compound, and trimming logs keeps prompt size bounded (`lab07`). Combined, step checks plus log trimming eliminate repeated failed rollouts and redundant prompt re-reading (`lab07`).

On safety, built-in model refusal averages a **37.5%** bypass rate across four synthetic attack vectors (`lab08`). Four independent runtime safety checks multiply defense layers so an attacker must defeat every check in series (`lab08`). Standard open-weight refusal falls to **3.6%** survival after 50 fine-tuning steps. Tamper-resistant training (**TAR**) holds **64.1%** survival at 200 steps at a **10.6%** normal-task accuracy cost (`lab08`).

**Engineering Projection (2026–2031):**
- **Billing shifts from raw word pieces to verified solved tasks:** Buyers stop paying blindly for failed retry loops and bloated logs. Contracts tie payment to tasks that pass objective checks.
- **Automated context trimming becomes built-in infrastructure:** Every serious agent framework compresses raw terminal logs and file dumps into compact structured state after each step (`lab07`).
- **Runtime safety sidecars run outside the model:** Security teams enforce input screening, encoding cleanup, document quarantine, and strict tool allowlists in separate software processes (`lab08`).
- **Independent external audit custody becomes a compliance baseline:** Regulated buyers require append-only write-once storage (**WORM**) signed by tenant-owned keys (**KMS**). Self-signed local hashes fail external audits.

**Physical Limit That Remains:**
A single word predictor cannot separate trusted rules from untrusted text on its own (`incentive_or_proxy_gap`). Unchecked multi-step loops always decay exponentially (`feedback_or_delay`).

---

### Cross-Plane Summary: Today's Verified Bottlenecks vs. 2026–2031 Engineering Trajectories

| Plane | Today's Bottleneck (Pinned Labs) | 2026–2031 Engineering Projection | Governing Physical Limit |
| :--- | :--- | :--- | :--- |
| **Plane 1: Chip Math & Memory** | `295.2 ops/byte` wall; `0.3%` single-user active use (`lab01`) | 4-bit weights (`73.8` batch threshold), stacked memory, block-aligned kernels (`lab09`, `lab10`) | `waiting_or_movement` |
| **Plane 2: Sparse & Parallel** | `240.0 GiB` KV bloat; cross-server layer-split cable stalls (`lab02`, `lab03`) | Ultra-sparse specialists, low-rank `MLA`/hybrid notes, optical links, serving-first sizing (`lab04`) | `boundary_constraint`, `sample_support` |
| **Plane 3: Checkable Training** | Heavy-tail straggler idle wait; `66.3%` zero-contrast batch waste (`lab05`) | Async worker pools with length caps, broader domain checkers, live difficulty routing | `feedback_or_delay`, `waiting_or_movement` |
| **Plane 4: Split Serving** | `338.0 ms` head-of-line tail wait; single-core router chip starvation (`lab06`) | Standard split pools over fast links, cluster-wide shared note caches, multi-core routing | `waiting_or_movement`, `boundary_constraint` |
| **Plane 5: Harness & Safety** | `87.8%` 20-step failure; `37.5%` base refusal bypass (`lab07`, `lab08`) | Verified-outcome billing, step checks + log trimming, 4-layer runtime sidecars, `WORM`/`KMS` custody | `feedback_or_delay`, `incentive_or_proxy_gap` |

---

## 5-Whys Chain: Why AI Commercial Value Shifts From Raw Word Pieces to Verified Outcomes

1. **Why 1:** Why do enterprise buyers stop chasing cheaper per-word-piece pricing over the next 3–5 years?
   *Because an unchecked 20-step agent workflow fails **87.8%** of the time and replays **325,000 word pieces** of raw logs (`lab07`).*
2. **Why 2:** Why does a 20% discount on raw word pieces barely shrink the real bill?
   *Cutting unit price by 20% lowers total spend by only **1.25×**, while failed retries still force buyers to pay for eight broken runs.*
3. **Why 3:** Why do step checks and log trimming beat raw word-piece discounts by an order of magnitude?
   *Step checks stop exponential error compounding across turns, and log trimming removes quadratic prompt replay across every retry (`lab07`).*
4. **Why 4:** Why do cloud model vendors struggle to capture all of this verified-outcome value alone?
   *Per-word-piece billing rewards verbose retry loops, and regulated buyers reject vendor-owned logs when proving compliance across multiple models.*
5. **Why 5 (Fundamental Limits):** **`feedback_or_delay`** (unchecked steps multiply failure) and **`incentive_or_proxy_gap`** (raw word counts and vendor logs diverge from verified outcomes).

---

## Commercial Opportunities Accrue Wherever Software Plugs Measurable Budget and Trust Leaks

### Four Measurable Budget Leaks Drive Enterprise AI Spend Today

Enterprise engineering teams rarely run out of raw model intelligence first. They run out of budget, latency headroom, and audit trust because of four measurable leaks:

1. **Failed retries multiplying word-piece bills (`lab07`):** An unchecked 20-step workflow fails **87.8%** of the time and replays **325,000 word pieces** of raw logs. Buyers pay for eight failed runs to get one working result.
2. **Memory-bound idle chips (`lab01`, `lab09`):** Small-batch 16-bit reply generation leaves **99.7%** (batch 1) to **78.3%** (batch 64) of paid chip math circuits idle.
3. **Tail-latency timeouts (`lab06`):** Mixing prompt reads with live replies causes severe head-of-line queueing stalls (`338.0 ms` tail wait). Single-core host routers starve paid downstream chips.
4. **Unverified agent edits and single-layer safety gaps (`lab08`):** Built-in refusal fails **37.5%** of synthetic attack probes. One bad tool call or hidden document instruction creates incident costs that wipe out software savings.

---

### Independent Software Platforms Beat Cloud Hyperscalers Where Vendor Incentives Conflict

Large cloud providers own massive chip fleets and proprietary models. Yet independent software platforms hold structural advantages in four areas where cloud incentives conflict with buyer needs:

1. **Cross-model policy and safety evaluation:** A single model vendor has an incentive to grade its own model favorably. Independent platforms test open weights and hosted APIs under one neutral rubric and one runtime safety sidecar.
2. **Tenant-owned external audit custody (`WORM` / `KMS`):** Regulated buyers cannot rely on a model vendor's internal logs to prove compliance. Independent custody adapters write append-only checkpoints into the buyer's own write-once storage signed by the buyer's own keys.
3. **Neutral cost-per-solved-task measurement:** Cloud dashboards bill per raw word piece and hide retry multipliers. Independent evaluators attribute every failed retry, blocked call, and replayed log to the final verified outcome.
4. **Hybrid multi-cloud and link-aware routing:** Cloud providers lock workloads onto one vendor's network and model catalog. Independent multi-core routers shift traffic across regions, fall back cleanly on slow cables (`lab06`), and mix compact open models with frontier APIs.

---

### Why Checked Multi-Step Harnesses Collapse Real Solve Cost and Shift AI to Verified-Outcome Billing

Today, AI vendors charge per million word pieces (**per-token pricing**). That pricing rewards verbose retries and bloated prompts. When a model fails and loops five times, the vendor earns five times more revenue.

Over the next 3–5 years, commercial buyers will push toward **per-verified-outcome pricing**. The unit-economics formula explains why harness engineering beats raw word-piece discounts by an order of magnitude:

```text
Cost per Verified Outcome = (Prompt Words + Reply Words) × Price per Word / Task Success Rate
```

Compare two improvements on the 20-step workflow verified in `lab07`:

- **Path A (20% cheaper word-piece price, unchanged agent loop):**
  Cutting unit word price by **20%** lowers the bill by only **1.25×**. The loop still fails **87.8%** of the time and replays **325,000 word pieces** per run.
- **Path B (Same word-piece price, step checks + log trimming from `lab07`):**
  Step checks raise task success from **12.2%** to **88.0%** by catching errors before they compound. Log trimming replaces raw logs with compact state, shrinking prompt volume from **325,000** to **50,000** word pieces (`lab07`).

**Commercial takeaway:** Eliminating compounding retries and quadratic log replay slashes cost per solved task far more than a **20%** unit-price discount. Independent platforms that cut retries and trim state capture value that raw price wars cannot match.

---

### Five Commercial Product Wedges and a Unified Control Plane Map Every Plane to a Buyer

Each engineering plane creates a distinct software product wedge. Every commercial thesis below names its target buyer and the exact condition that would disprove it.

| Plane | Commercial Product Wedge | Target Buyer Persona | Verified Mechanism Anchor | What Would Disprove This Thesis |
| :--- | :--- | :--- | :--- | :--- |
| **Plane 1** | **Block-Aligned 4-Bit Kernel Compiler:** Auto-packs weights to 4 bits and rounds specialist batches to chip block sizes without custom hardware code. | Inference Infrastructure Lead at AI-native SaaS companies | `295.2 → 73.8` batch threshold (`lab09`); `43.3%` zero-padding cut (`lab01`, `lab10`) | Chip makers bundle zero-config, open-source 4-bit block compilers that match custom kernels across all model shapes. |
| **Plane 2** | **Memory-Budgeted Model & KV Optimizer:** Compresses saved word notes (`MLA`/hybrid) and selects serving-optimal model sizes before training starts. | VP of ML Engineering running high-volume serving fleets | Low-rank `MLA` note compression (`lab02`, `lab11`); serving-first lifecycle sizing (`lab04`) | Frontier open-weight releases ship with built-in compressed notes and pre-sized small variants that cover every enterprise workload. |
| **Plane 3** | **Domain Verifier & Async RLVR Studio:** Provides sandboxed pass/fail checkers for SQL, spreadsheets, and internal APIs with asynchronous worker scheduling. | Head of Applied AI at vertical software firms (finance, legal, EDA) | Decoupled straggler removal; `66.3% → 1.0%` zero-contrast waste cut (`lab05`) | General base models solve vertical domain tasks on the first try without domain-specific pass/fail fine-tuning. |
| **Plane 4** | **Link-Aware Multi-Core Serving Router:** Non-blocking Go/Rust router that splits prompt/reply pools on fast links, shares note caches, and auto-collapses on slow cables. | Platform Engineering / SRE Director running hybrid GPU clusters | Head-of-line stall isolation on 400G; multi-core host dispatch (`lab06`) | Standard open-source serving engines absorb link-aware split routing and multi-cloud cache sharing cleanly out of the box. |
| **Plane 5** | **Verified Agent Harness & Runtime Safety Sidecar:** Enforces step checks, state compaction, 4-layer runtime safety, and tenant-owned `WORM`/`KMS` audit custody. | Chief Information Security Officer (CISO) & VP of Engineering | Compounding-error + log-replay cut (`lab07`); 4-layer defense in series (`lab08`) | Base models eliminate multi-step compounding errors and prompt injection internally without external permission boundaries. |
| **Unified Control Plane** | **Cross-Plane Outcome & Custody OS:** Unifies neutral cost-per-solved-task tracking, shadow A/B rollback gates, and cross-model policy enforcement across all five planes. | CTO / Enterprise AI Governance Committee | Full `lab01`–`lab13` stack + `shadow_evaluator.py` + `custody_adapters.py` | Enterprises standardize on a single cloud hyperscaler and accept vendor-owned logs and per-token billing indefinitely. |

---

## Strict Trust Boundaries Keep Every Projection and Commercial Thesis Gated

All engineering projections and commercial theses in this document remain strictly gated:

- `review_status: draft_awaiting_meaning_review`
- `claims_allowed: false`
- `production_authorized: false`
- `data_rights_authorized: false`
- `held_out_execution_authorized: false`
- `external_durability_verified: false`
- `anti_rollback_verified: false`

All numeric anchors come exclusively from verified local Zero-GPU models (`lab01`–`lab13`). Live production deployment and commercial claims require matched, permissioned held-out evaluation and external owner-provisioned custody.
