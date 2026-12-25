# Scalable AI: SOTA Research, Startup Landscape & Patent White Space

**14-Slide Conference, Investor & Enterprise Ecosystem Deck (Plain-English Companion)**

- **Repository:** `mehtama1234/berkeley-ee290-scalable-ai-concepts-research`
- **Interactive Deck:** `slides/ecosystem-landscape-deck.html`
- **Evidence Boundary:** All lab numbers come from `labs/lab01` through `labs/lab13`. Patent citations are a technical prior-art map, not legal advice.
- **claims_allowed:** `false`
- **production_authorized:** `false`

> **Zero Assumed Background:** Every technical term is explained in everyday English first. Press **W** in `slides/ecosystem-landscape-deck.html` to open the 14-term Word Key on any slide.

---

## Slide 01 — Title & Scope

**Title:** Scalable AI: SOTA Research, Startup Landscape & Patent White Space

**Core Message:**
- AI infrastructure splits into five linked engineering layers called planes.
- Startups and big labs crowd single layers while cross-plane control stays open.
- Patent filings cluster heavily around single-chip hardware and isolated model tricks.
- AetherStack bridges all five planes with neutral routing, checks, safety, and audit custody.

**Deck Scope at a Glance:**
- **5** Linked Infrastructure Planes (Silicon to Safety)
- **25+** Verified Startups & Open Systems Mapped
- **13** Verified Patent Filings Mapped (4 Granted, 9 Pending)
- **13** Deterministic Zero-GPU Labs (`python3 labs/run_all_labs.py`)

**Visual:** `../research/assets/illustrations/ecosystem_startup_landscape_25d.jpg` (`object-fit: contain`).

**Governance Gate:** `claims_allowed: false` · `production_authorized: false`. Press **W** for the 14-term Word Key.

**Speaker Notes:**
Welcome to our 14-slide ecosystem and patent landscape briefing. We map where scalable AI research is heading over the next five years. We then inspect over twenty-five verified startups and open systems across all five infrastructure planes. Next, we separate crowded single-layer patent filings from open cross-plane white space. Finally, we show how AetherStack pairs verified offline math with a neutral enterprise control plane. Both `claims_allowed: false` and `production_authorized: false` stay explicit throughout this deck. Press W at any time to check any technical term in plain English.

---

## Slide 02 — Where the Field Is Headed (2026–2031)

**Title:** Five Physical Shifts Driving the Next Five Years

**Visual:** `../research/assets/illustrations/future_frontier_2031_25d.jpg` (`object-fit: contain`).

**Five-Plane Shifts (2026–2031):**
- **Plane 1 (Silicon & Kernels):** Four-bit weights and tile-aware kernels cut chip memory stalls during interactive replies.
- **Plane 2 (Models & History):** Compressed chat history and sparse experts shrink memory bills for long documents.
- **Plane 3 (Training & Verifiers):** Asynchronous workers and automated answer checks replace slow lockstep human labeling.
- **Plane 4 (Serving & Routing):** Split read and write GPU pools over RDMA stop heavy prompts from freezing replies.
- **Plane 5 (Agents & Safety):** Compact tool logs, step checks, and layered guardrails cut silent retry waste.

**Key Takeaway:**
- Every shift attacks a physical limit in memory bandwidth, network movement, or compounding step errors.

**Speaker Notes:**
Over the next five years, AI engineering shifts from raw model size to system physics. In Plane 1, four-bit weights and tile-aware kernels reduce chip waiting on memory wires. In Plane 2, compressed conversation memory and sparse experts cut long-context RAM needs. In Plane 3, asynchronous training loops paired with code verifiers replace slow manual checks. In Plane 4, teams separate prompt reading from reply writing across fast RDMA networks. In Plane 5, agent harnesses shrink bulky tool logs and enforce layered safety rules.

---

## Slide 03 — The 5-Plane Startup Market Map

**Title:** 25+ Verified Startups & Open Systems Across All Five Planes

**Five-Plane Ecosystem Map (Inline SVG Market Board):**
- **Plane 1 — Silicon & Compilers:** Cerebras, Groq, SambaNova, Etched, d-Matrix, Modular.
- **Plane 2 — Models & Compression:** OpenAI, Anthropic, DeepSeek, Fireworks AI, Together AI.
- **Plane 3 — Verifiers & Post-Training:** Scale AI, Prime Intellect, Braintrust, Patronus AI.
- **Plane 4 — Serving, Split Pools & Routing:** vLLM, SGLang, NVIDIA Dynamo/NIXL, Moonshot Mooncake, Microsoft Splitwise, llm-d, Baseten, Modal, fal, DeepInfra, OpenRouter, Portkey.
- **Plane 5 — Agents, Eval & Safety:** Cursor, Cognition/Devin, Claude Code, Codex, Langfuse, Lakera, Guardrails AI.

**Market Structure Finding:**
- Almost every vendor optimizes one plane in isolation while leaving cross-plane cost control unsolved.

**Speaker Notes:**
This market map organizes over twenty-five verified startups and open systems into five layers. Plane 1 holds alternative silicon and compiler builders fighting the chip memory wall. Plane 2 covers frontier model labs and fast inference model hosts. Plane 3 tracks data pipelines, distributed training networks, and answer verifiers. Plane 4 contains open serving engines, disaggregated routers, and cloud GPU hosts. Plane 5 includes coding agents, trace dashboards, and prompt security filters. Notice the structural gap: almost every company lives inside one vertical column.

---

## Slide 04 — Plane 1 Startups (AI Silicon & Compilers)

**Title:** Attacking the Chip Memory Wall

**Startup Breakdown (Problem → UVP → Gap):**
- **Cerebras:** Solves off-chip memory bottlenecks with wafer-scale SRAM; lacks cross-vendor cloud routing.
- **Groq:** Delivers deterministic low-latency tokens via on-chip SRAM; requires many racks for huge models.
- **SambaNova:** Targets dataflow execution across large memory pools; tied to proprietary hardware stacks.
- **Etched:** Hardwires transformer math onto fixed ASICs for peak speed; cannot adapt to non-transformer shifts.
- **d-Matrix:** Uses in-memory digital compute chiplets for inference; still early in enterprise multi-cloud adoption.
- **Modular:** Unifies hardware compilation with MAX and Mojo; focuses on kernels rather than agent budgets.

**Cross-Plane Limit:**
- Faster chips cut per-word compute time, yet cannot stop 40.9x agent retry loops or 338 ms queue stalls.

**Speaker Notes:**
Plane 1 startups attack the hardest physical wall in AI: slow memory wires feeding fast math units. Cerebras and Groq keep weights inside fast on-chip memory to stream replies quickly. SambaNova and d-Matrix rethink chip memory layouts for inference workloads. Etched burns transformer math directly into fixed silicon for raw speed. Modular builds a unified compiler layer to reduce lock-in to one GPU vendor. Yet faster chips alone do not check multi-step agent accuracy or enforce tenant audit rules.

---

## Slide 05 — Planes 2 & 4 Startups (Serving, Compression & Routing)

**Title:** Compressing History and Splitting Read/Write Pools

**Startup & Open-System Breakdown (Problem → UVP → Gap):**
- **vLLM & SGLang:** Cut wasted GPU memory with paged and prefix-shared caches; require custom enterprise control layers.
- **NVIDIA Dynamo/NIXL, Mooncake, Splitwise, llm-d:** Split prompt reading from reply writing over RDMA; focus on serving speed only.
- **Fireworks AI, Together AI, DeepInfra:** Host fast quantized models at low word prices; still bill for failed retries.
- **Baseten, Modal, fal:** Provide autoscaling serverless GPU deployment; leave multi-step verification to the customer.
- **OpenRouter:** Routes requests across many model APIs; lacks deep step checks and database-enforced tenant custody.

**Cross-Plane Limit:**
- Serving stacks cut per-token latency, yet raw token billing still grows when unchecked agents loop.

**Speaker Notes:**
Planes 2 and 4 are where inference speed wars happen today. Open engines like vLLM and SGLang cut memory waste by sharing saved prompt prefixes. Newer systems like NVIDIA Dynamo, Moonshot Mooncake, Microsoft Splitwise, and llm-d split prompt reading from reply writing. Cloud hosts like Fireworks, Together, Baseten, Modal, fal, and DeepInfra make fast endpoints easy to call. OpenRouter aggregates many model providers behind one API key. However, all of these layers still meter raw tokens rather than verified finished tasks.

---

## Slide 06 — Planes 3 & 5 Startups (Verifiers, Coding Agents & Safety)

**Title:** Checking Answers, Running Loops, and Blocking Attacks

**Startup Breakdown (Problem → UVP → Gap):**
- **Cursor, Cognition/Devin, Claude Code, Codex:** Automate multi-step software tasks; rely on upstream APIs without GPU pool control.
- **Scale AI & Prime Intellect:** Supply human evaluations and distributed RL training; do not run live enterprise serving routers.
- **Braintrust & Langfuse:** Track traces, prompts, and eval scores; observe failures rather than cutting serving latency.
- **Portkey:** Provides an API gateway with retries and guardrails; does not control disaggregated GPU pools.
- **Lakera, Guardrails AI, Patronus AI:** Block prompt attacks and score hallucinations; operate as point filters without budget routing.

**Cross-Plane Limit:**
- Application tools see task errors clearly, yet cannot steer GPU scheduling, KV compression, or RDMA pools.

**Speaker Notes:**
Planes 3 and 5 focus on task quality, coding workflows, and attack defense. Coding agents like Cursor, Devin, Claude Code, and Codex prove that multi-step loops create real value. Scale AI and Prime Intellect push post-training data and verifiable RL forward. Braintrust and Langfuse give teams clear trace logs and scorecards. Portkey, Lakera, Guardrails AI, and Patronus AI add gateway controls and attack detection. The gap is clear: these tools sit above the API boundary and cannot steer serving physics underneath.

---

## Slide 07 — 2×2 Competitive Positioning Quadrant

**Title:** Where Incumbents Cluster vs. the Open Cross-Plane White Space

**Quadrant Axes (Inline SVG Scatter Plot):**
- **Horizontal Axis:** Single-Layer Speed (Left) → Cross-Plane Verified Cost (Right).
- **Vertical Axis:** Raw Token Billing (Bottom) → Tenant-Audited Outcome Control (Top).

**Four Market Quadrants:**
- **Bottom-Left (Silicon & Fast APIs):** Cerebras, Groq, Etched, Fireworks AI, Together AI, DeepInfra, OpenRouter.
- **Bottom-Right (Serving & Split-Pool Engines):** vLLM, SGLang, NVIDIA Dynamo/NIXL, Mooncake, Splitwise, Baseten, Modal.
- **Top-Left (Eval, Gateways & Safety Point Tools):** Braintrust, Langfuse, Portkey, Lakera, Guardrails AI, Patronus AI.
- **Top-Right (Open Cross-Plane White Space):** AetherStack unifies split-pool routing, step verification, safety, and tenant audit custody.

**Speaker Notes:**
This two-by-two map shows why the market feels crowded yet still leaves one high-value corner open. Most silicon and API startups cluster in the bottom-left, competing on raw speed per token. Serving engines move right by fixing GPU memory and queue physics, yet still meter raw tokens. Eval and safety startups move up toward auditability, yet stay disconnected from serving costs. The top-right quadrant combines cross-plane verified cost with tenant-audited outcome control. That open corner is where AetherStack builds.

---

## Slide 08 — Patent Density vs. Open White Space

**Title:** Crowded Single-Layer Filings vs. Open Cross-Plane Territory

**Visual:** `../research/assets/illustrations/patent_whitespace_radar_25d.jpg` (`object-fit: contain`).

**Where Filings Cluster Heavily (Crowded Zones):**
- **Plane 1 Silicon:** Dense claims on chip interconnects, systolic arrays, and custom memory fabrics.
- **Plane 2 & 4 Single-Node Serving:** Active filings on KV cache paging, quantization formats, and batch schedulers.
- **Plane 5 Isolated Filters:** Growing filings on standalone prompt classifiers and single-model refusal triggers.

**Where Open White Space Remains:**
- **Cross-Plane Verification Routing:** Coupling step-check pass rates directly to GPU pool routing and retry budgets.
- **Vendor-Neutral Custody Chains:** Binding multi-vendor model calls to tenant-isolated RLS rows and WORM/KMS proofs.

**Notice:** Technical prior-art landscape only. This is not legal advice or a freedom-to-operate opinion.

**Speaker Notes:**
Patent activity mirrors the startup map closely. Large chipmakers and hyperscalers file densely inside single layers they already own. Plane 1 silicon interconnects and Plane 4 single-node cache tricks are crowded zones. Standalone safety classifiers also show steady filing growth. By contrast, cross-plane coordination remains much more open. Few filings tie live step-check verification directly to split-pool routing and cryptographic tenant audit custody. Remember that this is a technical prior-art map, not legal advice.

---

## Slide 09 — Verified Patent Map Across All Five Planes

**Title:** Granted Patents vs. Pending Applications (Technical Prior-Art Map)

**Patent Density Heat-Bar (Inline SVG):**
- **Plane 1 (Silicon & Compilers):** Very High Density
- **Plane 2 (Models & Compression):** High Density
- **Plane 3 (Verifiers & RL):** Medium Density
- **Plane 4 (Disaggregated Serving):** Medium-High Density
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
This slide separates four verified granted patents from nine pending patent applications. Granted patents carry `B1` or `B2` suffixes and cover Mixture-of-Experts routing plus prompt-injection classification and token separation. Pending applications carry `A1`, `A2`, or `A` suffixes and track weight prefetching, KV-cache pruning, disaggregated handoff, and pre-execution action auditing. Notice that pending applications do not grant enforceable rights until examined and issued. This table serves as a technical prior-art map only and is not legal advice.

---

## Slide 10 — Five Open White-Space Opportunities

**Title:** High-Value Gaps Where No Incumbent Owns the Full Loop

**Five Cross-Plane Opportunity Wedges (Inline SVG Board):**
1. **Verified-Outcome Routing (Planes 2 + 4 + 5):** Route tasks by cost per passing check instead of raw token price.
2. **Hardware-Neutral Split Pools (Planes 1 + 4):** Schedule prompt reads and reply writes across mixed GPU and ASIC fleets.
3. **Step-Checked History Compaction (Planes 3 + 5):** Shrink 325,000 raw log words down to 50,000 verified facts mid-run.
4. **Model-Independent Tool Guardrails (Plane 5):** Inspect prompts, tool calls, and replies outside any model vendor.
5. **Tenant-Audited Custody Ledger (Planes 4 + 5):** Pair Postgres 16 RLS with append-only WORM logs and external KMS keys.

**Why Incumbents Miss These Wedges:**
- Model labs profit from raw token volume, while point tools cannot control serving pools or tenant databases.

**Speaker Notes:**
Five concrete white-space opportunities sit directly across plane boundaries. First, routing by verified task cost rather than raw word price. Second, coordinating split read and write pools across mixed chips without hardware lock-in. Third, compacting bulky agent logs automatically whenever a step check passes. Fourth, running layered tool and output guardrails outside the model vendor. Fifth, binding every routed decision to row-isolated tenant databases and append-only audit logs. No single-plane incumbent owns all five wedges together.

---

## Slide 11 — Why Single-Layer Optimization Fails (Verified Offline Proof)

**Title:** Six Measured Ratios From `python3 labs/run_all_labs.py`

**Verified Offline Lab Multi-Bar Chart (Inline SVG):**
- **28.6×** HBM memory read cut via tiled attention (`lab01`)
- **96.5%** KV cache memory cut via compressed history (`240.0 GiB → 8.44 GiB`, `lab02`)
- **3.91×** RLVR training step speedup via capped async rollouts (`lab05`)
- **18.8×** p99 reply wait cut via split read/write pools (`338 ms → 18 ms`, `lab06`)
- **40.9×** Cost per verified solve cut via step checks + compaction (`lab07`)
- **20.6×** Hosted safety bypass cut via layered guardrails (`37.5% → 1.8%`, `lab08`)

**Proof Takeaway:**
- Optimizing only Plane 1 leaves a 40.9× agent retry leak and an 18.8× serving stall untouched.
- Anyone can reproduce all six ratios on a standard laptop in seconds with zero GPUs.

**Speaker Notes:**
Why does cross-plane control beat single-layer tuning? Our offline labs prove the math across every layer. Tiled kernels cut memory reads 28.6 times in lab01. Compressed history cuts chat RAM 96.5 percent in lab02. Capping straggler workers speeds RLVR training 3.91 times in lab05. Splitting read and write pools cuts slowest-1% reply waits 18.8 times in lab06. Step checks plus history compaction cut cost per verified solve 40.9 times in lab07. Layered guardrails cut safety bypasses 20.6 times in lab08.

---

## Slide 12 — AetherStack's Unique Value Proposition

**Title:** Neutral Cross-Plane Control Plane Above Any Chip or Model

**Layered Bridge Architecture (Inline SVG):**
- **Enterprise Buyers & Coding Agents:** Send multi-step tasks with explicit cost, latency, and safety budgets.
- **AetherStack Control Plane (4 Reference Services):**
  - `app/backend/` — FastAPI policy, tenant budgets, approvals, and SHA-256 evidence records.
  - `services/router-go/` — Multicore Go router splitting prompt-read pools from reply-write pools.
  - `services/orchestrator/` — Step-checked agent loops with history compaction and bounded retries.
  - `services/guardrails/` — Layered input, tool, and output safety checks independent of model vendors.
- **Tenant Custody Layer:** Postgres 16 RLS row isolation + append-only WORM logs + external KMS keys.
- **Pluggable Underlying Fleets:** Any Plane 1 chip, any Plane 2 model API, any Plane 3 verifier, any Plane 4 serving engine.

**Speaker Notes:**
AetherStack turns those five white-space wedges into one clean control plane. It sits neutrally above any chip, model vendor, verifier, or serving engine. Four working reference services already exist in this repository. The FastAPI backend enforces policy and SHA-256 pinned evidence. The Go router splits heavy prompt reads from live reply writes. The orchestrator runs step checks and compacts bulky logs. The guardrails sidecar screens prompts, tool calls, and replies. Underneath, Postgres 16 RLS and WORM/KMS adapters keep every tenant isolated and auditable.

---

## Slide 13 — Enterprise & Investor Diligence Q&A

**Title:** Four Hard Questions With Direct Evidence-Backed Answers

1. **Will frontier model labs absorb this control plane?**
   - Model labs sell their own tokens and face a direct conflict routing traffic to rival models.
   - Enterprises need a neutral broker that switches models and chips without rewriting policies.
2. **Why not just buy faster silicon or cheaper APIs?**
   - Faster chips speed single words, yet `lab07` proves unchecked 20-step agents still waste 40.9× on retries.
   - Real budget control requires coupling serving queues, step checks, and history compaction.
3. **How do you handle patent risk from hyperscalers?**
   - Crowded filings target single-chip interconnects and single-node cache tricks.
   - AetherStack focuses on open cross-plane orchestration, subject to formal patent counsel review before commercial launch.
4. **What is built today versus what needs partners?**
   - Four reference services, 33 K8s manifests, 13 Zero-GPU labs, and 12 SHA-256 guides run locally today.
   - Live cluster benchmarks, customer workloads, and independent security audits remain external partner gates.

**Speaker Notes:**
Investors and enterprise buyers always ask four direct questions. First, why will model labs not own this layer? Because single vendors do not want neutral routing to cheaper rivals. Second, why not buy faster chips? Because lab07 proves unchecked retries waste 40.9 times more than raw token savings. Third, what about patent risk? We map crowded single-layer filings clearly and require formal counsel review before commercial release. Fourth, what is real today? You can run our four services and thirteen labs locally right now.

---

## Slide 14 — Honest Milestones & Partner Call to Action

**Title:** Built in Repo Today vs. External Partner Cutover Gates

**Built & Verified in Repository Today:**
- **4** Reference Services (`app/backend/`, `services/router-go/`, `services/orchestrator/`, `services/guardrails/`)
- **33** Kubernetes Resource Manifests (`deploy/k8s/`) + Postgres 16 RLS (`deploy/db/`)
- **13** Passing Zero-GPU Labs (`python3 labs/run_all_labs.py`)
- **12** SHA-256 Pinned Plain Guides + 3 Visual Decks (`slides/`)

**External Partner Cutover Gates (Required Before Release):**
1. **Design Partner Workloads:** Run real multi-step enterprise workflows with measured cost-per-solve baselines.
2. **Live Cluster Telemetry:** Validate RDMA split-pool latency on real customer GPU clusters.
3. **Independent Security & Patent Review:** Complete third-party pen testing and formal freedom-to-operate counsel review.
4. **Human Meaning & Production Sign-Off:** Flip `claims_allowed` and `production_authorized` only after external owner approval.

**Governance Gate:** `claims_allowed: false` · `production_authorized: false`

**Call to Action:** Clone the repo, run `python3 labs/run_all_labs.py` in seconds, and bring one real multi-step workflow to test.

**Speaker Notes:**
We finish with clear separation between local code and external release gates. On the left is everything built and verifiable inside this repository today. On the right are the four external gates required before production authorization. We need design partner workflows, live cluster measurements, independent security and patent counsel review, and human sign-off. Until those gates pass, `claims_allowed: false` and `production_authorized: false` remain explicit. Run our offline labs on your laptop today, and bring one real workflow to test with us.
