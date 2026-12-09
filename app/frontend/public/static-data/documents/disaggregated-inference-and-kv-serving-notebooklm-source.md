# berkeley-ee290-scalable-ai-concepts-research — Why does reading one long prompt make everyone else's chat stutter?

# Deep Survey 06: Disaggregated Prefill-Decode Serving & KV-Cache Scheduling

- **Theme Slug:** `disaggregated-inference-and-kv-serving`
- **Fundamental Limit:** `waiting_or_movement`
- **Pinned Local Sources:**
  - `raw-material/auto-ingested/syllabus-f2026.txt` (UC Berkeley EE 290/194 Fall 2026, Part 4: L18–L20 — *High-Performance Inference Frameworks: Dynamo, TRT-LLM, vLLM, and SGLang*)
  - `raw-material/auto-ingested/lecture2.txt` (L2: *Roofline thinking and training vs. serving token economics*)
  - `raw-material/frontier-sources/06-dynamo-vllm-sglang-inference.md` (NVIDIA Dynamo 1.0 GA GTC 2026; vLLM PagedAttention vs. SGLang RadixAttention high-concurrency benchmark `sglang#21061`)

---

## 1. First-Principles Derivation: Why Prefill and Decode Clash on One GPU
LLM inference consists of two physically opposite workloads (`06-dynamo-vllm-sglang-inference.md`):
1. **Prefill (Prompt Processing):** Processes all $L_{\text{in}}$ prompt tokens in parallel. Large matrix-matrix multiplies push arithmetic intensity above the GPU ridge point (**compute-bound**). Prefill governs **Time-to-First-Token (TTFT)** and prefers smaller Tensor Parallelism (TP) to minimize communication overhead.
2. **Decode (Token Generation):** Generates one output token per step per active request. Each step reads the entire model weights + accumulated KV cache from HBM for just $B$ tokens (**memory-bandwidth-bound**). Decode governs **Inter-Token Latency (ITL)** and benefits from larger batch sizes $B$ and larger TP (pooling HBM bandwidth across GPUs).

When prefill and decode are **colocated** on the same GPU pool, every incoming long-context prompt preempts or piggybacks on active decode iterations, causing severe ITL latency spikes (head-of-line blocking) while decode steps leave Tensor Cores underutilized.

## 2. Disaggregation, KV Paging & Prefix Trees
- **Disaggregated Serving (NVIDIA Dynamo 1.0):** Splits the serving cluster into dedicated **prefill workers** and **decode workers**, transferring computed KV caches across pools over high-speed **RDMA** (`06-dynamo-vllm-sglang-inference.md`). Each pool scales independently with its own optimal TP degree, eliminating prefill-induced decode stalls as long as RDMA KV-transfer time is smaller than the stall it avoids.
- **PagedAttention (vLLM):** Virtualizes KV caches into fixed-size non-contiguous memory blocks, eliminating contiguous pre-allocation fragmentation so more concurrent decode requests fit in VRAM.
- **RadixAttention (SGLang):** Organizes cached KV blocks in a radix prefix tree so multi-turn chats, shared system prompts, and agentic tree-of-thought branches reuse already-prefilled KV prefixes without recomputation.

## 3. Three-Lens Frontier Triangulation
- **Academia:** DistServe and subsequent disaggregated serving formulations proved that colocated continuous batching cannot simultaneously satisfy tight TTFT and ITL SLOs under mixed prompt/output lengths without over-provisioning GPUs.
- **Industrial Lab:** By 2026, nearly every major serving stack—NVIDIA Dynamo 1.0 (GA at GTC 2026), TensorRT-LLM, vLLM, and SGLang—supports prefill-decode disaggregation, KV-aware routing, and prefix caching.
- **Industry Production Reality:** Real-world clusters frequently fail outside the GPU kernel. In a March 2026 high-concurrency stress test (`sglang#21061`, `06-dynamo-vllm-sglang-inference.md`), vLLM completed **16,369 requests** (**363.76 req/s**, **0.414s** avg latency, **251.12%** host CPU across ~2.5 cores), while SGLang completed **6,750 requests** (**150.00 req/s**, **1.013s** avg latency) because its Python router hit a **127.09% single-core host CPU / GIL bottleneck**—starving the GPU from the host control plane.
- **Gap Diagnosis:** Teams benchmark single-request tokens/sec or peak offline throughput, overlooking that production serving SLOs are broken by prefill-decode interference, KV-cache transfer latency over slow networks, or single-threaded host-CPU scheduling under high concurrency.

## 4. Disproof & Verification Criteria
- **Falsification Test:** If prompt lengths are uniformly tiny ($L_{\text{in}} \le 64$ tokens) so prefill finishes in sub-millisecond time—or if cross-node KV transfer runs over slow Ethernet where RDMA transfer takes longer than recomputing prefill—disaggregation adds network overhead without improving TTFT or ITL.
- **Zero-GPU Lab Anchor:** `labs/lab06_disaggregated_inference_and_kv_serving.py` compares colocated vs. disaggregated TTFT and p99 ITL under mixed short/long prompts, models RDMA vs. slow-network KV transfer breakeven, and simulates host-CPU router saturation capping GPU throughput.

---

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
