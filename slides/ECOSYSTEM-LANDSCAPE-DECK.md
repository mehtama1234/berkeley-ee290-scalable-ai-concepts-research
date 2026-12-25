# Where AI Infrastructure Crowds — and Where Value Opens

**14-Slide Ecosystem, Startup Landscape & Patent White-Space Briefing (Plain-English Companion)**

- **Repository:** `mehtama1234/berkeley-ee290-scalable-ai-concepts-research`
- **Interactive Deck:** `slides/ecosystem-landscape-deck.html`
- **Evidence Boundary:** All lab numbers come from `labs/lab01` through `labs/lab13`. Patent citations are a technical prior-art map, not legal advice.
- **claims_allowed:** `false`
- **production_authorized:** `false`

> **Zero Assumed Background:** Every technical term is explained in everyday English first. Press **W** in `slides/ecosystem-landscape-deck.html` to open the Plain-English Word Key on any slide.

---

## Where AI Infrastructure Crowds — and Where Value Opens

**Core Message:**
- AI infrastructure splits into five linked engineering layers called planes.
- Startups and big labs crowd single layers while cross-plane control stays open.
- Patent filings cluster heavily around single-chip hardware and isolated model tricks.
- AetherStack bridges all five planes with neutral routing, checks, safety, and audit custody.

**Briefing Scope at a Glance:**
- **Five** Linked Infrastructure Planes (Silicon to Safety).
- **25+** Verified Startups & Open Systems Mapped.
- **13** Verified Patent Filings Mapped (4 Granted, 9 Pending).
- **Deterministic Zero-GPU Labs:** `python3 labs/run_all_labs.py`.

**Visual:** `../research/assets/illustrations/ecosystem_startup_landscape_25d.jpg` (`object-fit: contain`).

**Governance Gate:** `claims_allowed: false` · `production_authorized: false`. Press **W** for the Plain-English Word Key.

**Speaker Notes:**
Welcome to our ecosystem and patent white-space briefing. We map where scalable AI research is heading over the next five years. We then inspect over twenty-five verified startups and open systems across all five infrastructure planes. Next, we separate crowded single-layer patent filings from open cross-plane white space. Finally, we show how AetherStack pairs verified offline math with a neutral enterprise control plane. Both `claims_allowed: false` and `production_authorized: false` stay explicit throughout this deck. Press W at any time to check any technical term in plain English.

---

## Five Physical Shifts Reshaping AI Through 2031

**Visual:** `../research/assets/illustrations/future_frontier_2031_25d.jpg` (`object-fit: contain`).

**Five-Plane Shifts (2026–2031):**
- **Plane 1 (Silicon & Math Blocks):** Four-bit weights and small-block on-chip math cut slow memory stalls during interactive replies.
- **Plane 2 (Models & Saved Notes):** Compressed saved chat notes and sparse specialist teams shrink memory bills for long documents.
- **Plane 3 (Training & Automatic Checks):** Independent workers and automatic answer checks replace slow lockstep human labeling.
- **Plane 4 (Serving & Routing):** Split prompt-read and reply-write chip pools over fast inter-server cables (`RDMA`) stop heavy prompts from freezing replies.
- **Plane 5 (Agents & Safety):** Compact tool logs, automatic step checks, and four runtime safety checks cut silent retry waste.

**Key Takeaway:**
- Every shift attacks a physical limit in memory wire speed, network movement, or compounding step errors.

**Speaker Notes:**
Over the next five years, AI engineering shifts from raw model size to system physics. In Plane 1, four-bit weights and small-block on-chip math reduce chip waiting on slow memory wires. In Plane 2, compressed saved chat notes and sparse specialist teams cut long-context chip memory needs. In Plane 3, independent training workers paired with automatic code checks replace slow manual grading. In Plane 4, teams separate prompt reading from reply writing across fast inter-server cables. In Plane 5, agent harnesses shrink bulky tool logs and enforce layered safety rules.

---

## Single-Layer Startups Crowd Five Isolated Markets — Leaving Cross-Layer Waste Untouched

**Five-Plane Ecosystem Map (Inline SVG Market Board):**
- **Plane 1 — Silicon & Compilers:** Cerebras, Groq, SambaNova, Etched, d-Matrix, Modular.
- **Plane 2 — Models & Compression:** OpenAI, Anthropic, DeepSeek, Fireworks AI, Together AI.
- **Plane 3 — Automatic Checks & Post-Training:** Scale AI, Prime Intellect, Braintrust, Patronus AI.
- **Plane 4 — Serving, Split Pools & Routing:** vLLM, SGLang, NVIDIA Dynamo/NIXL, Moonshot Mooncake, Microsoft Splitwise, llm-d, Baseten, Modal, fal, DeepInfra, OpenRouter, Portkey.
- **Plane 5 — Agents, Scoring & Safety:** Cursor, Cognition/Devin, Claude Code, Codex, Langfuse, Lakera, Guardrails AI.

**Market Structure Finding:**
- Almost every vendor optimizes one plane in isolation while leaving cross-plane cost control unsolved.

**Speaker Notes:**
This market map organizes over twenty-five verified startups and open systems into five layers. Plane 1 holds alternative silicon and compiler builders fighting the slow chip memory wall. Plane 2 covers frontier model labs and fast model hosts. Plane 3 tracks data pipelines, distributed training networks, and automatic answer checkers. Plane 4 contains open serving engines, split-pool routers, and cloud chip hosts. Plane 5 includes coding agents, trace dashboards, and prompt security filters. Notice the structural gap: almost every company lives inside one vertical column.

---

## Custom Silicon Cuts Word Compute Time — Yet Leaves Agent Retry Waste Untouched

**Plane 1 Startup Breakdown (Bottleneck → Core Advantage → Where It Stops):**
- **Cerebras:** Solves off-chip memory bottlenecks with wafer-scale fast on-chip memory (`SRAM`); lacks cross-vendor cloud routing.
- **Groq:** Delivers steady low-delay replies via fast on-chip memory; requires many racks for huge models.
- **SambaNova:** Targets dataflow execution across large memory pools; tied to proprietary hardware stacks.
- **Etched:** Hardwires transformer math onto fixed single-purpose AI chips (`ASICs`) for peak speed; cannot adapt to non-transformer shifts.
- **d-Matrix:** Uses in-memory digital compute chiplets for serving; still early in enterprise multi-cloud adoption.
- **Modular:** Unifies hardware compilation with MAX and Mojo; focuses on chip math code rather than agent budgets.

**Cross-Plane Limit:**
- Faster chips cut per-word compute time, yet cannot stop unchecked agent retry loops or prompt-blocking queue stalls.

**Speaker Notes:**
Plane 1 startups attack the hardest physical wall in AI: slow memory wires feeding fast math units. Cerebras and Groq keep learned numbers inside fast on-chip memory to stream replies quickly. SambaNova and d-Matrix rethink chip memory layouts for reply serving. Etched burns transformer math directly into fixed single-purpose chips for raw speed. Modular builds a unified compiler layer to reduce lock-in to one chip vendor. Yet faster chips alone do not check multi-step agent accuracy or enforce tenant audit rules.

---

## Serving Engines Cut Pauses but Still Bill Raw Words

**Planes 2 & 4 Startup Breakdown (Problem → Value → Gap):**
- **vLLM & SGLang:** Cut wasted chip memory with paged and prefix-shared saved chat notes; require custom enterprise control layers.
- **NVIDIA Dynamo/NIXL, Mooncake, Splitwise, llm-d:** Split prompt reading from reply writing over fast inter-server cables (`RDMA`); focus on serving speed only.
- **Fireworks AI, Together AI, DeepInfra:** Host fast compact-weight models at low word prices; still bill for failed retries.
- **Baseten, Modal, fal:** Provide automatic serverless chip deployment; leave multi-step verification to the customer.
- **OpenRouter:** Routes requests across many model providers; lacks deep step checks and database-enforced tenant custody.

**Cross-Plane Limit:**
- Serving stacks cut per-word delay, yet raw word billing still grows when unchecked agents loop.

**Speaker Notes:**
Planes 2 and 4 are where serving speed wars happen today. Open engines such as vLLM and SGLang cut memory waste by sharing saved prompt prefixes. Newer systems including NVIDIA Dynamo, Moonshot Mooncake, Microsoft Splitwise, and llm-d split prompt reading from reply writing. Cloud hosts such as Fireworks, Together, Baseten, Modal, fal, and DeepInfra make fast endpoints easy to call. OpenRouter aggregates many model providers behind one key. However, all of these layers still meter raw words rather than verified finished tasks.

---

## Agent and Safety Tools Sit Blind to Chip Queues, Retries, and Real Cost

**Planes 3 & 5 Startup Breakdown (Problem → Value → Gap):**
- **Cursor, Cognition/Devin, Claude Code, Codex:** Automate multi-step software tasks; rely on upstream providers without chip pool control.
- **Scale AI & Prime Intellect:** Supply human grading and distributed answer-checked training (`RL`); do not run live enterprise serving routers.
- **Braintrust & Langfuse:** Track traces, prompts, and test scores; observe failures rather than cutting serving delay.
- **Portkey:** Provides a request gateway with retries and safety rules; does not control split read/write chip pools.
- **Lakera, Guardrails AI, Patronus AI:** Block prompt attacks and score errors; operate as point filters without budget routing.

**Cross-Plane Limit:**
- Application tools see task errors clearly, yet cannot steer chip scheduling, saved chat note compression (`KV`), or fast inter-server cable (`RDMA`) pools.

**Speaker Notes:**
Planes 3 and 5 focus on task quality, coding workflows, and attack defense. Coding agents such as Cursor, Devin, Claude Code, and Codex prove that multi-step loops create real value. Scale AI and Prime Intellect push post-training data and automatic answer-checked training forward. Braintrust and Langfuse give teams clear trace logs and scorecards. Portkey, Lakera, Guardrails AI, and Patronus AI add gateway controls and attack detection. The gap is clear: these tools sit above the request boundary and cannot steer serving physics underneath.

---

## Every Incumbent Clusters in a Single-Layer Corner

**Quadrant Axes (Inline SVG Scatter Plot):**
- **Horizontal Axis:** Single-Layer Speed (Left) → Cross-Plane Verified Cost (Right).
- **Vertical Axis:** Raw Word Billing (Bottom) → Tenant-Audited Outcome Control (Top).

**Four Market Quadrants:**
- **Bottom-Left Crowds Around Raw Word Speed:** Cerebras, Groq, Etched, Fireworks AI, Together AI, DeepInfra, OpenRouter.
- **Bottom-Right Fixes Chip Queues Without Checking Outcomes:** vLLM, SGLang, NVIDIA Dynamo/NIXL, Mooncake, Splitwise, Baseten, Modal.
- **Top-Left Audits Prompts Without Controlling Serving Cost:** Braintrust, Langfuse, Portkey, Lakera, Guardrails AI, Patronus AI.
- **Top-Right Unifies Verified Cost and Tenant Custody:** AetherStack unifies split-pool routing, step verification, safety, and tenant audit custody.

**Speaker Notes:**
This two-by-two map shows why the market feels crowded yet still leaves one high-value corner open. Most silicon and model host startups cluster in the bottom-left, competing on raw speed per word. Serving engines move right by fixing chip memory and queue physics, yet still meter raw words. Scoring and safety startups move up toward auditability, yet stay disconnected from serving costs. The top-right quadrant combines cross-plane verified cost with tenant-audited outcome control. That open corner is where AetherStack builds.

---

## Patents Crowd Single Layers While Cross-Plane Control Stays Open

**Visual:** `../research/assets/illustrations/patent_whitespace_radar_25d.jpg` (`object-fit: contain`).

**Crowded Patent Zones: Silicon Wires, Saved-Note Paging, and Point Filters:**
- **Plane 1 Silicon:** Dense claims on chip interconnects, grid math arrays, and custom memory fabrics.
- **Plane 2 & 4 Single-Node Serving:** Active filings on saved chat note (`KV cache`) paging, low-bit formats, and batch schedulers.
- **Plane 5 Isolated Filters:** Growing filings on standalone prompt classifiers and single-model refusal triggers.

**Open Patent White Space: Cross-Plane Routing and Tenant Custody:**
- **Cross-Plane Verification Routing:** Coupling step-check pass rates directly to chip pool routing and retry budgets.
- **Vendor-Neutral Custody Chains:** Binding multi-vendor model calls to database tenant row locks (`RLS`), append-only customer logs (`WORM`), and external signing keys (`KMS`).

**Notice:** Technical prior-art landscape only. This is not legal advice or a freedom-to-operate opinion.

**Speaker Notes:**
Patent activity mirrors the startup map closely. Large chipmakers and cloud giants file densely inside single layers they already own. Plane 1 silicon interconnects and Plane 4 single-node saved-note tricks are crowded zones. Standalone safety classifiers also show steady filing growth. By contrast, cross-plane coordination remains much more open. Few filings tie live step-check verification directly to split-pool routing and cryptographic tenant audit custody. Remember that this is a technical prior-art map, not legal advice.

---

## Granted Patents Lock Down Chip and Cache Tricks — Not Cross-Layer Control

**Patent Density Heat-Bar (Inline SVG):**
- **Plane 1 (Silicon & Compilers):** Very High Density
- **Plane 2 (Models & Compression):** High Density
- **Plane 3 (Automatic Checks & Training):** Medium Density
- **Plane 4 (Split-Pool Serving):** Medium-High Density
- **Plane 5 + Cross-Plane Control:** Low-to-Medium (Open Wedges)

**Verified Patent Filings Table:**

| Publication ID | Legal Status | Plane Focus | Technical Area Mapped |
| :--- | :--- | :--- | :--- |
| `US12242948B2` | Granted | Plane 2 | Multitask Mixture-of-Experts learned gating & token routing |
| `US12130917B1` | Granted | Plane 5 | Proxy-routed GenAI prompt-injection classifier training |
| `US12137118B1` | Granted | Plane 5 | Prompt-injection classification using intermediate model results |
| `US12118471B2` | Granted | Plane 5 | Prompt-injection mitigation tagging trusted vs. untrusted tokens |
| `US20240370699A1` | Pending App | Plane 1 | Data pre-fetch of weights and KV cache ahead of decode |
| `US20230419079A1` | Pending App | Plane 2 | Mixture-of-Experts sparse subnetwork gating & combination |
| `US20260094232A1` | Pending App | Plane 2 | Channel-dimension KV-cache pruning on older tokens |
| `CN121455846A` | Pending App | Plane 4 | Look-ahead KV-cache scheduling slots for speculative decoding |
| `WO2026150382A2` | Pending App | Plane 4 | Protected prefill/decode handoff & worker assignment |
| `WO2025193306A1` | Pending App | Plane 5 | Decoupled discriminative prompt-injection classifier for agents |
| `US20260003958A1` | Pending App | Plane 5 | Input-feature saliency trust scoring for prompt injection |
| `CN123198787A` | Pending App | Plane 5 | Pre-execution action auditing for indirect prompt injection |
| `US20250259042A1` | Pending App | Plane 5 | Multi-agent orchestration with policy and privacy controls |

**Legal Boundary Notice:** Pending applications (`A1`, `A2`, `A`) are unexamined or not yet granted. Consult qualified patent counsel for freedom-to-operate analysis.

**Speaker Notes:**
This slide separates four verified granted patents from nine pending patent applications. Granted patents carry `B1` or `B2` suffixes and cover specialist-team routing plus prompt-injection checks and trusted-word tagging. Pending applications carry `A1`, `A2`, or `A` suffixes and track weight prefetching, saved-note pruning, split-pool handoff, and pre-action auditing. Notice that pending applications do not grant enforceable rights until examined and issued. This table serves as a technical prior-art map only and is not legal advice.

---

## Five Cross-Plane Gaps No Single Vendor Owns

**Five Cross-Plane Opportunity Wedges (Inline SVG Board):**
1. **Verified-Outcome Routing (Planes 2 + 4 + 5):** Route tasks by cost per passing check instead of raw word price.
2. **Hardware-Neutral Split Pools (Planes 1 + 4):** Schedule prompt reads and reply writes across mixed AI chips and single-purpose chips (`ASICs`).
3. **Step-Checked History Compaction (Planes 3 + 5):** Shrink 325,000 raw log words down to 50,000 verified facts mid-run.
4. **Model-Independent Tool Guardrails (Plane 5):** Inspect prompts, tool calls, and replies outside any model vendor.
5. **Tenant-Audited Custody Ledger (Planes 4 + 5):** Pair Postgres 16 database tenant row locks (`RLS`) with append-only logs (`WORM`) and external signing keys (`KMS`).

**Why Incumbents Miss These Wedges:**
- Model labs profit from raw word volume, while point tools cannot control serving pools or tenant databases.

**Speaker Notes:**
Five concrete white-space opportunities sit directly across plane boundaries. First, routing by verified task cost rather than raw word price. Second, coordinating split read and write pools across mixed chips without hardware lock-in. Third, compacting bulky agent logs automatically whenever a step check passes. Fourth, running layered tool and output safety checks outside the model vendor. Fifth, binding every routed decision to database tenant row locks and append-only audit logs. No single-plane incumbent owns all five wedges together.

---

## Why Fixing Only One Layer Leaves Most Cost Behind

**5-Whys Physical Proof (`python3 labs/run_all_labs.py`, Inline SVG):**
- **Why 1 — Slow Memory Wires (`lab01`):** Small-block on-chip attention keeps score tiles in fast chip memory (`SRAM`) and skips writing `2.0 GiB` off chip.
- **Why 2 — Full Saved Chat Notes (`lab02`):** Shared compressed notes shrink 128k-word chat memory from `240.0 GiB` down to `8.44 GiB`.
- **Why 3 — Lockstep Reasoning Waits (`lab05`):** Capping long straggler answers and splitting rollout workers from weight updates stops fast chips from sitting idle.
- **Why 4 — Shared-Chip Queue Stalls (`lab06`):** Splitting prompt-read and reply-write pools keeps heavy `320 ms` prompt bursts from freezing chats at `338 ms`.
- **Why 5 — Unchecked Loops & Refusals (`lab07`, `lab08`):** Step checks and log compaction stop failed 20-step restarts. Four runtime safety checks drop synthetic bypass from `37.5%` to `1.8%`.

**Faster Chips Cannot Stop Unchecked Agent Retry Loops:**
- Optimizing only Plane 1 leaves compounding agent retries and shared-chip queue stalls untouched.
- Anyone can reproduce all five physical limits on a standard laptop in seconds with zero AI chips.

**Speaker Notes:**
Why does cross-plane control beat single-layer tuning? Our offline labs trace the physical bottleneck at every layer. Small-block on-chip attention keeps score tiles in fast chip memory instead of slow main memory in lab01. Shared compressed notes shrink long-chat memory from 240 gigabytes to 8.44 gigabytes in lab02. Capping straggler answers stops lockstep reasoning chips from waiting on one long reply in lab05. Splitting prompt reads from reply writes stops heavy prompts from freezing active chats in lab06. Step checks plus history compaction stop full-log agent restarts in lab07. Four runtime safety checks catch attacks that bypass base refusal in lab08.

---

## One Neutral Control Plane Above Any Chip or Model

**Layered Bridge Architecture (Inline SVG):**
- **Enterprise Buyers & Coding Agents:** Send multi-step tasks with explicit cost, delay, and safety budgets.
- **AetherStack Control Plane Services:**
  - `app/backend/` — Policy service managing tenant budgets, approvals, and SHA-256 evidence records.
  - `services/router-go/` — Multi-core Go router splitting prompt-reading pools from reply-writing pools.
  - `services/orchestrator/` — Step-checked agent loops with short state summaries and bounded retries.
  - `services/guardrails/` — Layered input, tool, and output safety checks independent of model vendors.
- **Tenant Custody Layer:** Postgres 16 database tenant row locks (`RLS`) + append-only customer logs (`WORM`) + external signing keys (`KMS`).
- **Pluggable Underlying Fleets:** Any Plane 1 chip, any Plane 2 model host, any Plane 3 automatic checker, any Plane 4 serving engine.

**Speaker Notes:**
AetherStack turns those five white-space wedges into one clean control plane. It sits neutrally above any chip, model vendor, automatic checker, or serving engine. Four working reference services already exist in this repository. The backend service enforces policy and SHA-256 pinned evidence. The Go router splits heavy prompt reads from live reply writes. The orchestrator runs step checks and compacts bulky logs. The safety sidecar screens prompts, tool calls, and replies. Underneath, Postgres 16 database tenant row locks and append-only key-signed adapters keep every customer isolated and auditable.

---

## Four Hard Objections Buyers Raise — and Direct Evidence That Answers Them

1. **Will frontier model labs absorb this control plane?**
   - Model labs sell their own words and face a direct conflict routing traffic to rival models.
   - Enterprises need a neutral broker that switches models and chips without rewriting policies.
2. **Why not just buy faster silicon or cheaper model hosts?**
   - Faster chips speed single words, yet `lab07` shows unchecked 20-step agents still fail most runs and resend raw tool logs.
   - Real budget control requires coupling serving queues, step checks, and history compaction.
3. **How do you handle patent risk from cloud giants?**
   - Crowded filings target single-chip interconnects and single-node saved-note tricks.
   - AetherStack focuses on open cross-plane orchestration, subject to formal patent counsel review before commercial launch.
4. **What works today versus what needs a live pilot?**
   - Reference services, cluster manifests, Zero-GPU labs, and SHA-256 guides run locally today.
   - Live cluster benchmarks, customer workloads, and independent security audits remain external partner gates.

**Speaker Notes:**
Investors and enterprise buyers always ask four direct questions. First, why will model labs not own this layer? Because single vendors do not want neutral routing to cheaper rivals. Second, why not buy faster chips? Because lab07 shows unchecked retries fail most multi-step runs and resend huge raw tool logs. Third, what about patent risk? We map crowded single-layer filings clearly and require formal counsel review before commercial release. Fourth, what is real today? You can run our four services and thirteen labs locally right now.

---

## What Works Today — and What a Live Pilot Proves Next

**Verified Locally Today (Pre-Release Gates Locked):**
- Reference services: `app/backend/`, `services/router-go/`, `services/orchestrator/`, `services/guardrails/`.
- Cluster deployment templates (`deploy/k8s/`) + Postgres 16 database tenant row locks (`RLS`, `deploy/db/`).
- Deterministic Zero-GPU labs (`python3 labs/run_all_labs.py`).
- SHA-256 pinned plain guides and interactive visual decks (`slides/`).

**External Partner Milestones Required Before Cutover:**
1. **Design Partner Workloads:** Run real multi-step enterprise workflows with measured cost-per-solve baselines.
2. **Live Cluster Telemetry:** Validate fast inter-server cable (`RDMA`) split-pool delay on real customer chip clusters.
3. **Independent Security & Patent Review:** Complete third-party security testing and formal freedom-to-operate counsel review.
4. **Human Meaning & Production Sign-Off:** Flip `claims_allowed` and `production_authorized` only after external owner approval.

**Governance Gate:** `claims_allowed: false` · `production_authorized: false`

**Call to Action:** Clone the repo, run `python3 labs/run_all_labs.py` in seconds, and bring one real multi-step workflow to test.

**Speaker Notes:**
We finish with clear separation between local code and external release gates. On the left is everything built and verifiable inside this repository today. On the right are the four external gates required before production authorization. We need design partner workflows, live cluster measurements, independent security and patent counsel review, and human sign-off. Until those gates pass, `claims_allowed: false` and `production_authorized: false` remain explicit. Run our offline labs on your laptop today, and bring one real workflow to test with us.
