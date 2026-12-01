# Why does reading one long prompt make everyone else's chat stutter?

> **Status:** `draft_awaiting_meaning_review` · `claims_allowed: false` · **Everyday words:** reading, typing, lanes, handoff, clerk

## Layer 1 — Everyday Puzzle & Plain Answer
**Puzzle:** Why can one user pasting a huge document cause slow, jerky replies for every other user on the same server?

Reading a long prompt uses heavy parallel math, while typing replies one word at a time waits on memory speed. Putting both jobs in one shared lane lets one huge reading burst freeze every typing stream, unless you split them into separate lanes with a fast handoff. Even with split lanes, a slow front-desk clerk scheduling requests on one CPU core can still starve the whole cluster.

## 5-Rung Why-Ladder (Fundamental Limit: `waiting_or_movement`)
1. **What changed:** Disaggregated serving (NVIDIA Dynamo 1.0) separates compute-bound prefill workers from memory-bandwidth-bound decode workers with RDMA KV-cache transfer, alongside PagedAttention (vLLM) and RadixAttention prefix trees (SGLang).
2. **Why it helps:** Dedicated prefill pools absorb long-prompt bursts without preempting active decode steps, while RDMA transfers the computed KV cache faster than recomputing it and each pool picks its own optimal Tensor Parallelism.
3. **Why that matters:** Removes the waiting_or_movement interference between mismatched compute-bound and memory-bound phases and exposes host-CPU scheduling stalls.
4. **Simple picture:** A grocery store putting shoppers with overflowing 200-item carts in a separate lane from express 3-item shoppers so nobody with a carton of milk waits twenty minutes.
5. **What would disprove it:** If all prompts are tiny (under 64 tokens) so prefill finishes in under a millisecond—or if KV transfer runs over slow 10G Ethernet where transfer takes longer than recomputing prefill—disaggregation adds transfer latency with no tail-latency benefit.

## Layer 2 — Familiar Example, Break Point & Transfer Check
- **Familiar situation:** A print shop separating massive 500-page book-binding jobs onto heavy presses while keeping quick one-page receipt printers in an express lane, connected by a fast conveyor belt.
- **Where the analogy breaks:** In LLM serving, the book-binding press must ship gigabytes of intermediate KV-cache state over RDMA to the receipt printer before the first word can be typed, and a single-threaded front-desk router (Python GIL) can still bottleneck both rooms.
- **Boundary / counterexample:** Disaggregation requires high-bandwidth RDMA (such as 400G InfiniBand/RoCE) and mixed or long prompt lengths; over slow Ethernet or tiny prompts, colocated serving is simpler and faster.
- **Transfer puzzle:** A photo lab runs huge 4K video renders and quick passport-photo prints on the same workstation; moving renders to a second machine connected by a slow USB 2.0 cable makes passport prints wait even longer. *Why did splitting the workload fail over USB 2.0, and what link speed threshold is required for separation to beat colocation?*
  - *Strong answer:* Explains that separating heavy batch jobs from latency-sensitive jobs only wins when the handoff transfer time is strictly smaller than the stall/recompute time avoided; USB 2.0 breaks the handoff budget just like 10G Ethernet breaks KV transfer.
  - *Common misconception:* Assumes splitting workloads onto separate machines always lowers latency regardless of interconnect speed.

## Layer 3 — Technical Names & Provenance
- **Technical names:** **Prefill-Decode Disaggregation (NVIDIA Dynamo)** (splitting reading and typing into separate GPU lanes linked by fast RDMA handoff), **PagedAttention & RadixAttention** (storing KV memory in non-contiguous pages and reusing shared prompt prefixes in a tree), **Host-CPU / GIL Router Bottleneck** (a single-core front-desk clerk starving fast GPUs under high request concurrency)
- **Source:** `research/deep-surveys/disaggregated-inference-and-kv-serving.md` (SHA-256: `f1d559bb632b6f1d…`)
- **What proof does not establish:** Throughput differences in one March 2026 high-concurrency stress test (vLLM 363.8 req/s vs SGLang 150 req/s on sglang#21061) reflect that specific router configuration and do not mean RadixAttention loses on prefix-heavy workloads.
