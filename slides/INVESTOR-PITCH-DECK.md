# AetherStack: Cut the Real Cost of Verified AI Work

**12-Slide Investor & Commercial Pitch Deck (Plain-English Companion)**

- **Repository:** `mehtama1234/berkeley-ee290-scalable-ai-concepts-research`
- **Interactive Deck:** `slides/investor-deck.html`
- **Evidence Boundary:** All numbers come from fixed-input Zero-GPU labs (`labs/lab01` through `labs/lab13`) and verified repository services.
- **claims_allowed:** `false`
- **production_authorized:** `false`

> **Zero Assumed Background:** Every technical term is explained in everyday English first. Press **W** in `slides/investor-deck.html` to open the Plain-English Word Key on any slide.

---

## Slide 01 — Title & Core Thesis

**Title:** AetherStack: Cut the Real Cost of Verified AI Work

**Core Message:**
- AI buyers pay for total finished tasks, not cheap word-piece prices.
- AetherStack is an open-core control plane built on five linked engineering layers.
- It separates request routing, step checks, safety rules, and audit logs from model vendors.
- Teams verify every speedup locally before spending on live GPU clusters.

**Verified Repository Inventory Today:**
- **4** deployed reference services (`app/backend/`, `services/router-go/`, `services/orchestrator/`, `services/guardrails/`)
- **33** Kubernetes resource manifests (`deploy/k8s/`)
- **13** deterministic Zero-GPU labs (`labs/lab01`–`labs/lab13`)
- **12** SHA-256 pinned plain-English guides (`research/plain-guides/`)

**Visual:** `../research/assets/illustrations/hero_five_plane_flywheel_25d.jpg` (`object-fit: contain`).

**Governance Gate:** `claims_allowed: false` · `production_authorized: false`. No customer logos, ARR, or invented TAM figures appear in this deck.

**Speaker Notes:**
Welcome. AetherStack solves one clear budget problem for enterprise AI teams. Cheap word-piece prices hide expensive failed runs and silent retries. Our platform separates request routing, automated step checks, safety enforcement, and audit custody from any single model vendor. Everything shown today is grounded in code you can inspect now. We ship four reference services, thirty-three Kubernetes manifests, thirteen Zero-GPU labs, and twelve SHA-256 pinned plain guides. Both `claims_allowed: false` and `production_authorized: false` stay explicit until external owners sign off on live workloads. Press W at any time for the plain-English word key.

---

## Slide 02 — The Buyer Problem

**Title:** Cheaper Tokens Still Produce Higher Monthly AI Bills

**Key Points:**
- Model vendors cut per-word prices every quarter, yet enterprise monthly AI bills keep rising.
- Multi-step software agents fail often when nobody checks work between steps.
- At 90% per-step reliability, a 20-step task finishes cleanly only **12.2%** of the time (`lab07`).
- Adding step checks and compact history raises 20-step completion from **12.2%** to **88.0%** (`lab07`).
- Unchecked retry loops inflate cost per verified answer by **40.9x** (`lab07`).
- Mixing long prompt reading with live replies freezes the slowest 1% of replies at **338 ms** instead of **18 ms** (`lab06`).

**Speaker Notes:**
Buyers often ask why their AI bill grows even as token prices fall. The answer is hidden retry spend. When an AI agent runs twenty steps without automated checks, a small error at each step multiplies fast. Our offline lab shows completion drops to 12.2 percent. Teams then re-run failed tasks from scratch and resend 325,000 raw log words. That unchecked loop costs 40.9 times more per finished answer than a checked workflow. Meanwhile, mixing long prompt reads with live replies stalls user wait times at 338 milliseconds. Lower word prices cannot fix broken system control.

---

## Slide 03 — Why Now (Six Physical Limits)

**Title:** Every AI Infrastructure Bill Hits One of Six Hard Limits

**Six Fundamental Limits (Inline SVG Diagnostic):**
1. **Waiting or Movement (`waiting_or_movement`):** Chips wait on slow memory wires; single-user math runs at **0.3%** chip use (`lab01`).
2. **Boundary Constraint (`boundary_constraint`):** Long chat history fills chip RAM; 128k words take **240.0 GiB** uncompressed (`lab02`).
3. **Feedback or Delay (`feedback_or_delay`):** Skipping checks between steps drops 20-step task completion to **12.2%** (`lab07`).
4. **Sample Support (`sample_support`):** Hard prompts give **66.3%** zero-signal training groups (`lab05`); 8 data passes yield **6.59T** effective words (`lab04`).
5. **Information (`information`):** Raw tool logs bloat prompts to **325,000** words (`lab07`); flat updates stall on uneven slopes (`lab04`).
6. **Incentive or Proxy Gap (`incentive_or_proxy_gap`):** Cheap per-word metrics hide retry costs, and base refusal filters allow **37.5%** bypass (`lab08`).

**Why Single-Layer Tuning Wastes Budget:**
- Buying faster GPUs does not fix a **338 ms** serving queue stall or a **40.9x** agent retry loop.
- Real cost control requires one control plane that tracks all six physical limits together.

**Speaker Notes:**
Every surprise AI bill comes from one of six physical limits. First, chips spend most of their time waiting on memory movement. Second, saved conversation history hits hard chip memory walls. Third, delayed feedback lets small agent mistakes compound across twenty steps. Fourth, weak training samples waste cluster hours with zero learning signal. Fifth, bloated raw logs bury useful facts in hundreds of thousands of words. Sixth, pricing per word rewards long retries instead of finished work. Teams that tune only one layer move the bottleneck somewhere else. AetherStack models all six limits in one shared control plane.

---

## Slide 04 — The Product (Four Deployed Services)

**Title:** One Shared Control Plane Separating Routing, Policy, Jobs, and Safety

**Four Reference Services in This Repository (Inline SVG Architecture):**
1. **Control Plane API (`app/backend/`):** FastAPI service managing tenant policy, budgets, approvals, and SHA-256 pinned evidence.
2. **Go Serving Router (`services/router-go/`):** Multicore Go router exposing `/readyz`, splitting prompt-read pools from reply-write pools.
3. **Task Orchestrator (`services/orchestrator/`):** Runs multi-step jobs with automated step checks, history compaction, and bounded retries.
4. **Safety Sidecar (`services/guardrails/`):** Layered input, tool, and output checks running independently of the model vendor.

**Shared Enterprise Custody Adapters:**
- **Postgres 16 RLS (`deploy/db/`):** Database-enforced row isolation so tenants never read another tenant's rows.
- **Audit Retention (`services/audit_retention/`):** Append-only WORM storage and external KMS key adapters for tamper-evident logs.

**Speaker Notes:**
AetherStack is not a slide concept. The repository contains four working reference services wired for enterprise isolation. The FastAPI control plane owns tenant budgets, policy rules, and SHA-256 pinned records. The Go serving router splits heavy prompt reading from steady reply writing and exposes a health-checked `/readyz` endpoint. The orchestrator enforces automated step checks and compacts raw tool output so prompts stay small. The safety sidecar screens inputs, tool calls, and replies outside the model itself. Underneath, Postgres 16 row-level security isolates every tenant, while WORM and KMS adapters protect append-only audit trails.

---

## Slide 05 — Verified Offline Proof

**Title:** Thirteen Deterministic Zero-GPU Labs Anyone Can Run in Seconds

**Verified Offline Lab Deltas (Inline SVG Bar Chart — `python3 labs/run_all_labs.py`):**
- **28.6x** chip memory traffic cut via tiled attention (`lab01`)
- **96.5%** saved history memory cut via compressed history (`240.0 GiB -> 8.44 GiB`, `lab02`)
- **3.91x** training step speed gain by removing lockstep worker waits (`lab05`)
- **18.8x** slowest-1% reply wait cut via split read/write serving pools (`338 ms -> 18 ms`, `lab06`)
- **40.9x** cost per verified solve cut via step checks plus history compaction (`lab07`)
- **20.6x** hosted safety bypass cut via layered guardrails (`37.5% -> 1.8%`, `lab08`)

**Why Offline Reproducibility Matters:**
- Any buyer or investor can run `python3 labs/run_all_labs.py` on a standard laptop with zero GPUs.
- Every formula is open, deterministic, and separated from unverified live cluster claims.

**Speaker Notes:**
Before asking any enterprise for GPU time, we prove the math in open, repeatable code. Anyone can run `python3 labs/run_all_labs.py` on a normal laptop in seconds. The thirteen Zero-GPU labs measure six major physical deltas. Tiled chip reads cut memory traffic by 28.6 times. Compressed history cuts long-chat memory by 96.5 percent. Capping slow straggler workers speeds training steps by 3.91 times. Splitting prompt reads from reply writes cuts worst-case reply wait by 18.8 times. Checked agent loops cut cost per finished task by 40.9 times. Layered guardrails cut bypass rates by 20.6 times.

---

## Slide 06 — The Next 3–5 Years (2026–2031)

**Title:** Five Structural Shifts Reshaping AI Infrastructure

**Five-Plane Trajectory: Today -> 3–5 Years (Inline SVG Board):**
- **Plane 1 — Silicon & Kernels:** 16-bit memory-bound chips -> low-bit chip co-design (`W4A16` lifts interactive chip use from **21.7%** to **86.7%**, `lab09`).
- **Plane 2 — Model & Parallelism:** Dense full-history models -> ultra-sparse specialist layers with compressed history (**56.9x** KV shrink, `lab11`).
- **Plane 3 — Training & Verifiers:** Human-rated text loops -> automated verifier factories and overtrained compact models (`lab04`, `lab12`).
- **Plane 4 — Serving Fabrics:** Mixed single-pool servers -> split prompt-read and reply-write pools linked by high-speed RDMA cables (`lab06`).
- **Plane 5 — Agent Control Planes:** Unchecked per-token chat wrappers -> outcome-billed harnesses with runtime safety and audit custody (`lab07`, `lab08`).

**Speaker Notes:**
Over the next three to five years, AI infrastructure shifts across all five engineering planes. On Plane 1, low-bit weights and chip co-design lift interactive hardware use fourfold. On Plane 2, sparse specialist models and compressed history shrink memory by more than fifty times. On Plane 3, automated test verifiers replace slow manual grading. On Plane 4, serving fleets split prompt reading from reply writing over fast RDMA cables. On Plane 5, buyers stop paying for raw token streams and adopt checked agent control planes. AetherStack is built specifically for this five-plane convergence.

---

## Slide 07 — Commercial Opportunities & Buyer Wedges

**Title:** Where Independent Control Planes Win Alongside Cloud Providers

**Five Concrete Enterprise Buyer Wedges:**
1. **Cross-Model Evaluation:** Score compact models plus retries against large models using real verified solve costs (`12.9x` gap in `lab09`).
2. **Neutral Retry-Cost Accounting:** Track exact spend per finished workflow across multiple model APIs without vendor bias.
3. **Tenant-Owned Audit Custody:** Keep append-only SHA-256 audit chains inside the buyer's own database and KMS keys.
4. **Multi-Pool Serving Routers:** Run our Go router across mixed cloud and on-premise GPU pools to eliminate **338 ms** latency spikes.
5. **Runtime Safety Sidecars:** Enforce one consistent guardrail policy across open-weight and hosted models (`20.6x` bypass drop in `lab08`).

**Why Cloud Providers Leave This Open:**
- Cloud model vendors earn revenue on raw token volume, including wasted retries.
- Regulated buyers need a neutral control plane that works across every model and cloud.

**Speaker Notes:**
Enterprise teams rarely want to replace their entire cloud stack on day one. They adopt AetherStack through five focused commercial wedges. First, cross-model evaluation shows where a compact model with automated checks beats a giant model on solve cost. Second, neutral retry-cost accounting exposes hidden waste across every vendor bill. Third, tenant-owned audit custody keeps immutable records under the customer's own encryption keys. Fourth, our Go serving router stops latency spikes across mixed GPU pools. Fifth, the runtime safety sidecar applies one uniform rule set across both hosted and open-weight models. Cloud vendors sell raw tokens; we govern verified outcomes.

---

## Slide 08 — Business Model & Unit Economics

**Title:** Moving From Per-Token Spend to Cost per Verified Outcome

**Cost Waterfall: Unchecked Loop vs. Verified Harness (Inline SVG — `lab07`):**
- **Unchecked 20-Step Loop:** **325,000** raw prompt words × **12.2%** pass rate = heavy retry waste (**40.9x** higher cost per verified solve).
- **Compact + Checked Harness:** **50,000** compacted words (**6.5x** smaller) × **88.0%** pass rate (**7.24x** higher) = **40.9x** lower cost per verified solve.

**Open-Core Commercial Model (No Invented Pricing or Revenue):**
- **Community Tier (Open Repo):** Free access to all 13 Zero-GPU labs, 12 plain guides, and local reference services.
- **Enterprise Tenant License (Planned):** Paid support and governance controls for Postgres 16 RLS, OIDC identity, WORM/KMS custody, and multi-cluster routing.
- **Commercial Alignment:** Pricing tracks verified workflow capacity and tenant compliance modules, never raw retry volume.

**Speaker Notes:**
This chart compares two ways to finish the same twenty-step task, using exact numbers from Lab 07. An unchecked loop sends 325,000 raw log words and succeeds only 12.2 percent of the time. Buyers pay over and over for failed attempts. Our checked harness compacts logs to 50,000 words and verifies each step, raising completion to 88 percent. That cuts cost per verified solve by 40.9 times. Our commercial model follows an open-core path. Engineers adopt the free labs, guides, and local stack first. Enterprises later license tenant isolation, OIDC identity, external WORM custody, and production routing support.

---

## Slide 09 — Defensible Moat

**Title:** Why This Platform Compounds With Every Tenant Decision

**Four Structural Advantages Built Into the Architecture:**
1. **SHA-256 Source Pinning:** Every guide, rule, and evidence record pins exact file hashes so teams verify provenance without guesswork.
2. **Append-Only Tenant Audit Chains:** Every routing, check, and safety decision writes to a tamper-evident log owned by the tenant.
3. **Cross-Plane Physical Modeling:** Connecting hardware memory limits, serving queues, and agent retry math avoids blind guesswork.
4. **Zero Vendor Lock-In:** Switching underlying models or GPU clouds requires changing a routing rule, not rebuilding applications or audits.

**Compounding Effect:**
- Each verified workflow adds real pass-rate data, verifier rules, and routing thresholds owned by the customer's control plane.

**Speaker Notes:**
Why is this control plane hard to displace once a team adopts it? Four structural properties compound over time. First, SHA-256 pinning ties every policy and research claim to exact source bytes. Second, append-only audit chains accumulate an irreplaceable compliance record of every routing and safety decision. Third, our cross-plane physical models link chip memory, serving queues, and retry economics in one system. Fourth, buyers avoid model lock-in because routing and verification live outside the model vendor. Every workflow a tenant adds makes their control plane smarter, stricter, and more central to daily operations.

---

## Slide 10 — Community & Open-Core Adoption

**Title:** Zero-Login Sandbox, Plain-English Guides, and Reproducible Labs

**Four Zero-Friction Adoption Steps:**
1. **Read in Plain English:** Start with **12** SHA-256 pinned plain guides (`research/plain-guides/`) written with zero assumed background.
2. **Run 13 Zero-GPU Labs:** Execute `python3 labs/run_all_labs.py` on any laptop to verify every speedup number locally.
3. **Test the What-If Sandbox:** Explore interactive knobs in the static editorial site (`site/`) with zero login or cloud keys.
4. **Deploy Local Services:** Boot the 4-service reference stack with `deploy/docker-compose.yml` and plug in a real team workload.

**Why Bottom-Up Adoption Works:**
- Engineers trust code they can run offline in ten seconds far more than opaque marketing benchmarks.

**Speaker Notes:**
Enterprise software sells faster when engineers can verify it before booking a sales call. AetherStack uses a four-step zero-login adoption path. First, any reader can study our twelve plain-English guides with zero hardware background. Second, engineers run thirteen Zero-GPU labs locally in seconds to verify every claim. Third, teams test trade-offs in our static What-If Sandbox with no login required. Fourth, developers launch the four-service Docker Compose stack and attach a real internal workflow. By the time a security or platform lead reviews the Kubernetes manifests, their engineering team already trusts the math.

---

## Slide 11 — Enterprise Trust & Production Cutover

**Title:** Built for Regulated Teams With Explicit External Gates

**Enterprise Controls Already Wired in Code (`deploy/` & `services/`):**
- **OIDC Identity:** External identity provider integration configured in `deploy/k8s/oidc-and-custody-config.example.yaml`.
- **Postgres 16 RLS:** Tenant row-level security policies enforced at the database layer (`deploy/db/`).
- **WORM & KMS Custody:** Append-only audit retention and external key adapters (`services/audit_retention/`).
- **Kubernetes Resilience:** 33 manifests covering HPA autoscaling, PodDisruptionBudgets, NetworkPolicies, and TLS ingress (`deploy/k8s/`).
- **Observability:** Prometheus ServiceMonitors and Grafana dashboards ready for live cluster metrics (`deploy/observability/`).

**Honest Security Posture:**
- Code and manifests are ready for external review; live production cutover still requires customer credentials, keys, and sign-off.

**Speaker Notes:**
Regulated teams in finance, healthcare, and software cannot deploy toy prototypes. That is why enterprise controls live in the repository from day one. We provide OIDC identity templates, Postgres 16 row-level security for tenant isolation, and WORM plus KMS custody adapters for immutable audit logs. Thirty-three Kubernetes manifests configure autoscaling, disruption budgets, network isolation, and TLS ingress. Prometheus and Grafana monitors track router health and safety blocks. Just as important, we stay honest about boundaries. These manifests are ready for security review, while live production cutover waits for external owner credentials and cluster sign-off.

---

## Slide 12 — Honest Milestones & Call to Action

**Title:** What Is Ready Today vs. What External Partners Bring Next

| Verified in Repository Today (`false` Gates Active) | External Partner Milestones (Required to Flip Gates to `true`) |
| --- | --- |
| **4 reference services** wired with `/readyz`, orchestrator, and safety sidecar | **Live cluster deployment** on partner Kubernetes with real TLS and OIDC credentials |
| **33 Kubernetes manifests** (HPA, PDB, NetworkPolicy, ServiceMonitor) | **External security audit** and pen-test sign-off by partner security owners |
| **13 Zero-GPU deterministic labs** passing offline in seconds | **Live GPU workload traces** validating real traffic against offline lab models |
| **12 SHA-256 plain guides** & **12 concept packets** (`draft_awaiting_meaning_review`) | **Human meaning review** approving packets to flip `claims_allowed: true` |
| **Postgres 16 RLS + WORM/KMS adapters** tested in local code | **External WORM bucket & KMS key custody** to flip `production_authorized: true` |

**Explicit Governance Status:**
- `claims_allowed: false`
- `production_authorized: false`

**Call to Action for Design Partners & Investors:**
1. Clone the repository and run `python3 labs/run_all_labs.py`.
2. Open `slides/investor-deck.html` and press **W** to test the plain-English experience.
3. Bring one real multi-step AI workflow to run our side-by-side verified-outcome benchmark.

**Speaker Notes:**
We close with full transparency on where AetherStack stands today. On the left is everything verified inside this repository today. We ship four reference services, thirty-three Kubernetes manifests, thirteen passing Zero-GPU labs, twelve plain guides, and local custody adapters. On the right are the five external partner milestones required before we flip `claims_allowed` and `production_authorized` from false to true. We need real partner workloads, live cluster credentials, independent security review, and human meaning review. If you want to cut verified AI spend with open math, run our offline labs today and bring one real workflow to test with us.
