# AI Startups Cluster Inside Single Planes, Leaving Five Cross-Plane Patent White-Space Gaps Open

> **Governance, Evidence & Legal Boundary**
> - `review_status: draft_awaiting_meaning_review`
> - `claims_allowed: false`
> - `production_authorized: false`
> - **Evidence Scope:** Every numeric benchmark in this survey comes from verified Zero-GPU models (`lab01`, `lab02`, `lab05`, `lab06`, `lab07`, `lab08`) in this repository. Every company, open system, and patent publication number listed below is verified. This document contains zero invented revenue figures, valuations, customer logos, or unverified patent grants.
> - **Legal Disclaimer:** Patent publication numbers in this survey are technical prior-art starting points only. They are NOT legal freedom-to-operate advice, infringement analysis, or patentability counsel. Qualified patent counsel must inspect full claims and legal status before any filing or product launch.

---

## Five Engineering Planes Govern Every Modern AI Product From Silicon to Audit Custody

Modern AI products run across five distinct engineering layers, called **planes**. Each plane solves one physical or control bottleneck. A fast chip cannot fix a broken multi-step software loop. A smart software loop still fails if chip memory runs dry.

Here is what each plane does in plain words:

1. **Plane 1 — Chips and Math Translators:** Hardware chips store learned model numbers, called **weights**, and multiply them. Software translators, called **compilers**, turn math steps into chip instructions.
2. **Plane 2 — Model Layout and Saved Chat Notes:** Large models store billions of learned weights. They also keep saved reading notes (**KV cache**) for every word piece in a chat.
3. **Plane 3 — Practice Training with Checkers:** Models learn hard reasoning by trying many answers and checking each answer with automated pass/fail tests.
4. **Plane 4 — Split-Phase Serving:** Serving clusters read user prompts and write reply words. Splitting those two jobs across separate chip pools stops long prompts from stalling live replies.
5. **Plane 5 — Agent Runners, Tracking, and Safety Guards:** Multi-step software loops, called **harnesses**, let models run code and tools. Tracking tools log every step, and safety guards block hidden attacks.

Every concept below starts in everyday words. Short technical names appear in parentheses only after the plain meaning is clear.

### Plain-English Glossary Anchors Every Technical Term to Its Physical Role

| Everyday Description | Short Technical Name | Plane |
| :--- | :--- | :--- |
| Learned numbers stored inside a trained AI model | **Weights** | Plane 1, 2 |
| High-capacity main memory chips sitting next to math circuits | **HBM** (High Bandwidth Memory) | Plane 1 |
| Small, ultra-fast memory built directly onto the math chip | **SRAM** (Static Random-Access Memory) | Plane 1 |
| Custom chip wired for one fixed math pattern | **ASIC** (Application-Specific Integrated Circuit) | Plane 1 |
| Short word chunks that AI models read and write | **Tokens** (word pieces) | Plane 1–5 |
| Saved reading notes from earlier words in a conversation | **KV cache** (Key-Value cache) | Plane 2, 4 |
| Sparse model that activates only a small subset of sub-networks per word | **MoE** (Mixture-of-Experts) | Plane 2 |
| Reading a full user prompt before writing the first reply word | **Prefill** | Plane 4 |
| Writing reply words one by one after reading the prompt | **Decode** | Plane 4 |
| Updating model weights by comparing a group of checked practice answers | **GRPO** (Group Relative Policy Optimization) | Plane 3 |
| Hidden commands planted inside untrusted text to hijack a model | **Prompt injection** | Plane 5 |
| Unique 64-character digital fingerprint computed from a file's exact bytes | **SHA-256** | Plane 5 |
| Write-once storage locked against edits, paired with customer-owned signing keys | **WORM / KMS** | Plane 5 |

---

## Existing Startups and Open Systems Solve Isolated Single-Plane Bottlenecks

### Custom Silicon and Portable Compilers Attack the Memory Wall but Miss Agent Waste

**Plane 1 — The Physical Problem:**
Standard graphics chips multiply numbers far faster than main memory (`HBM`) can feed them. When serving one user at a time, math circuits wait idle for weights to arrive. In `lab01`, single-user word generation uses only **0.3%** of chip math capacity.

**Verified Startups & SOTA Systems:**
- **Cerebras Systems:** Builds giant single-wafer chips with massive on-chip scratch memory (`SRAM`) so weights stay right beside math circuits.
- **Groq:** Uses custom chips with large on-chip scratch memory and fixed schedules to deliver predictable word-by-word speed.
- **SambaNova Systems:** Combines custom dataflow chips with tiered memory pools to serve large multi-model workloads.
- **Etched:** Designs fixed-function transformer chips (`ASICs`) wired strictly for transformer math instead of general graphics workloads.
- **d-Matrix:** Places math circuits directly inside memory blocks to cut the distance weight bytes must travel.
- **Modular (`MAX` / `Mojo`):** Builds a portable compiler and runtime so one codebase runs across different chip vendors.

**Unique Value Proposition:**
Plane 1 builders attack the memory wall from two angles. Chip startups keep weights on fast on-chip scratch memory or hardwire transformer math into fixed-function chips. Compiler teams strip away vendor lock-in by generating fast low-level math routines across diverse hardware.

**Structural Gap & White Space:**
Custom silicon introduces strong hardware lock-in and fragmented compiler toolchains. Worse, Plane 1 chips and compilers have zero visibility into upper-layer agent behavior. A chip can generate words at record speed while burning budget on failed multi-step agent retries.

---

### Managed Serving Hosts and Open Engines Cut Tail Latency Yet Still Bill Per Raw Word Piece

**Plane 2 & Plane 4 — The Physical Problem:**
Two bottlenecks collide when serving long chats to many users at once. First, saved conversation notes (`KV cache`) grow rapidly with chat length. In `lab02`, uncompressed notes reach **240.0 GiB** for a single 128,000-word-piece conversation. Second, reading long prompts requires heavy math, while writing reply words waits on memory. Mixing both jobs on one chip freezes live typing. In `lab06`, mixed serving drives slowest 1% word waits to **338 ms**.

**Verified Startups & Managed Inference Platforms:**
- **Fireworks AI:** Operates managed inference endpoints optimized for fast serving, quantization, and custom model deployments.
- **Together AI:** Runs managed open-model inference and training clusters with optimized serving routines.
- **Baseten:** Provides managed model serving infrastructure focused on production deployment and autoscaling.
- **Modal:** Offers serverless container execution for fast-starting chip inference and batch workloads.
- **fal:** Specializes in low-latency managed inference for media and real-time generative workloads.
- **DeepInfra:** Delivers managed pay-per-word-piece service endpoints across open-weight models.
- **OpenRouter:** Operates a unified multi-provider router that sends requests across many model hosts.

**Verified Open-Source & Lab Serving Systems:**
- **vLLM:** Manages saved chat notes in small fixed blocks to reduce wasted memory fragmentation.
- **SGLang:** Reuses shared prompt prefixes across requests and structures fast constrained generation.
- **NVIDIA Dynamo / NIXL:** Coordinates distributed serving clusters and fast direct memory transfers between serving nodes.
- **Moonshot Mooncake:** Separates prompt-reading pools from word-writing pools around a shared distributed saved-notes store.
- **Microsoft Splitwise:** Assigns prompt reading (`prefill`) and word writing (`decode`) to separate machines matched to each phase.
- **llm-d:** Provides Kubernetes-native distributed serving orchestration with cache-aware routing and phase splitting.

**Unique Value Proposition:**
These platforms and engines solve memory bloat and tail latency. They provide fast managed endpoints, compressed or paged saved chat notes, split read/write chip pools, and multi-provider routing.

**Structural Gap & White Space:**
Almost every managed host still bills per raw input and output word piece. That pricing structure rewards verbose retry loops instead of verified outcomes. Multi-provider routers pick hosts by raw price or latency, not by verified task completion. Almost none enforce customer-owned external audit custody over served outputs.

---

### Reasoning Labs Replace Human Grading With Pass/Fail Checkers Only in Code and Math

**Plane 3 — The Physical Problem:**
Early post-training relied on humans ranking model replies. Human grading is slow, costly, and inconsistent on complex technical work. Automated pass/fail checkers fix grading noise, yet introduce a severe hardware stall. In lockstep training, all chips wait for the single longest reasoning answer to finish. In `lab05`, one heavy-tail reasoning trace freezes finished workers across the whole batch until the straggler ends.

**Verified Labs & Startups:**
- **OpenAI:** Trains reasoning models with automated verifiable tasks across math, software, and structured benchmarks.
- **Anthropic:** Combines automated checks with constitutional and preference feedback for coding and reasoning models.
- **DeepSeek:** Popularized group-relative policy updates (`GRPO`) using automated math and code checkers without a separate critic model.
- **Scale AI:** Supplies domain evaluation suites, human-in-the-loop grading pipelines, and structured verifier datasets.
- **Prime Intellect:** Builds distributed training infrastructure and open environments for decentralized reinforcement learning with verifiers.

**Unique Value Proposition:**
Plane 3 leaders replace noisy human taste with objective pass/fail checkers in math and code. They use group-relative updates (`GRPO`) and asynchronous practice pools so fast answers update weights without waiting on slow stragglers.

**Structural Gap & White Space:**
Reliable, low-noise automated checkers remain scarce outside software unit tests and math proofs. Real enterprise work involves spreadsheets, database queries, hardware layouts, and compliance rules. In addition, asynchronous training still struggles with **bounded staleness**, where old practice answers drift too far from updated model weights.

---

### Coding Harnesses, Trace Logs, and Safety Guards Operate in Separate Silos Without External Custody

**Plane 5 — The Physical Problem:**
Multi-step AI agents compound small errors rapidly. If each step succeeds 90% of the time, an unchecked 20-step loop fails almost every run. In `lab07`, unchecked 20-step coding loops succeed only **12.2%** of the time. At the same time, built-in model refusal cannot reliably stop crafted attacks. In `lab08`, base model refusal fails **37.5%** of synthetic attack probes.

**Verified Coding Agent Harnesses:**
- **Cursor:** Integrates multi-file code editing, repository indexing, and tool execution inside a developer editor.
- **Cognition (Devin):** Runs an autonomous software engineering loop with its own shell, editor, and browser environment.
- **Claude Code:** Provides a terminal-native coding harness that edits files, runs tests, and inspects command output.
- **Codex:** Executes sandboxed software engineering tasks in isolated cloud and local coding environments.

**Verified Eval Observability & Gateway Platforms:**
- **Braintrust:** Connects production agent traces directly to scored evaluation datasets and regression checks.
- **Portkey:** Operates an AI gateway adding routing, fallback rules, caching, and runtime guardrail hooks.
- **Langfuse:** Captures open-source trace logs, prompt versions, and step-level cost metrics for agent workflows.

**Verified Runtime Guardrails & Attack Defenses:**
- **Lakera:** Screens prompts and external text in real time with dedicated prompt-injection classifiers.
- **Guardrails AI:** Validates structured model inputs and outputs against composable runtime policy checks.
- **Patronus AI:** Evaluates model outputs for hallucinations, policy violations, and adversarial failures.

**Unique Value Proposition:**
Plane 5 tools turn raw text predictors into inspectable software workers. Harnesses run real tests, observability tools record multi-step traces, and guardrails screen untrusted inputs before tool execution.

**Structural Gap & White Space:**
Plane 5 tooling is deeply fragmented. Coding harnesses, observability logs, and security filters sit in separate silos. They rarely connect lower-plane chip or serving cost levers to step-verified solve rates. Almost none pin policy decisions with exact file fingerprints (`SHA-256`) or write tamper-evident records to customer-owned append-only storage signed by customer keys (`WORM`/`KMS`).

---

### Cross-Plane Landscape Summary Maps Verified Players Against Structural White Space

| Plane | Verified Startups & SOTA Systems | Core Bottleneck (Pinned Labs) | Unique Value Proposition | Structural White Space |
| :--- | :--- | :--- | :--- | :--- |
| **Plane 1: Silicon & Compilers** | Cerebras Systems, Groq, SambaNova Systems, Etched, d-Matrix, Modular (`MAX`/`Mojo`) | Main memory (`HBM`) starves math cores (`0.3%` active use at batch 1, `lab01`) | Large on-chip `SRAM`, wafer-scale chips, fixed transformer `ASICs`, portable compilers | Hardware lock-in, compiler fragmentation, zero visibility into agent retry waste |
| **Plane 2 & 4: Serving & Routing** | Fireworks AI, Together AI, Baseten, Modal, fal, DeepInfra, OpenRouter; vLLM, SGLang, NVIDIA Dynamo/NIXL, Mooncake, Splitwise, llm-d | `KV cache` hits `240.0 GiB` at 128K context (`lab02`); mixed serving hits `338 ms` tail waits (`lab06`) | Fast managed endpoints, compressed `KV caches`, split read/write GPU pools, multi-host routing | Per-token billing rewards retries; routing ignores verified completion and external audit custody |
| **Plane 3: Post-Training & Verifiers** | OpenAI, Anthropic, DeepSeek, Scale AI, Prime Intellect | Human grading is slow and noisy; heavy-tail stragglers stall lockstep rollouts (`lab05`) | Automated math/code verifiers, `GRPO` updates, asynchronous rollout pools | Low-noise verifiers outside code/math; bounded staleness in async training |
| **Plane 5: Harnesses, Evals & Safety** | Cursor, Cognition (Devin), Claude Code, Codex; Braintrust, Portkey, Langfuse; Lakera, Guardrails AI, Patronus AI | Unchecked 20-step loops succeed only `12.2%` (`lab07`); base refusal fails `37.5%` of probes (`lab08`) | Programmable harnesses, trace-to-eval logs, gateway rules, injection classifiers | Siloed tools miss cost-per-verified-task control, `SHA-256` pinning, and external `WORM`/`KMS` custody |

---

## Verified Patent Filings Concentrate in Sparse Routing and Prompt Screening, Not Cross-Plane Control

> **Strict Status Separation & Legal Notice:**
> Granted US patents (`B1`, `B2`) carry enforceable rights subject to claim scope and validity. Published applications (`A1`, `A2`, `A`) are pending disclosures only; no patent grant is asserted or implied. Every publication below is a technical prior-art starting point and NOT legal freedom-to-operate advice.

### Four Granted US Patents Cluster Around Sparse Expert Routing and Prompt-Boundary Defense

| Publication Number | Legal Status | Plane | Plain-English Technical Scope |
| :--- | :--- | :--- | :--- |
| `US12242948B2` | **Granted US Patent** | Plane 2 | Learned routing gates that steer word pieces to selected sub-networks across multiple tasks (**Mixture-of-Experts**). |
| `US12130917B1` | **Granted US Patent** | Plane 5 | Training a prompt-injection detector by routing AI traffic through a network proxy to gather attack examples. |
| `US12137118B1` | **Granted US Patent** | Plane 5 | Detecting hidden prompt attacks by inspecting internal intermediate values computed inside a model. |
| `US12118471B2` | **Granted US Patent** | Plane 5 | Marking trusted instructions and untrusted user text with separate, incompatible word-piece sets to block hijacking. |

**What Granted Claims Cluster Around:**
Verified granted patents in this set focus heavily on two narrow zones. The first zone is learned specialist routing inside sparse models (`US12242948B2`). The second zone is prompt-injection detection and word-piece separation at the model boundary (`US12130917B1`, `US12137118B1`, `US12118471B2`).

---

### Ten Published Pending Applications Target Single-Plane Caching, Split Handoffs, and Safety Filters

| Publication Number | Legal Status | Plane | Plain-English Technical Scope |
| :--- | :--- | :--- | :--- |
| `US20240370699A1` | **Published Pending Application** | Plane 1 | Loading model weights and saved `KV cache` notes into layer memory buffers before word generation needs them. |
| `US20230419079A1` | **Published Pending Application** | Plane 2 | Routing inputs through sparse sub-networks and blending outputs using learned expert weights (**MoE**). |
| `US20260094232A1` | **Published Pending Application** | Plane 2 | Trimming less-used memory channels from older saved `KV cache` notes while keeping recent keys intact. |
| `CN121455846A` | **Published Pending Application** | Plane 4 | Reserving look-ahead `KV cache` slots ahead of time for draft-and-verify word guessing (**speculative decoding**). |
| `WO2026150382A2` (`PCT/IB2026/055615`, disclosed July 2026) | **Published Pending Application** | Plane 4 | Assigning separate prompt-reading and word-writing workers with protected, destination-bound context handoff. |
| `WO2025193306A1` | **Published Pending Application** | Plane 5 | Placing a separate prompt-injection classifier in front of task-automation language models to block hijacks early. |
| `US20250175497A1` | **Published Pending Application** | Plane 5 | Generating attack variants in two stages to stress-test prompt-injection defenses automatically. |
| `US20260003958A1` | **Published Pending Application** | Plane 5 | Scoring input words by influence to tell trusted instructions apart from untrusted external data. |
| `CN123198787A` | **Published Pending Application** | Plane 5 | Auditing planned agent actions for indirect prompt attacks right before external tool calls execute. |
| `US20250259042A1` | **Published Pending Application** | Plane 5 | Coordinating multiple AI agents under shared policy, privacy, and memory-access rules. |

**Where Filings Concentrate vs. Where Filings Are Thin:**
Published pending filings cluster inside single planes. Plane 5 shows dense filing activity around prompt-injection screening, red-team attack generation, and pre-tool auditing. Plane 2 and Plane 4 show growing filings around saved chat-note trimming, speculative slots, and split-phase handoffs. By contrast, cross-plane control loops, cryptographic evidence pinning, and non-code verifier factories remain lightly filed.

---

## 5-Whys Chain: Why Startups and Patents Cluster in Single Planes and Leave Cross-Plane White Space Open

1. **Why 1:** Why do most AI startups and patents cluster inside one engineering plane?
   *Because engineering teams organize around single hardware or software silos—chips, serving engines, or safety filters—each with its own local benchmark.*
2. **Why 2:** Why do single-plane benchmarks miss the biggest enterprise budget leaks?
   *Raw word-per-second scores ignore multi-step agent retry waste (`12.2%` solve rate in `lab07`) and unverified security gaps (`37.5%` bypass in `lab08`).*
3. **Why 3:** Why do serving hosts rarely connect chip pressure to step-verified task completion?
   *Managed hosts bill per raw word piece, so verbose retries increase their revenue instead of forcing cross-plane budget control.*
4. **Why 4:** Why do regulated buyers still distrust provider-run logs and hosted safety promises?
   *A provider with server admin access can alter local logs, and single-layer runtime filters cannot protect downloadable open weights after release.*
5. **Why 5 (Fundamental Limits):** **`incentive_or_proxy_gap`** (local metrics diverge from verified outcomes) and **`feedback_or_delay`** (missing cross-plane checks multiply cost).

---

## Five Open Patent White-Space and Commercial Gaps Sit Between Siloed Planes

The five patent white-space gaps below sit where existing startups are fragmented, patent filings are sparse, and physical cost savings are large.

### Cross-Plane Cost-Per-Verified-Task Control Planes Link Live Chip Telemetry to Agent Budgets

- **The Problem:** Plane 1 chips and Plane 4 servers optimize raw words per second. Plane 5 harnesses burn those words on unchecked retry loops (`12.2%` solve rate in `lab07`). No unified control plane links live hardware telemetry to step-verified task completion.
- **Why Filings Leave It Open:** Existing filings target either single-layer serving scheduling (`WO2026150382A2`, `CN121455846A`) or single-layer agent policy (`US20250259042A1`). Almost none couple chip utilization, saved chat-note pressure, and step-verifier pass rates into one closed budget controller.
- **Mechanism to Build:** Route each agent step dynamically across chip pools and model sizes using live step-pass probabilities and memory-pressure telemetry. Terminate or escalate loops automatically when predicted cost per verified pass crosses a hard budget cap.
- **Disproof Test:** Compare total chip dollars per verified solved task against static fastest-model routing across 500 multi-step tasks. The design fails if dynamic routing does not cut verified-task cost without lowering pass rate.

### Cryptographic Fingerprint Policy Checks Block Stale Tool Execution Under Concurrent Edits

- **The Problem:** Enterprise AI policies change while agents are mid-run. An agent can read an old policy file, keep acting, and commit an outdated decision. Standard observability logs record what happened after the fact without blocking stale execution.
- **Why Filings Leave It Open:** Current Plane 5 patents focus on prompt-injection classification (`US12130917B1`, `US12137118B1`, `WO2025193306A1`) rather than cryptographic basis integrity across concurrent policy updates.
- **Mechanism to Build:** Compute a 64-character file fingerprint (`SHA-256`) of every governing policy document, tool schema, and evidence span at decision start. Re-check those fingerprints right before tool execution and return a hard conflict rejection (`HTTP 409`) whenever concurrent drift occurs.
- **Disproof Test:** Inject a concurrent policy edit mid-execution across 100 simulated tool calls. The design fails if any stale action executes instead of returning `409` with a logged fingerprint mismatch.

### Separated Reading and Reply Pools Bind Encrypted Chat Notes to Customer-Owned Append-Only Logs

- **The Problem:** Split-phase serving (separate prompt-reading and reply-writing pools) moves live saved chat notes across cluster networks. Regulated buyers worry about cross-customer data leakage during handoffs and distrust provider-controlled audit logs.
- **Why Filings Leave It Open:** Pending application `WO2026150382A2` covers destination-bound worker handoffs, yet does not bind customer-isolated serving handoffs to independent, customer-owned external audit custody.
- **Mechanism to Build:** Pair per-customer encrypted chat-note handoffs with an out-of-band audit writer. Write cryptographic fingerprints of prompts, worker assignments, and verified outputs directly to customer-owned append-only storage (`WORM`) signed by customer-held keys (`KMS`).
- **Disproof Test:** Attempt to alter or delete a historical serving record using full serving-provider admin credentials. The design fails if the provider can modify any past record without breaking the customer's external key verification chain.

### Low-Noise Automated Verifier Factories Extend Checkable Training Beyond Code and Math

- **The Problem:** Plane 3 checkable training (`RLVR` and `GRPO`) works well on unit-tested code and formal math. Outside those two fields, teams fall back on noisy human grading or unreliable AI-model judges.
- **Why Filings Leave It Open:** Patent activity in Planes 1–5 concentrates on inference hardware, routing, and safety filters. Deterministic domain-verifier generation for enterprise workflows remains wide open.
- **Mechanism to Build:** Build deterministic execution sandboxes that grade outputs by invariant checks rather than text similarity. Target formula-checked spreadsheets, query-result database equivalence, hardware simulation checks, and rule-engine compliance checks.
- **Disproof Test:** Run 1,000 candidate outputs through the automated verifier and compare against expert human audits. The design fails if false-pass rate exceeds 2% or if verifier latency stalls training pools.

### Targeted Safety-Layer Hardening Protects Open Weights Without Heavy Capability Loss

- **The Problem:** Open-weight models lose built-in safety refusal quickly when fine-tuned by an attacker. In `lab08`, standard refusal drops to **3.6%** survival after 50 fine-tuning steps. Current tamper-resistant training (`TAR`) keeps **64.1%** survival at 200 steps, yet imposes a steep **10.6%** normal-task accuracy cost (`lab08`).
- **Why Filings Leave It Open:** Granted and pending Plane 5 filings (`US12118471B2`, `US20260003958A1`, `CN123198787A`) protect hosted runtime services. They do not protect downloadable open weights against adversarial fine-tuning after release.
- **Mechanism to Build:** Confine tamper-resistant update barriers to targeted safety-critical weight layers or sparse routing gates instead of perturbing all model weights globally. Measure both adversarial fine-tuning survival and normal-task capability together during training.
- **Disproof Test:** Fine-tune the protected open model for 200 adversarial steps on harmful pairs. The design fails if survival falls below `64.1%` or if normal-task accuracy loss stays near `10.6%`.

---

## Four Verification and Legal Checks Gate Every White-Space Thesis Before Building

Before turning any white-space gap above into a product or patent filing, complete these four checks:

1. **Pin Real Measurements:** Measure live memory stall, tail pause, and verified-task cost on your exact target workload.
2. **Commission Legal Review:** Have registered patent counsel run a formal freedom-to-operate search on all active claims in your target plane.
3. **Keep Governance Gates Active:** Treat every claim in this draft as unapproved until human Meaning Review completes.
4. **Verify Disproof Tests Early:** Run the disproof test for your chosen white-space gap before building surrounding product features.

- `review_status: draft_awaiting_meaning_review`
- `claims_allowed: false`
- `production_authorized: false`
