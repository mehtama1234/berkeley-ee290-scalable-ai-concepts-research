# Delivering Accepted AI Work on Time: Platform Architecture and Five-Year Field Outlook

**Deck Format:** 14-slide conference keynote script derived from `research/PLATFORM-ARCHITECTURE-AND-FIELD-TRENDS-WHITEPAPER.md`.
**Governance Flags:** `claims_allowed: false` | `production_authorized: false`

---

## Slide 1: Delivering Accepted AI Work on Time — Architecture and Five-Year Field Outlook

### Bullets
- Faster single model replies do not guarantee finished coding patches by the promised deadline.
- Multi-step agents link memory, routing, tool waits, retries, and safety into one tight loop.
- This keynote presents six reusable modular building blocks already implemented in this repository.
- It also maps five major field trends and fifteen subtrends shaping 2026 to 2031.

### Visual / Diagram Specification
- Full-bleed dark-slate title layout with a clean five-stage horizontal flow across the lower third.
- The flow reads: `Prompt Reading -> Saved Chat Memory -> Tool Wait -> Retry Check -> Accepted Patch`.
- Subtle pre-release badge in the top corner displaying `claims_allowed: false` and `production_authorized: false`.

### Speaker Notes
Welcome everyone. Most talks about AI systems focus on making one single model call run faster. Today we ask a harder, more practical question. How do you lower the total cost of delivering an accepted coding patch to a user before the promised deadline? Over the next fourteen slides, we will trace why local speedups break neighboring layers. Then we will walk through six clean, swappable building blocks built in this codebase. Finally, we will look ahead five years across hardware, models, reasoning, serving, and enterprise governance. Everything here is pre-release and grounded strictly in inspected code and public trials.

---

## Slide 2: Why Speeding Up One AI Layer Often Slows Down the Whole Task

### Bullets
- Multi-step coding agents run many turns of reading, writing, tool calls, and retries per ticket.
- Platform teams chase busy workers while agent teams chase higher completion through longer histories.
- When both teams share one budget and one deadline, local rules collide at physical limits.
- A change that speeds up one request can push total finished tasks downward.

### Visual / Diagram Specification
- Five-step vertical causal ladder labeled `Why 1` through `Why 5`, descending from `Faster Single Replies` at the top.
- Four physical walls sit at the bottom: `Finite Memory`, `Transfer Bandwidth`, `Tool Waits`, and `Delayed Error Signals`.

### Speaker Notes
Single-turn chat hides system coupling. Coding agents expose it immediately because one user request spawns many internal steps. If you shrink history to cut prompt reading time, the agent can forget a repository rule. Recovering from that mistake takes several extra turns. Meanwhile, if you hold saved chat memory through every slow test run, arriving users sit in a growing queue. Both teams mean well, yet their local scorecards pull in opposite directions. Until every layer shares one task-level target, local wins keep causing hidden global losses.

---

## Slide 3: The Hidden Collision Between Saved Chat Memory, Tool Waits, and Retries

### Bullets
- Reading a long prompt demands heavy parallel math, while writing replies waits on memory bandwidth.
- Mixing reading and reply turns on one worker pool freezes active streams during long reads.
- Holding saved chat memory during slow tool runs avoids re-reading, yet crowds out waiting users.
- Automatic retries can fix a broken patch, or repeat the same mistake until the deadline passes.

### Visual / Diagram Specification
- Four-quadrant collision matrix showing `Local Change`, `Local Win`, `Cross-Layer Breakage`, and `Physical Limit Hit` for four policies: `Hold Memory`, `Evict Immediately`, `Aggressive Trimming`, and `Extra Retries`.

### Speaker Notes
Let us look closely at the physics inside one coding session. Every turn splits into two very different workloads: reading the full history and writing the next short step. Put both on one shared worker pool, and one long prompt read pauses everyone else's reply stream. Next, the agent runs a test suite that takes thirty seconds. Keep the saved chat memory pinned, and you starve new sessions. Drop it immediately, and you pay to re-read everything on turn two. There is no free lunch here; every choice trades memory capacity against data movement and waiting time.

---

## Slide 4: Stop Counting Fast Replies; Count Total Spend per Accepted On-Time Task

### Bullets
- The governing ratio divides total cohort spend by distinct tasks passing acceptance checks on time.
- Charge every attempt, failed retry, paid model call, tool run, and allocated idle capacity.
- Fast rejected patches and late correct patches both score zero in the denominator.
- In our 48-task public repair trial, shared retention delivered 36 on-time passes and beat fixed guesses.

### Visual / Diagram Specification
- Large centered equation banner: `Total Attributable Cohort Spend / Distinct Accepted On-Time Tasks`.
- Below it, a side-by-side scorecard from `vision/NORTH-STAR-VISION.md` shows `48 Tasks`, `180-Second Deadline`, and `36/48 Passing Under Shared Retention`.
- A red-flagged stamp reads `Fixed Alternatives Did Not Clear Adoption Gate`.

### Speaker Notes
If you want teams to stop fighting each other, give them one shared scoreboard. Divide total attributable spend across the cohort by the count of distinct tasks that pass acceptance checks on time. Count every submitted task once. Include failed retries, tool runs, and idle reserved capacity in the numerator. Do not allow dropping hard tickets to game the score. We tested this exact metric on 48 public coding repair tasks under a 180-second deadline. Shared least-recently-used retention delivered 36 accepted on-time patches. Neither fixed alternative cleared our pre-registered adoption gate, proving why real matched trials beat intuition.

---

## Slide 5: Six Modular Building Blocks Keep Policy, Traffic, Safety, and Proof Separate

### Bullets
- The platform splits governance, routing, task orchestration, safety, custody, and replay into six blocks.
- Shared helpers in `services/common` enforce strict message parsing, body caps, and signed tenant assertions.
- Hardened templates in `deploy/k8s` add default-deny network boundaries and air-gapped test runners.
- Each block sits behind a strict interface so teams can swap any piece independently.

### Visual / Diagram Specification
- Clean architectural block diagram showing six numbered boxes connected by labeled arrows: `1. app/backend`, `2. services/router-go`, `3. services/orchestrator`, `4. services/guardrails`, `5. deploy/db + services/audit_retention`, and `6. Matched Replay Engine`, all resting on `services/common` and `deploy/k8s`.

### Speaker Notes
Good architecture draws clear fences around separate failure modes. Instead of building one tangled monolith, this repository separates six distinct responsibilities. Policy and approvals live in `app/backend`. Fast concurrent traffic routing lives in `services/router-go`. Background task loops and bounded logs live in `services/orchestrator`. Four-stage runtime safety lives in `services/guardrails`. Database row locks and create-only custody live in `deploy/db` and `services/audit_retention`. Finally, matched held-out replay validates changes before rollout. Every boundary is explicit, testable, and swappable without rewriting neighboring layers.

---

## Slide 6: Blocks 1 and 2 — Evidence Control Plane and Multi-Core Split-Pool Router

### Bullets
- Block 1 (`app/backend`) registers trials, checks source fingerprints, records human approvals, and mints tenant assertions.
- Merging approvals into traffic routing slows live requests and risks automated self-approval.
- Block 2 (`services/router-go`) separates reading from replies on fast links and isolates tenant pools.
- Whenever live user traffic arrives, the router immediately clears background practice leases.

### Visual / Diagram Specification
- Split two-column architectural card. Left card (`app/backend`): `Identity -> Role Gate -> Signed Tenant Assertion`. Right card (`services/router-go`): `Live Queue -> Prefix Lookup -> Tenant Worker Pool`, with a preemption switch cutting off `Background Practice Lease`.

### Speaker Notes
Block 1 is the Policy, Evidence, and Approval Control Plane in `app/backend`. It never executes untrusted code or runs model weights. Its sole job is governance: verifying user identity, minting short-lived tenant assertions, and recording signed human decisions. Block 2 is the Multi-Core Split-Pool Serving Router in `services/router-go`. Built with zero external dependencies, it avoids single-threaded host bottlenecks under heavy streaming load. It tracks saved prompt prefixes, separates reading from replies when fast links exist, strips inbound secrets, and enforces strict per-tenant pools. Best of all, live traffic always preempts background practice work immediately.

---

## Slide 7: Blocks 3 and 4 — Step-Checked Task Runner and Four-Stage Runtime Safety

### Bullets
- Block 3 (`services/orchestrator`) polls health, requests idle practice leases, and enforces strict log size caps.
- Only failures carrying a concrete check and measured pass rate enter the practice curriculum queue.
- Block 4 (`services/guardrails`) inspects overrides, hidden encodings, untrusted retrieved text, and tool arguments.
- An automated suite of 24 attack probes and 6 safe controls verifies every safety change.

### Visual / Diagram Specification
- Left side (`services/orchestrator`): `Failure Intake -> Size & Duplicate Filter -> Review Log vs. Verified Curriculum Queue`. Right side (`services/guardrails`): Four sequential vertical gates (`1. Overrides`, `2. Encodings`, `3. Retrieved Text`, `4. Tool Sandbox`) with a `24 Attack + 6 Control` probe badge.

### Speaker Notes
Block 3 is the Step-Checked Task Runner and Log Trimmer in `services/orchestrator`. Background loops fail badly when unverified errors poison training queues or logs fill disks. Our runner bounds every file, removes duplicates using content fingerprints, and strips raw prompts in team mode. Blocked safety traces wait in a review log rather than entering practice automatically. Block 4 is the Four-Stage Runtime Safety Check in `services/guardrails`. It runs outside the model so hostile text cannot talk its way past instructions. Every release runs 24 attack probes and 6 safe controls to ensure zero bypasses and zero false blocks.

---

## Slide 8: Blocks 5 and 6 — Tenant Row Locks, Append-Only Custody, and Matched Replay

### Bullets
- Block 5 (`deploy/db` and `services/audit_retention`) enforces database-level tenant row locks and create-only custody.
- Audit chains link sequential event fingerprints, reject rollbacks, and verify external signing keys.
- Block 6 calibrates policies via matched held-out replay and non-blocking mirror runners before rollout.
- Pre-registered kill criteria stop rollout if quality, deadline, or spend gates fail to clear.

### Visual / Diagram Specification
- Left panel (`Block 5`): Database rows locked by `tenant_id` feed an append-only chain with an external key seal.
- Right panel (`Block 6`): `Freeze Rules -> Matched Replay -> Check Kill Criteria -> Human Decision`.

### Speaker Notes
Enterprise trust requires proof that cannot be quietly edited after an incident. Block 5 pairs database-level tenant row locks in `deploy/db` with create-only custody adapters in `services/audit_retention`. Sequence numbers increment strictly by one, overwrites fail closed, and external signing keys live outside the compute cluster. Block 6 is the Matched Held-Out Replay and Experiment Engine. Before looking at held-out outcomes, teams freeze tasks, acceptance checks, deadlines, and reversal rules. If a candidate fails quality floors, misses deadlines, or matches simpler baselines within uncertainty, the kill criteria stop rollout immediately.

---

## Slide 9: Field Trend 1 — Hardware and Memory Physics Shift From Raw Math to Data Movement

### Bullets
- Chip math speed outpaces memory transfer speed, making data movement the main serving bottleneck.
- **On-chip workblock scheduling** keeps long-lived work resident so memory fetches overlap math steps.
- **Low-precision math formats** cut bits per weight and saved note, fitting more sessions per chip.
- **Memory-first chip packaging** places wider memory stacks beside compute chips over short links.

### Visual / Diagram Specification
- Three horizontal trend bars compare `Math Compute Speed` against `Memory Bandwidth Growth`.
- Three subtrend tiles labeled `Shifting Now` show `On-Chip Workblock Scheduling`, `Low-Precision Math Formats`, and `Memory-First Packaging`.

### Speaker Notes
Now let us zoom out to the five major field trends shaping 2026 through 2031. Trend 1 is Hardware and Memory Physics. Modern compute chips already multiply numbers faster than main chip memory can feed them. Consequently, reply generation spends most of its time waiting on data movement. Three subtrends attack this wall directly. On-chip workblock scheduling overlaps memory fetches with math inside persistent thread groups. Low-precision 8-bit and 4-bit formats shrink weights and saved chat memory so each chip serves more concurrent sessions. Memory-first packaging stacks wider memory dies directly beside compute chips.

---

## Slide 10: Field Trend 2 — Model Architectures Shrink Memory Footprint Without Losing Reach

### Bullets
- Model builders now design layers specifically to shrink saved chat memory across long sessions.
- **Compressed chat notes** store compact shared summaries instead of full-width history per past word.
- **Sparse specialist routing** activates small parameter subsets per word while growing total model capacity.
- **Hybrid short-plus-long memory layers** mix constant-size running state with periodic full-history lookup.

### Visual / Diagram Specification
- Side-by-side bar chart shows `Standard Full History` shrinking under `Compressed Chat Notes` and `Hybrid Memory Layers`.
- Beside it sits a routing fan-out graphic labeled `Sparse Specialist Routing`.

### Speaker Notes
Hardware alone cannot solve the memory wall, so Trend 2 rewrites model architecture itself. First, compressed chat notes project past context into compact shared notes before saving them. Smaller saved notes let servers hold far more active sessions across long tool waits. Second, sparse specialist routing sends each word to a small subset of sub-networks, keeping active math low while total knowledge grows. Third, hybrid short-plus-long memory layers combine fixed-size running states with occasional full lookups. The open challenge through 2031 is keeping exact detail recall intact under heavy compression.

---

## Slide 11: Field Trend 3 — Reasoning Improves Through Checked Practice, Not Longer Guesses

### Bullets
- Coding and math gains now stem from structured practice graded by objective checkers.
- **Asynchronous practice workers** decouple slow multi-step runs from weight updates and use idle capacity.
- **Automated test checkers** replace noisy preference guesses with repeatable unit tests and compilers.
- **Difficulty-filtered training** focuses compute on medium-hard tasks where weight updates carry real signal.

### Visual / Diagram Specification
- Circular three-node practice loop: `Asynchronous Practice Workers` -> `Automated Test Checkers` -> `Difficulty-Filtered Training Queue`, with a dashed input labeled `Off-Peak Idle Serving Capacity`.

### Speaker Notes
Trend 3 transforms how reasoning models improve. Simply predicting more text hits diminishing returns on complex engineering tasks. Instead, frontier teams run asynchronous practice workers that generate multi-step solutions without stalling weight updates. Automated test checkers grade those solutions objectively against compilers, unit tests, and formal rules. Difficulty-filtered training drops tasks the model already aces or always fails, concentrating compute on medium-difficulty problems. Automated checking is now commodity for unit-tested code. The major open frontier is verifying open-ended design tasks that lack fast repeatable tests.

---

## Slide 12: Field Trend 4 — Serving Splits Reading From Replies Across Fast Fabrics

### Bullets
- Monolithic model servers are breaking into specialized pools connected over fast direct links.
- **Separated reading and reply pools** keep heavy prompt reads from stalling active reply streams.
- **Fast direct memory transfers** move saved chat memory straight between chips without host copies.
- **Multi-core stateless routing** removes single-thread host bottlenecks and enforces strict tenant pool boundaries.

### Visual / Diagram Specification
- Network diagram shows `Multi-Core Stateless Router` sending long prompts to a `Reading Pool` and moving saved notes to a `Reply Pool`.
- A fallback arrow reads `Collapse to Single Pool on Slow Links`.

### Speaker Notes
Trend 4 is Serving and Fast Fabrics. When long prompt reading and sequential reply writing share one pool, tail delays spike unpredictably. Separated reading and reply pools let teams size each phase independently. However, splitting pools works only when fast direct memory transfers move saved chat memory between chips without slow host copies. On slow links or tiny prompts, the router collapses back to single-pool execution automatically. Finally, multi-core stateless routing replaces single-threaded host proxies. Joint scheduling across tool waits, memory residency, and strict user deadlines remains an open frontier.

---

## Slide 13: Field Trend 5 — Agent Harnesses Win Enterprise Trust Through Bounded Logs and Custody

### Bullets
- As base models improve, the surrounding agent harness decides real-world enterprise reliability and cost.
- **Fixed-size log compaction** trims huge tool outputs while keeping active constraints and failing checks.
- **Layered runtime safety** enforces external multi-stage checks against overrides, encodings, and unsafe tool calls.
- **Tenant-isolated audit custody** combines database row locks, create-only storage, and external signing keys.

### Visual / Diagram Specification
- Three-pillar trust diagram supports a top beam labeled `Enterprise Agent Adoption`.
- The three pillars show `Fixed-Size Log Compaction`, `Layered Runtime Safety`, and `Tenant-Isolated Audit Custody`.

### Speaker Notes
Trend 5 brings everything together at the enterprise boundary. Even a brilliant base model fails in production if its surrounding harness leaks data or burns budget. Fixed-size log compaction keeps sprawling compiler and search outputs from overflowing context limits. Layered runtime safety inspects inputs, encodings, retrieved text, and tool arguments outside the model context. Tenant-isolated audit custody ensures no single bug or host compromise can mix tenant records or rewrite history. Knowing exactly which log detail a future turn needs remains an open research challenge.

---

## Slide 14: What Is Commodity, What Is Shifting, and Our Honest Governance Boundary

### Bullets
- Commodity today: dense chip math, basic batching, unit-test checkers, and simple tool loops.
- Shifting now: low-precision formats, compressed notes, split serving pools, log compaction, and custody adapters.
- Still open: deadline-aware joint scheduling, lossless compaction, and checking ambiguous engineering tasks.
- Governance boundary: `claims_allowed: false` and `production_authorized: false` until permissioned trials clear all gates.

### Visual / Diagram Specification
- Three-column maturity roadmap (`Commodity 2026` | `Shifting 2026–2028` | `Open 2028–2031`) sits above a governance banner.
- The banner cites `vision/NORTH-STAR-VISION.md`, `claims_allowed: false`, `production_authorized: false`, and Section 6 of the whitepaper.

### Speaker Notes
Let us close with clear boundaries. Dense math, basic batching, and unit-test checking are commodity today. Low-precision formats, compressed chat notes, split serving pools, bounded log compaction, and locked audit custody are shifting rapidly right now. Deadline-aware joint scheduling and checking ambiguous engineering work remain open through 2031. Equally important is our governance boundary. Every manifest and custody adapter in this repository ships fail-closed with `claims_allowed: false` and `production_authorized: false`. Real deployment requires provider-backed identity, encrypted transport, isolated tenant pools, and a permissioned held-out trial clearing pre-registered gates. Thank you.
