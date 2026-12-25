# Building Modular AI Systems That Deliver Accepted Work on Time

**Document Status:** Pre-release architectural whitepaper and five-year field outlook.
**Governance Flags:** `claims_allowed: false` | `production_authorized: false`
**Repository Scope:** Grounded strictly in the inspected code and protocols of `berkeley-ee290-scalable-ai-concepts-research`.

---

## 1. Executive Summary

Teams running multi-step coding agents often speed up one software layer and see total delivery cost rise. Faster single replies do not guarantee that a finished code patch passes checks before the user deadline. A local change in memory retention, chat trimming, or retry rules shifts pressure into another layer.

This whitepaper explains that cross-layer coupling from first principles. It defines one honest business and engineering metric: total spend divided by distinct tasks that pass acceptance checks on time. It then documents six reusable modular building blocks already implemented across `app/backend`, `services/`, and `deploy/`.

Each building block isolates one concern behind a strict boundary so a team can replace it independently. Finally, the paper maps five major field trends and fifteen subtrends from 2026 to 2031. It separates capabilities that are commodity today from practices shifting right now and hard problems that remain open.

---

## 2. Why Speeding Up One AI Layer Breaks Another

Single-turn chat systems hide how software layers fight over the same hardware. Multi-step coding agents expose every collision because one user task triggers many model calls, tool runs, and retries. A five-level causal chain shows why isolated tuning backfires.

### Why 1: Why Do Faster Single Replies Still Produce Late or Rejected Patches?

A coding task finishes only when the final patch passes acceptance checks before the promised deadline. Speeding up individual model replies does not reduce the number of turns needed to fix a bug. If a faster setting drops key file details, the agent makes more mistakes and triggers extra retries. Those extra turns burn more time and budget than the faster reply saved.

### Why 2: Why Do Multi-Step Tasks Stall Even When Model Workers Look Busy?

Every coding turn has two distinct phases: reading the long input history and writing the short next action. Reading the full prompt demands heavy parallel math across the whole chip. Writing the next reply reads saved chat memory over and over, waiting on memory bandwidth. When both phases share the same worker pool, one long reading pass stalls every active reply stream.

### Why 3: Why Does Holding Saved Chat Memory During Tool Waits Hurt Other Users?

Between model turns, a coding agent runs compilers, test suites, or search commands. Those external tool runs pause the conversation for seconds or minutes. Keeping saved chat memory pinned on the chip during that wait avoids re-reading the prompt on the next turn. However, pinned idle memory fills finite chip capacity and forces arriving tasks into a waiting queue.

### Why 4: Why Does Trimming Chat History to Save Memory Often Increase Total Work?

Teams often summarize or drop older turns before calling a tool to free chip memory. Aggressive trimming shrinks the next prompt and lowers short-term memory pressure. Yet if the summary drops a repository rule or an earlier test failure, the agent repeats a broken edit. Recovering from one lost constraint takes several extra turns and wipes out the memory savings.

### Why 5: Why Do Independent Team Rules Collide Across Layers?

Every layer faces hard physical limits: finite chip memory, bounded data-transfer bandwidth, unavoidable external tool waits, and delayed error signals. Platform teams usually chase high worker utilization or short single-request waits. Agent teams usually chase high task completion rates through longer histories and extra retries. Because both groups share one budget and one deadline, maximizing one local proxy pushes another layer past its physical limit.

### Cross-Layer Collision Summary

| Local Change | Immediate Local Effect | Hidden Cross-Layer Breakage | Fundamental Limit Hit |
| --- | --- | --- | --- |
| Keep idle saved chat memory during long tool waits | Avoids re-reading the prompt on the next turn | Crowds out new sessions and lengthens queue waits | Memory capacity and waiting |
| Evict saved chat memory immediately after each turn | Frees chip memory for newly arriving sessions | Forces repeated full prompt reading on every turn | Data movement and compute wait |
| Summarize chat history aggressively before tool calls | Shrinks prompt size for the next model call | Drops repository constraints and triggers repeated broken edits | Information loss |
| Add automatic retries after failed test checks | Recovers some patches on a second attempt | Repeats correlated mistakes and blows past user deadlines | Feedback delay and budget |
| Pack reading and reply turns onto one worker pool | Raises average chip utilization on paper | Long prompt reads freeze active reply streams | Waiting and resource contention |

---

## 3. The Real Success Metric

A platform serving multi-step agents must measure finished, accepted user work rather than raw reply speed. The single governing ratio is:

> **Total Attributable Spend Across the Cohort / Distinct Tasks Passing Acceptance Checks by the Deadline**

Every submitted task counts once in the denominator, and only if it passes both quality and time gates. A fast patch that fails acceptance checks does not count. A correct patch that arrives after the user deadline does not count. If zero tasks clear both gates, the ratio is undefined.

### Accounting Rules That Prevent Gaming

- **Numerator completeness:** Charge every attempt, failed retry, paid model call, external tool run, and allocated idle capacity.
- **Consistent time window:** Attribute all spend within one fixed window and never double-count hosted fees alongside underlying hardware expense.
- **Fixed task eligibility:** Keep the exact same task population across candidate policies so dropping hard tickets cannot manufacture a fake win.
- **Mandatory companion numbers:** Always report numerator, denominator, total submitted tasks, acceptance share, deadline share, and human interventions together.
- **Regime breakdowns:** Split outcomes by task family, tool-wait duration, and traffic load to expose where a policy reverses.

### What the Public Contended-Repair Trial Showed

The repository already tested this exact scoring rule on a public coding-repair workload documented in `vision/NORTH-STAR-VISION.md`. That trial ran 48 fresh tasks in 12 matched four-task batches under a 180-second deadline with one retry allowed. All four memory-retention policies shared a two-slot worker allocator while real test runs created inter-turn waits.

Shared least-recently-used retention delivered 36 accepted on-time patches out of 48 submitted tasks. Immediate eviction and 30-second retention protection also delivered 36 accepted on-time patches. Neither fixed alternative cleared the pre-registered adoption gate against the shared baseline. That result proves why real matched measurements beat intuition when comparing serving policies.

---

## 4. System Architecture and Six Reusable Modular Building Blocks

The platform separates governance, traffic routing, step-checked task orchestration, runtime safety, isolated custody, and held-out experimentation into distinct services. Shared helpers in `services/common` enforce strict message parsing, request body size caps, service-credential checks, and signed tenant assertions. Hardened deployment templates in `deploy/k8s` add default-deny network isolation and air-gapped test runners.

```mermaid
flowchart LR
    U[User or Team Client] --> B["1. Control Plane (app/backend)"]
    B --> R["2. Split-Pool Router (services/router-go)"]
    R --> G["4. Runtime Safety Check (services/guardrails)"]
    R --> W[Tenant Model Workers]
    O["3. Task Runner (services/orchestrator)"] --> R
    O --> G
    O --> B
    B --> D["5. Row Locks and Custody (deploy/db + services/audit_retention)"]
    B --> E["6. Matched Replay Engine (app/backend + vision)"]
```

### 4.1 Policy, Evidence, and Approval Control Plane (`app/backend`)

#### Problem Solved
Teams need one authoritative place to register trials, verify source fingerprints, record human approvals, and enforce production gates. Without a dedicated control plane, draft experiments quietly slip into live traffic without sign-off.

#### Clean Interface Boundary
`app/backend` exposes structured web routes for trial registration, decision records, evidence storage, side-by-side mirror summaries, and operator readiness checks. It validates user identity credentials, mints short-lived signed tenant assertions for downstream services, and enforces explicit role checks per gate. It never runs model weights or executes untrusted code directly.

#### What Breaks If Merged Into Another Layer
Merging policy approvals into the traffic router slows down every live request and mixes human review state with hot-path forwarding. Merging it into the task runner lets automated retry loops self-approve their own changes.

#### How a Team Swaps It Independently
Because downstream services accept only verified service credentials and signed tenant assertions, any team can replace `app/backend` with an internal governance service. The replacement only needs to honor the same assertion format, role claims, and decision-record schema.

### 4.2 Multi-Core Split-Pool Serving Router (`services/router-go`)

#### Problem Solved
Single-threaded request routers choke under concurrent streaming traffic and starve idle capacity management. Meanwhile, mixing long prompt reads with active replies stalls user streams, and shared pools risk cross-tenant leakage.

#### Clean Interface Boundary
`services/router-go` is a zero-dependency multi-core routing service handling chat completions, health probes, trace headers, and background capacity leases. It separates long prompt reading from reply pools when fast network links exist, and collapses them on slow links. It tracks saved prompt prefixes per worker, strips inbound secrets, and routes each verified tenant strictly to its own worker pool. Whenever interactive traffic arrives, it immediately clears background practice leases so live users never wait behind training work.

#### What Breaks If Merged Into Another Layer
Merging routing into the interpreted control plane reintroduces single-core bottlenecks under heavy streaming concurrency. Merging it into individual model workers removes cluster-wide prefix affinity, cross-pool load balancing, and instant background preemption.

#### How a Team Swaps It Independently
The router speaks standard chat-completion routes, health checks, and metrics scraping endpoints. A team can swap `services/router-go` for another proxy without changing `app/backend`, `services/guardrails`, or model workers.

### 4.3 Step-Checked Task Runner and Log Trimmer (`services/orchestrator`)

#### Problem Solved
Background improvement loops fail when unverified errors pollute training queues or unbounded log files exhaust disk space. Unchecked polling loops also crash entire services when one upstream worker briefly drops out.

#### Clean Interface Boundary
`services/orchestrator` runs a persistent polling service that reads router and safety metrics, reports status to the control plane, and requests idle practice leases. Its failure intake route enforces strict byte limits, removes duplicate reports using content fingerprints, and bounds stored trace files. Blocked safety traces without repeatable pass-or-fail checks stay in a review log and never enter the practice queue. Only reports carrying both a concrete check and a measured pass rate can enter the curriculum queue. In team mode, raw prompt text is stripped before writing to disk.

#### What Breaks If Merged Into Another Layer
Merging task orchestration into the serving router puts disk writes and slow polling loops onto the live user path. Merging it into the safety check lets unreviewed security blocks auto-enter training datasets.

#### How a Team Swaps It Independently
Any workflow scheduler can replace `services/orchestrator` as long as it calls the same status, lease, and failure-intake routes. Its file-backed queues remain strictly separate from router memory and database tables.

### 4.4 Four-Stage Runtime Safety Check (`services/guardrails`)

#### Problem Solved
Coding agents read untrusted repositories, web pages, and tool outputs that can hide hostile commands. A single keyword filter misses disguised encodings, hidden characters, and unsafe tool arguments.

#### Clean Interface Boundary
`services/guardrails` runs as an isolated companion service exposing a single check route plus health and metrics endpoints. Every request passes four independent stages:
1. **Input override check:** Strips hidden characters, normalizes lookalike scripts, and blocks instruction hijacks.
2. **Encoding check:** Decodes hidden character schemes before applying policy rules.
3. **Retrieved text isolation:** Strips embedded control markers from external text and wraps clean content in untrusted data boundaries.
4. **Tool argument fence:** Allows only approved read-only tools and blocks path traversal, shell injection, and external data leaks.

An automated probe suite tests 24 attack patterns and 6 safe controls so every change verifies zero critical bypasses and zero false blocks.

#### What Breaks If Merged Into Another Layer
Merging safety rules into prompt templates lets hostile retrieved text override those very rules inside the model context. Merging them into the router binary couples fast network forwarding to rapidly changing security signatures.

#### How a Team Swaps It Independently
The router calls the safety check over a clean request-and-decision boundary before forwarding traffic. A team can swap in a custom policy engine or commercial safety service by matching the check payload and allow-or-block response.

### 4.5 Tenant Row Locks and Append-Only Audit Custody (`deploy/db` and `services/audit_retention`)

#### Problem Solved
Shared databases risk accidental cross-tenant reads when application code misses one filter. Local log files also fail audit standards because an administrator or compromised host can quietly edit or delete past records.

#### Clean Interface Boundary
`deploy/db/001_aetherstack_rls_schema.sql` enforces database-level row locks per tenant on decision records, audit events, and private evidence metadata. Every audit chain links each event to the previous event fingerprint and enforces strict sequential numbering. `services/audit_retention` defines pluggable custody adapters for create-only storage and external signing keys. Its storage contract rejects sequence rollbacks, skipped numbers, and silent overwrites while permitting exact duplicate replays. Its signing contract verifies remote public keys and round-trips every signature.

#### What Breaks If Merged Into Another Layer
Enforcing tenant filters only in `app/backend` leaves one missed query able to expose another team's records. Storing signing keys and audit logs on the same compute node lets a single host compromise erase its own tracks.

#### How a Team Swaps It Independently
Both the checkpoint publisher and the envelope signer sit behind clean adapter interfaces. A team can move from local testing to cloud locked storage and managed external signing keys without rewriting control-plane logic.

### 4.6 Matched Held-Out Replay and Experiment Engine (`app/backend` and `vision/`)

#### Problem Solved
Offline estimates and synthetic benchmarks rarely predict how a policy behaves under real queues, tool waits, and acceptance checks. Rolling out uncalibrated policies risks spending more money for fewer accepted patches.

#### Clean Interface Boundary
The experiment engine connects `app/backend/trial_registration.py`, `app/backend/shadow_evaluator.py`, and the router's non-blocking mirror runner to the matched trial protocol in `vision/NORTH-STAR-VISION.md`. Operators first freeze task populations, acceptance rules, deadlines, cost rules, and reversal conditions before viewing held-out results. Capacity and memory-retention changes replay recorded arrivals and tool waits; prompt or retry changes rerun matched tasks from identical repository snapshots.

#### Explicit Kill Criteria
Every policy trial carries pre-registered stop rules:
- Stop rollout if the candidate fails the pre-declared acceptance floor or deadline floor.
- Stop rollout if excess spend per qualifying task does not clear the minimum worthwhile gain threshold.
- Stop platform expansion if simpler baseline rules match the candidate within measured uncertainty.
- Stop if human review erases the measured gain or evidence collection costs more than the decision is worth.

#### What Breaks If Merged Into Another Layer
Merging experimentation directly into live production serving turns paying users into unconsented test subjects. Allowing the router to auto-promote a mirror winner removes human review and violates pre-registered kill criteria.

#### How a Team Swaps It Independently
Because replay reads recorded event ledgers and mirror summaries over read-only interfaces, teams can plug in their own statistical scorers or replay harnesses. The control plane records the verdict without granting automatic deployment authority.

---

## 5. Broad State of the Field: Five Major Trends and Fifteen Subtrends (2026 to 2031)

Hardware, model design, reasoning practice, serving fabrics, and agent harnesses are co-evolving rapidly. The table below summarizes what engineering teams can treat as commodity today, what is actively shifting, and what remains unresolved.

| Field Trend | Already Commodity (2026) | Shifting Right Now (2026–2028) | Still Open (2028–2031) |
| --- | --- | --- | --- |
| 1. Hardware and Memory Physics | Dense matrix math on compute chips; standard half-precision training | On-chip workblock scheduling; low-precision math formats; memory-first chip packaging | Closing the gap between raw compute speed and memory energy per byte |
| 2. Model Architecture | Shared grouped memory heads; basic sparse routing in large models | Compressed chat notes; fine-grained sparse specialists; hybrid short-plus-long memory layers | Preserving exact needle recall under heavy compression over huge histories |
| 3. Reasoning and Verification | Static supervised tuning; manual offline test runs | Asynchronous practice workers; automated test checkers; difficulty-filtered training | Checking open-ended engineering tasks that lack fast automated tests |
| 4. Serving and Fast Fabrics | Continuous request batching; basic prefix caching on one node | Separated reading and reply pools; fast direct memory transfers; multi-core stateless routing | Joint scheduling across tool waits, memory residency, and strict user deadlines |
| 5. Agent Harnesses and Governance | Simple tool-calling loops; basic keyword input filters | Fixed-size log compaction; layered runtime safety; tenant-isolated audit custody | Provable full-lifecycle cost control and cross-organization evidence transfer |

### 5.1 Hardware and Memory Physics

Chip math capacity has grown far faster than the rate at which data moves out of main chip memory. As a result, modern serving spends most of its time and energy hauling weights and saved chat memory rather than multiplying numbers.

- **On-chip workblock scheduling:** Instead of launching tiny separate compute tasks with idle gaps between them, modern runtimes keep long-lived workblocks resident on chip cores. Specialized groups of threads overlap memory fetches with math operations so cores stop stalling on data arrivals. *Status: Shifting right now from custom vendor libraries into open compiler stacks.*
- **Low-precision math formats:** Moving from 16-bit numbers down to 8-bit and 4-bit block-scaled formats cuts memory traffic and storage footprints sharply. Fewer bits per weight and per saved chat entry let one chip hold more concurrent sessions without adding memory stacks. *Status: 8-bit formats are near commodity; 4-bit formats with stable reasoning quality are shifting right now.*
- **Memory-first chip packaging:** Chipmakers now stack wider memory dies closer to compute chips and link neighboring packages with high-speed short-reach interconnects. This physical layout directly attacks the bandwidth wall that governs reply speed. *Status: Shifting right now across flagship systems; thermal density and packaging yield remain open limits.*

### 5.2 Model Architecture

Model designers are rewriting internal lookup and math layers specifically to shrink saved chat memory and reduce active math per reply step.

- **Compressed chat notes:** Older designs store full-width saved tables for every past word. Newer architectures compress past context into compact shared notes before saving them. Shrinking each saved note lets servers keep far longer conversations in chip memory across tool waits. *Status: Shifting right now into mainstream open-weight releases; exact recall under extreme compression remains open.*
- **Sparse specialist routing:** Rather than activating every parameter for every word, sparse models route each word to a small subset of specialist sub-networks. Total knowledge capacity grows while active math per step stays flat, though memory capacity still holds all specialists. *Status: Coarse routing is commodity; fine-grained routing balanced across fast interconnects is shifting right now.*
- **Hybrid short-plus-long memory layers:** Combining fixed-size running-state layers with occasional full-history lookup layers avoids runaway square-law memory growth on very long sessions. Running-state layers handle local continuity cheaply while lookup layers preserve exact cross-file references. *Status: Shifting right now; choosing the exact layer mix for multi-file coding remains open.*

### 5.3 Reasoning and Verification

Progress in coding and math agents now comes less from raw text prediction and more from structured practice against real checkers.

- **Asynchronous practice workers:** Decoupling slow multi-step practice attempts from weight updates prevents long-running reasoning chains from stalling training clusters. Idle serving capacity can also run off-peak practice safely when live interactive queues drop to zero. *Status: Shifting right now; keeping weight staleness from destabilizing learning remains open.*
- **Automated test checkers:** Grading candidate patches against unit tests, compilers, and formal rules replaces noisy human preference guesses with objective pass-or-fail outcomes. This shifts the bottleneck from labeling data to building fast, trustworthy, isolated checking environments. *Status: Commodity for unit-tested code and math; open for UI design, architecture, and ambiguous product specs.*
- **Difficulty-filtered training:** Spending practice compute on tasks the model always passes or always fails yields almost no learning signal. Filtering queues to focus on medium-difficulty tasks where the model sometimes succeeds focuses budget where weight updates actually move capability. *Status: Shifting right now; preventing reward gaming against narrow test suites remains open.*

### 5.4 Serving and Fast Fabrics

Serving software is splitting apart monolithic model servers into specialized pools wired over high-speed networks.

- **Separated reading and reply pools:** Placing prompt-reading workers and reply-writing workers on separate chip pools stops long prompt reads from stalling active streams. Each pool scales independently based on prompt length versus reply length, while collapsing back together when links are slow or prompts are tiny. *Status: Shifting right now; dynamic pool resizing under bursty agent tool waits remains open.*
- **Fast direct memory transfers:** Moving saved chat memory directly between chip memories over high-speed fabrics avoids slow host-memory copies. Without fast direct transfers, separating reading from replies wastes more time moving saved notes than it saves. *Status: Shifting right now inside single racks; cross-rack and multi-cloud portability remain open.*
- **Multi-core stateless routing:** Moving request routing, prefix tracking, health probes, and admission control into native multi-core services eliminates single-thread host bottlenecks. Stateless horizontal scaling lets routers keep pace with thousands of concurrent agent streams while enforcing strict tenant isolation. *Status: Rapidly becoming commodity in serious deployments; deadline-aware cross-turn scheduling remains open.*

### 5.5 Agent Harnesses and Enterprise Governance

As model quality rises, the surrounding harness—how logs shrink, how safety runs, and how records stay tamper-evident—decides real-world adoption.

- **Fixed-size log compaction:** Coding agents generate huge tool outputs that quickly overflow context limits and inflate prompt-reading bills. Structured compaction replaces raw noisy logs with bounded summaries while preserving active constraints, file paths, and failing assertions. *Status: Shifting right now; knowing which exact detail a future turn will need remains an open problem.*
- **Layered runtime safety:** Enterprises cannot rely on polite system instructions to stop prompt overrides, hidden encodings, poisoned external text, or dangerous tool calls. Dedicated companion safety services enforce independent inspection stages outside the model and validate every release against automated offensive probes. *Status: Shifting right now; stopping subtle multi-turn goal drift without blocking legitimate work remains open.*
- **Tenant-isolated audit custody:** Regulated teams require database-level row isolation, append-only locked storage, and external signing keys controlled outside the compute cluster. Every policy change and accepted recommendation must trace back to verifiable source fingerprints and human sign-off. *Status: Commodity in traditional finance infrastructure, shifting right now into AI platforms; standardized cross-vendor custody proofs remain open.*

---

## 6. Plain-English Word Key

Every plain-English phrase used above corresponds to a standard engineering term. This table anchors each everyday phrase to its formal technical name.

| Plain-English Phrase Used Above | Standard Engineering Term | Short Meaning |
| --- | --- | --- |
| Saved chat memory | KV cache | Stored intermediate attention states reused across conversation turns |
| Prompt reading / reading pass | Prefill | Parallel processing of all input tokens before the first reply word |
| Reply writing / reply pass | Decode | Sequential generation of output tokens, usually limited by memory bandwidth |
| Separated reading and reply pools | Disaggregated prefill-decode serving | Running prefill and decode on separate worker pools to stop interference |
| Fast direct memory transfers | RDMA / NVLink KV transfer | Moving cached attention states directly between accelerators without host copies |
| On-chip workblock scheduling | Persistent GPU kernels / warp specialization | Keeping long-lived compute blocks resident on chip to overlap memory and math |
| Low-precision math formats | FP8 / FP4 / NVFP4 / MXFP4 quantization | Using fewer bits per number to shrink memory footprint and bandwidth demand |
| Memory-first chip packaging | HBM stacking and co-packaged silicon | Placing high-bandwidth memory stacks directly beside compute dies |
| Compressed chat notes | Multi-Head Latent Attention (MLA) | Projecting past keys and values into a low-rank latent vector before caching |
| Sparse specialist routing | Mixture-of-Experts (MoE) | Routing each token to a small subset of feed-forward expert sub-networks |
| Hybrid short-plus-long memory layers | Hybrid Attention + State Space Models (SSM) | Mixing constant-memory recurrent layers with full attention layers |
| Asynchronous practice workers | Async RL rollout workers | Decoupling trajectory generation from gradient updates during post-training |
| Automated test checkers | RLVR (Reinforcement Learning with Verifiable Rewards) | Training reasoning models against deterministic unit tests or formal verifiers |
| Difficulty-filtered training | Online curriculum filtering (e.g., pass-rate gating) | Selecting medium-difficulty tasks with non-zero learning signal |
| Multi-core stateless routing | Non-GIL Go HTTP router | Concurrent request proxy avoiding single-threaded interpreter lock contention |
| Fixed-size log compaction | Bounded context compaction | Summarizing or pruning tool logs to cap prompt length across long agent loops |
| Four-stage runtime safety check | 4-layer Guardrails sidecar (`services/guardrails`) | Independent checks for jailbreaks, encodings, indirect RAG injection, and tool sandboxing |
| Tenant row locks | PostgreSQL Row-Level Security (RLS) | Database-enforced row isolation restricting each query to one tenant |
| Append-only audit custody | WORM Object Lock + External KMS Signing | Create-only locked storage paired with independent cryptographic checkpoint signatures |
| Content fingerprint | SHA-256 digest | Cryptographic hash uniquely identifying exact file or record contents |
| Matched held-out replay | Preregistered matched-cohort evaluation | Testing policies on untouched tasks with frozen rules and reversal criteria |

---

## 7. Honest Governance Boundary

This repository and whitepaper operate under strict pre-release evidence rules:

- **`claims_allowed: false`:** No draft analysis or modeled mechanism counts as a verified production performance claim without independent human review.
- **`production_authorized: false`:** Every deployment manifest in `deploy/k8s/`, database schema in `deploy/db/`, and custody adapter in `services/audit_retention/` ships fail-closed and non-authorizing.
- **No invented numbers:** This document reports no synthetic internal multipliers, no customer logos, and no revenue claims. Where a trial outcome appears, it cites the public 48-task repair experiment recorded in `vision/NORTH-STAR-VISION.md`.
- **What remains required for production use:** Real deployment requires provider-backed identity, encrypted workload transport, isolated tenant worker pools, and independent locked audit custody. It also requires a permissioned held-out trial clearing pre-registered quality, deadline, and spend gates.
