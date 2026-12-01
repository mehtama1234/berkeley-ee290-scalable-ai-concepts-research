# Why does adding more machines sometimes make training slower instead of faster?

> **Status:** `draft_awaiting_meaning_review` · `claims_allowed: false` · **Everyday words:** bridge, handshakes, waiting, pipeline, slowest

## Layer 1 — Everyday Puzzle & Plain Answer
**Puzzle:** Why can splitting one big job across more machines actually stall the whole cluster?

Splitting a model across machines frees memory, but every split creates new handshakes across the bridge between them. If heavy handshakes cross a narrow bridge or a pipeline leaves workers waiting on the slowest machine, total speed drops. Adding machines pays off only when heavy handshakes stay on fast local links and batches stay large enough to keep everyone busy.

## 5-Rung Why-Ladder (Fundamental Limit: `waiting_or_movement`)
1. **What changed:** 5D parallelism (DP, FSDP/ZeRO, TP, PP, EP) maps each sharding axis onto matching hardware interconnects—keeping Tensor Parallelism inside fast NVLink nodes while running FSDP, Pipeline, and Expert Parallelism across slower InfiniBand links with overlapped communication.
2. **Why it helps:** Sharding optimizer states and weights cuts per-GPU static memory from 16 bytes/param to fit 80 GiB HBM, while confining blocking per-layer AllReduces to 900 GB/s NVLink prevents 10x slower inter-node links from stalling every layer.
3. **Why that matters:** Directly addresses the waiting_or_movement bottleneck across multi-tier cluster interconnects and synchronous pipeline/straggler barriers.
4. **Simple picture:** Two kitchen teams passing ingredients through a narrow service window every five seconds instead of finishing whole dishes on their own counter before passing a tray.
5. **What would disprove it:** If inter-node InfiniBand bandwidth equaled intra-node NVLink bandwidth and hardware had zero stragglers or failures, placing Tensor Parallelism across nodes would show no communication cliff.

## Layer 2 — Familiar Example, Break Point & Transfer Check
- **Familiar situation:** A construction crew splitting blueprints across two buildings connected by a single-lane footbridge: if workers must sync after every brick, the bridge jams; if each building builds a whole wall first, the bridge stays clear.
- **Where the analogy breaks:** In real GPU fleets, communication can be overlapped asynchronously with matrix compute using separate DMA engines, and a single degraded GPU or silent hardware fault can halt thousands of synchronous ranks at once.
- **Boundary / counterexample:** At 1,000+ GPU scale, mean-time-between-failures (MTBF), straggler GPUs, and checkpoint recovery dominate real goodput beyond first-order bandwidth formulas.
- **Transfer puzzle:** A 64-person software team splits a single tightly coupled file into 64 pieces and requires everyone to merge and wait for all 64 approvals after every 5 lines of code. *Why does throughput collapse as headcount grows, and how should the work be partitioned between tightly coupled local pairs and loosely coupled teams?*
  - *Strong answer:* Identifies that global synchronous merges after tiny edits create a communication/straggler barrier; recommends tight local pairing (intra-node TP) with larger independent milestones across teams (PP/DP with large M).
  - *Common misconception:* Assumes doubling the number of engineers working on the same tightly coupled loop will double code output.

## Layer 3 — Technical Names & Provenance
- **Technical names:** **FSDP / ZeRO-3** (sharding model state across GPUs and gathering weights on demand), **Tensor Parallelism (TP) AllReduce** (frequent per-layer handshakes that require a wide local NVLink bridge), **1F1B Pipeline Bubble** (startup and cooldown waiting time proportional to (PP-1)/(M+PP-1))
- **Source:** `research/deep-surveys/multi-dimensional-parallelism-and-communication.md` (SHA-256: `cde78e982f71e404…`)
- **What proof does not establish:** First-order alpha-beta communication models do not capture tail congestion, silent data corruption, or cluster restart downtime seen in real multi-thousand-GPU pre-training runs.
