# AetherStack: Cut the Real Cost of Verified AI Work

**12-Slide Investor & Commercial Pitch Deck (Plain-English Companion)**

- **Repository:** `mehtama1234/berkeley-ee290-scalable-ai-concepts-research`
- **Interactive Deck:** `slides/investor-deck.html`
- **Evidence Boundary:** All numbers come from fixed-input Zero-GPU labs (`labs/lab01` through `labs/lab13`) and verified repository services.
- **claims_allowed:** `false`
- **production_authorized:** `false`

> **Zero Assumed Background:** Every technical term is explained in everyday English first. Press **W** in `slides/investor-deck.html` to open the Plain-English Word Key on any slide.

---

## AetherStack: Cut the Real Cost of Verified AI Work

**Core Message:**
- AI buyers pay for total finished tasks, not cheap word-piece prices.
- AetherStack is an open-core control plane built on five linked engineering layers.
- It separates request routing, step checks, safety rules, and audit logs from model vendors.
- Teams verify every speedup locally before spending on live GPU clusters.

**Verified Repository Inventory Today:**
- Reference services: `app/backend/`, `services/router-go/`, `services/orchestrator/`, `services/guardrails/`.
- Kubernetes resource manifests: `deploy/k8s/`.
- Deterministic Zero-GPU labs: `labs/lab01`–`labs/lab13`.
- SHA-256 pinned plain-English guides: `research/plain-guides/`.

**Visual:** `../research/assets/illustrations/hero_five_plane_flywheel_25d.jpg` (`object-fit: contain`).

**Governance Gate:** `claims_allowed: false` · `production_authorized: false`. No customer logos, ARR, or invented TAM figures appear in this deck.

**Speaker Notes:**
Welcome. AetherStack solves one clear budget problem for enterprise AI teams. Cheap word-piece prices hide expensive failed runs and silent retries. Our platform separates request routing, automated step checks, safety enforcement, and audit custody from any single model vendor. Everything shown today is grounded in code you can inspect now. We ship four reference services, thirty-three Kubernetes manifests, thirteen Zero-GPU labs, and twelve SHA-256 pinned plain guides. Both `claims_allowed: false` and `production_authorized: false` stay explicit until external owners sign off on live workloads. Press W at any time for the plain-English word key.

---

## Cheaper Word Prices Still Produce Higher Monthly AI Bills

**5-Whys Causal Chain Behind Rising AI Bills:**
1. **Why 1 — Rising Bills:** Model vendors cut per-word prices every quarter, yet monthly enterprise AI bills keep rising.
2. **Why 2 — Silent Retries:** Multi-step software agents fail often when nobody checks intermediate work between steps.
3. **Why 3 — Multiplying Error:** At 90% per-step reliability, a 20-step unchecked task finishes cleanly only **12.2%** of the time (`lab07`).
4. **Why 4 — Re-Sending Raw Logs:** Failed runs restart from scratch and resend **325,000** raw tool log words, multiplying total spend per verified solve (`lab07`).
5. **Why 5 — Queue Blocking:** Mixing prompt reading with live replies stalls the slowest 1% of replies at **338 ms** instead of **18 ms** (`lab06`). That hits `waiting_or_movement` and `feedback_or_delay`.

- **Direct Fix (`lab07`):** Adding automatic step checks and compact history raises 20-step completion from **12.2%** to **88.0%**.

**Speaker Notes:**
Buyers often ask why their AI bill grows even as word-piece prices fall. The physical cause is multiplying step error plus silent retry spend. When an AI agent runs twenty steps without automatic checks, a small error at each step compounds fast. Our offline lab shows completion drops to 12.2 percent. Teams then restart failed tasks and resend 325,000 raw log words. That unchecked loop wastes most spend on failed runs instead of finished answers. Meanwhile, mixing heavy prompt reading with live replies freezes the slowest 1% of user replies at 338 milliseconds. Lower word prices cannot fix broken system control.

---

## Every AI Infrastructure Bill Hits One of Six Hard Limits

**Six Fundamental Limits Behind Every Surprise Bill (Inline SVG Diagnostic):**
1. **Waiting or Movement (`waiting_or_movement`):** Chips wait on slow main chip memory wires; single-user math runs at **0.3%** chip use (`lab01`).
2. **Boundary Constraint (`boundary_constraint`):** Long saved chat notes fill chip memory; 128,000 words take **240.0 GiB** uncompressed (`lab02`).
3. **Feedback or Delay (`feedback_or_delay`):** Skipping automatic checks between steps drops 20-step task completion to **12.2%** (`lab07`).
4. **Sample Support (`sample_support`):** Hard prompts leave **66.3%** zero-signal training groups (`lab05`); 8 passes yield **6.59T** effective words (`lab04`).
5. **Information (`information`):** Raw tool logs bloat prompts to **325,000** words (`lab07`); flat step sizes stall on uneven slopes (`lab04`).
6. **Incentive or Proxy Gap (`incentive_or_proxy_gap`):** Per-word billing hides retry waste, and base refusal filters allow **37.5%** bypass (`lab08`).

**Why Single-Layer Tuning Wastes Budget:**
- Buying faster AI chips cannot fix a **338 ms** serving queue stall or an unchecked multi-step agent retry loop.
- Real cost control requires one control plane that measures and bounds all six physical limits together.

**Speaker Notes:**
Every surprise AI bill comes from one of six physical limits. First, chips spend most of their time waiting on slow main chip memory wires. Second, saved chat notes hit hard chip memory walls long before math speed runs out. Third, delayed feedback lets small agent mistakes multiply across twenty steps. Fourth, weak training samples waste cluster hours with zero learning signal. Fifth, bloated raw logs bury useful facts in hundreds of thousands of words. Sixth, pricing per word rewards long retries instead of finished work. Teams that tune only one layer move the bottleneck somewhere else. AetherStack models all six limits in one shared control plane.

---

## One Shared Control Layer Stops Retries, Tail Pauses, and Audit Gaps Together

**Four Isolated Services Enforcing Budgets, Routing, Checks, and Safety (Inline SVG Architecture):**
1. **Control Plane Service (`app/backend/`):** Policy service managing tenant budgets, human approvals, and SHA-256 pinned evidence records.
2. **Multi-Core Serving Router (`services/router-go/`):** Parallel Go router exposing `/readyz`, splitting prompt-reading pools from reply-writing pools.
3. **Task Orchestrator (`services/orchestrator/`):** Runs multi-step jobs with automatic step checks, short state summaries, and bounded retries.
4. **Safety Sidecar (`services/guardrails/`):** Layered input, tool, and output checks running independently of any model vendor.

**Shared Enterprise Custody Adapters:**
- **Database Tenant Row Locks (`deploy/db/`):** Postgres 16 database tenant row locks (`RLS`) prevent any customer from reading another customer's rows.
- **Append-Only Audit Custody (`services/audit_retention/`):** Append-only customer logs (`WORM`) and external signing keys (`KMS`) produce tamper-evident records.

**Speaker Notes:**
AetherStack is not a slide concept. The repository contains four working reference services built for strict customer isolation. The backend control plane owns tenant budgets, policy rules, and SHA-256 pinned records. The Go serving router separates heavy prompt reading from steady reply writing so long prompts never stall active chats. The orchestrator runs automatic step checks and shrinks raw tool logs so prompts stay small. The safety sidecar screens inputs, tool calls, and replies outside the model vendor. Underneath, Postgres 16 database tenant row locks isolate every customer, while append-only logs and external signing keys protect audit trails.

---

## Why Every Core Speedup Comes From Fixing One Physical Bottleneck

**Six Physical Bottlenecks Modeled Offline (`python3 labs/run_all_labs.py`):**
- **On-Chip Attention Tiling (`lab01`):** Keeps small score blocks in fast chip memory (`SRAM`) instead of writing a `2.0 GiB` table to slow main memory.
- **Shared Compressed Notes (`lab02`):** Shrinks a 128k-word saved chat cache from `240.0 GiB` down to `8.44 GiB` so multiple chats fit in chip memory.
- **Independent Rollout Workers (`lab05`):** Caps long straggler answers (`16,000` words) and decouples rollout generation from weight updates so fast chips stay busy.
- **Split Read/Write Pools (`lab06`):** Isolates heavy `320 ms` prompt reads from reply writes over fast `400G` links, keeping slowest-1% waits at `18 ms` instead of `338 ms`.
- **Checked Step Harness (`lab07`):** Automatic step checks plus log compaction (`325,000 -> 50,000` words) lift 20-step completion from `12.2%` to `88.0%`.
- **Layered Runtime Safety (`lab08`):** Four runtime safety checks catch attacks that bypass base model refusal, dropping synthetic bypass from `37.5%` to `1.8%`.

**Open Formulas Beat Opaque Vendor Benchmarks:**
- Any buyer or investor can run `python3 labs/run_all_labs.py` on a standard laptop with zero AI chips.
- Every formula is open, deterministic, and separated from unverified live cluster claims.

**Speaker Notes:**
Before asking any enterprise for live cluster time, we prove the physical math in open, repeatable code. Anyone can run `python3 labs/run_all_labs.py` on a normal laptop in seconds. The thirteen Zero-GPU labs model six major physical bottlenecks. Small-block on-chip reads keep attention tiles in fast chip memory instead of slow main memory. Shared compressed notes shrink long-chat memory from 240 gigabytes down to 8.44 gigabytes. Capping slow straggler workers keeps reasoning chips from waiting on one long answer. Splitting prompt reading from reply writes stops heavy prompts from freezing active chats. Checked agent loops catch errors early and trim bulky tool logs. Four runtime safety checks catch attacks that slip past base refusal.

---

## Five Physical Shifts Reshaping AI Costs From 2026 to 2031

**Five-Plane Trajectory: Today -> 3–5 Years (Inline SVG Board):**
- **Plane 1 — Silicon & Math Blocks:** 16-bit memory-bound chips -> 4-bit compact weights (`W4A16`) lifting interactive chip use from **21.7%** to **86.7%** (`lab09`).
- **Plane 2 — Models & Saved Notes:** Dense full-history models -> sparse specialist layers with compressed saved chat notes (`2.145 GiB` at 32k words, `lab11`).
- **Plane 3 — Training & Automatic Checks:** Human-rated text loops -> automatic answer checks and smaller models trained longer (`lab04`, `lab12`).
- **Plane 4 — Serving Fabrics:** Mixed single-pool servers -> split prompt-read and reply-write pools linked by fast inter-server cables (`RDMA`, `lab06`).
- **Plane 5 — Agent Control Planes:** Unchecked per-word chat wrappers -> outcome-billed harnesses with runtime safety and append-only custody (`lab07`, `lab08`).

**Speaker Notes:**
Over the next three to five years, AI infrastructure shifts across all five engineering planes. On Plane 1, compact 4-bit weights cut memory traffic fourfold and lift interactive chip use. On Plane 2, sparse specialist models and compressed saved chat notes shrink long-context memory dramatically. On Plane 3, automatic answer checks replace slow manual grading. On Plane 4, serving fleets split prompt reading from reply writing over fast inter-server cables. On Plane 5, buyers stop paying for raw word streams and adopt checked agent control planes. AetherStack is built specifically for this five-plane convergence.

---

## Five Buyer Wedges Where Neutral Control Beats Single-Vendor Clouds

**Five Concrete Enterprise Buyer Wedges:**
1. **Cross-Model Evaluation:** Score compact models plus retries against large models using real verified solve costs (`lab09`).
2. **Neutral Retry-Cost Accounting:** Track exact spend per finished workflow across multiple model providers without vendor bias.
3. **Tenant-Owned Audit Custody:** Keep append-only SHA-256 audit chains inside the buyer's own database and external signing keys (`KMS`).
4. **Multi-Pool Serving Routers:** Run our Go router across mixed cloud and local chip pools to eliminate **338 ms** reply pauses.
5. **Runtime Safety Sidecars:** Enforce one consistent safety policy across open-weight and hosted models (`37.5% -> 1.8%` synthetic bypass in `lab08`).

**Model Vendors Profit From Raw Word Volume, Including Retries:**
- Cloud model vendors earn revenue on raw word volume, including wasted retries.
- Regulated buyers need a neutral control plane that works across every model and cloud.

**Speaker Notes:**
Enterprise teams rarely want to replace their entire cloud stack on day one. They adopt AetherStack through five focused commercial wedges. First, cross-model evaluation shows where a compact model with automatic checks beats a giant model on solve cost. Second, neutral retry-cost accounting exposes hidden waste across every vendor bill. Third, tenant-owned audit custody keeps append-only records under the customer's own external signing keys. Fourth, our Go serving router stops latency spikes across mixed chip pools. Fifth, the runtime safety sidecar applies one uniform rule set across both hosted and open-weight models. Cloud vendors sell raw words; we govern verified outcomes.

---

## Why Compact Logs and Step Checks Collapse Cost per Verified Task

**Cost Waterfall: Unchecked Loop vs. Verified Harness (Inline SVG — `lab07`):**
- **Unchecked 20-Step Loop:** **325,000** raw prompt words × **12.2%** pass rate = most runs fail and restart with bloated raw logs.
- **Compact + Checked Harness:** **50,000** compacted words × **88.0%** pass rate = catch errors early and keep context tight.

**Open-Core Commercial Model (No Invented Pricing or Revenue):**
- **Community Tier: Zero-Cost Proof on Any Laptop:** Free access to all Zero-GPU labs, plain guides, and local reference services.
- **Enterprise Tier:** Paid governance for database tenant row locks (`RLS`), company sign-in (`OIDC`), and multi-cluster routing. Also includes append-only logs (`WORM`) and external signing keys (`KMS`).
- **Commercial Alignment:** Pricing tracks verified workflow capacity and tenant compliance modules, never raw retry volume.

**Speaker Notes:**
This chart compares two ways to finish the same twenty-step task, using exact inputs from Lab 07. An unchecked loop sends 325,000 raw log words and succeeds only 12.2 percent of the time. Buyers pay over and over for failed attempts. Our checked harness shrinks logs to 50,000 words and verifies each step, raising completion to 88 percent. Catching errors early and trimming raw logs eliminates compounding retry bills. Our commercial model follows an open-core path. Engineers adopt the free labs, guides, and local stack first. Enterprises later license database tenant row locks, external company sign-in, append-only logs, and production routing support.

---

## Four Structural Locks Compound Value With Every Checked Workflow

**Audit Custody and Routing History Stay Inside the Buyer's Layer:**
1. **SHA-256 Source Pinning:** Every guide, rule, and evidence record pins exact file hashes so teams verify provenance without guesswork.
2. **Append-Only Tenant Audit Chains:** Every routing, check, and safety decision writes to a tamper-evident log owned by the tenant.
3. **Cross-Plane Physical Modeling:** Connecting hardware memory limits, serving queues, and agent retry math avoids blind guesswork.
4. **Zero Vendor Lock-In:** Switching underlying models or GPU clouds requires changing a routing rule, not rebuilding applications or audits.

**Swapping Model Vendors Takes One Routing Rule, Not a Rewrite:**
- Each verified workflow adds real pass-rate data, verifier rules, and routing thresholds owned by the customer's control plane.

**Speaker Notes:**
Why is this control plane hard to displace once a team adopts it? Four structural properties compound over time. First, SHA-256 pinning ties every policy and research claim to exact source bytes. Second, append-only audit chains accumulate an irreplaceable compliance record of every routing and safety decision. Third, our cross-plane physical models link chip memory, serving queues, and retry economics in one system. Fourth, buyers avoid model lock-in because routing and verification live outside the model vendor. Every workflow a tenant adds makes their control plane stricter and more central to daily operations.

---

## Teams Verify Every Cost and Safety Ratio Before Signing a Cloud Contract

**Four Self-Serve Steps From Plain Guide to Local Stack:**
1. **Read in Plain English:** Start with SHA-256 pinned plain guides (`research/plain-guides/`) written with zero assumed background.
2. **Run Zero-GPU Labs:** Execute `python3 labs/run_all_labs.py` on any laptop to verify every speedup number locally.
3. **Test the What-If Sandbox:** Explore interactive knobs in the static editorial site (`site/`) with zero login or cloud keys.
4. **Deploy Local Services:** Boot the reference stack with `deploy/docker-compose.yml` and plug in a real team workload.

**Running Open Code Locally Builds Faster Trust Than Sales Demos:**
- Engineers trust code they can run offline in ten seconds far more than opaque marketing benchmarks.

**Speaker Notes:**
Enterprise software sells faster when engineers can verify it before booking a sales call. AetherStack uses a four-step zero-login adoption path. First, any reader can study our plain-English guides with zero hardware background. Second, engineers run thirteen Zero-GPU labs locally in seconds to verify every claim. Third, teams test trade-offs in our static What-If Sandbox with no login required. Fourth, developers launch the four-service Docker Compose stack and attach a real internal workflow. By the time a security or platform lead reviews the Kubernetes manifests, their engineering team already trusts the math.

---

## No Customer Data Runs Without Row Locks, Append-Only Logs, and Owner Sign-Off

**Autoscaling, Network Isolation, and Live Alerts Ready for Audit (`deploy/` & `services/`):**
- **External Company Sign-In (`OIDC`):** Connects to the buyer's existing sign-in system in `deploy/k8s/oidc-and-custody-config.example.yaml`.
- **Database Tenant Row Locks (`RLS`):** Postgres 16 enforces row isolation directly inside the database (`deploy/db/`).
- **Append-Only Logs & External Signing Keys (`WORM` / `KMS`):** Tamper-evident audit retention and customer-owned key adapters (`services/audit_retention/`).
- **Cluster Resilience (`deploy/k8s/`):** Manifests cover automatic server scaling (`HPA`), uptime budgets (`PDB`), network isolation rules, and encrypted web links (`TLS`).
- **Live Monitoring (`deploy/observability/`):** Prometheus metrics collectors and Grafana dashboards track router health and safety blocks.

**Live Cutover Waits for Customer Keys and Owner Sign-Off:**
- Code and manifests are ready for external review; live production cutover still requires customer credentials, keys, and sign-off.

**Speaker Notes:**
Regulated teams in finance, healthcare, and software cannot deploy toy prototypes. That is why enterprise controls live in the repository from day one. We provide external company sign-in templates, Postgres 16 database tenant row locks, and append-only audit logs with external signing keys. Thirty-three cluster manifests configure automatic server scaling, uptime budgets, network isolation, and encrypted web links. Live dashboards track router health and safety blocks. Just as important, we stay honest about boundaries. These manifests are ready for security review, while live production cutover waits for external owner credentials and cluster sign-off.

---

## What Works Today — and What a Live Pilot Proves Next

| Verified Locally Today (`false` Gates Active) | External Partner Milestones (Required to Flip Gates to `true`) |
| --- | --- |
| **Reference services** wired with `/readyz`, orchestrator, and safety sidecar | **Live cluster deployment** on partner Kubernetes with real encrypted links (`TLS`) and sign-in (`OIDC`) |
| **Cluster manifests** (autoscaling `HPA`, uptime budgets `PDB`, network isolation, alerts) | **External security audit** and pen-test sign-off by partner security owners |
| **Zero-GPU deterministic labs** passing offline in seconds | **Live chip workload traces** validating real traffic against offline lab models |
| **SHA-256 plain guides** & concept packets (`draft_awaiting_meaning_review`) | **Human meaning review** approving packets to flip `claims_allowed: true` |
| **Database tenant row locks (`RLS`) + append-only (`WORM` / `KMS`) adapters** tested locally | **External append-only bucket & signing key custody** to flip `production_authorized: true` |

**Explicit Governance Status:**
- `claims_allowed: false`
- `production_authorized: false`

**Call to Action for Design Partners & Investors:**
1. Clone the repository and run `python3 labs/run_all_labs.py`.
2. Open `slides/investor-deck.html` and press **W** to test the Plain-English Word Key.
3. Bring one real multi-step AI workflow to run our side-by-side verified-outcome benchmark.

**Speaker Notes:**
We close with full transparency on where AetherStack stands today. On the left is everything verified inside this repository today. We ship four reference services, thirty-three cluster manifests, thirteen passing Zero-GPU labs, twelve plain guides, and local custody adapters. On the right are the five external partner milestones required before we flip `claims_allowed` and `production_authorized` from false to true. We need real partner workloads, live cluster credentials, independent security review, and human meaning review. If you want to cut verified AI spend with open math, run our offline labs today and bring one real workflow to test with us.
