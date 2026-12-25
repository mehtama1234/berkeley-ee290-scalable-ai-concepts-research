# Splitting Prompt Reading From Reply Writing Cuts Tail Typing Pauses 18.8x Over 400G Links

- **Pinned Source:** `research/deep-surveys/disaggregated-inference-and-kv-serving.md`
- **Pinned Source SHA-256:** `f1d559bb632b6f1dc686794fdc24d5ba59373349edc0b52ff9da35e14d8a8ea6`
- **Verification Lab:** `labs/lab06_disaggregated_inference_and_kv_serving.py`
- **Plane:** Plane 4 — Split Serving & Multi-Core Routing
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Sharing One Chip Between Prompt Bursts and Live Replies Freezes Every Active Stream

Why does one user pasting a long document freeze live replies for everyone else on the same AI server?

Answering a user request has two opposite hardware phases. First, the chip reads the whole prompt at once in a heavy math burst. Second, the chip writes the reply one word piece at a time. That writing phase spends most of its time loading stored weights and saved word notes from main chip memory.

When both jobs share the same graphics chips, every new long prompt interrupts active reply streams. Every streaming user stalls while the chip finishes reading that long prompt. Meanwhile, even fast graphics chips can sit starved if a single-core host CPU router falls behind.

## Seven Everyday Serving Terms Anchor Prefill, Decode, and Network Transfers

| Everyday Words | Technical Term | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Reading a full prompt | Prefill | Processing all input word pieces together in parallel; limited by chip math speed (compute-bound). |
| Writing a reply word by word | Decode | Generating one output word piece per step per active user; limited by main chip memory speed (memory-bandwidth-bound). |
| Saved word notes | Key-Value (KV) cache | Per-word summary numbers kept in chip memory (HBM) so the model avoids re-reading earlier text. |
| Wait before the first word | Time-to-First-Token (TTFT) | Milliseconds from request arrival until the user receives the first output word piece. |
| Wait between reply words | Inter-Token Latency (ITL / TPOT) | Milliseconds between consecutive output word pieces while a reply streams to the user. |
| Separate read and write pools | Disaggregated serving | Running prompt reading on dedicated prefill chips and reply writing on dedicated decode chips, linked by fast cables. |
| Direct chip-to-chip network | Remote Direct Memory Access (RDMA) | High-speed network transfer (such as 400 Gbps) that copies saved word notes between servers without host CPU stalls. |

## Five Whys Trace Tail Typing Spikes and GPU Starvation to Waiting and Movement

1. **Why do active streaming users see sudden pauses when a long prompt arrives?**
   Because colocated serving runs prompt reading (prefill) and reply writing (decode) on the same graphics chips, so long prefill bursts preempt decode steps.
2. **Why can one GPU configuration not optimize both prompt reading and reply writing at once?**
   Because prefill is compute-bound and prefers smaller layer-splitting across chips (Tensor Parallelism, TP). Decode is memory-bandwidth-bound and benefits from larger batches and wider TP.
3. **Why does splitting prefill and decode onto separate servers still risk slowdowns?**
   Because the prefill pool must ship the full saved word notes (KV cache) across the network to the decode pool before reply writing starts.
4. **Why can a fast GPU cluster still lose most of its request throughput under heavy traffic?**
   Because the host server CPU runs request routing and scheduling. A single-core Python Global Interpreter Lock (GIL) router saturates before the graphics chips fill up.
5. **Why is this a physical wall? (Fundamental Limit: `waiting_or_movement`)**
   Colocated decode waits behind prefill bursts, and slow cables stall disaggregated KV transfers. Fast GPUs also sit idle whenever a single-core host CPU router bottlenecks scheduling.

## 400G RDMA Pools Drop Tail Wait to 18.0 ms While Multi-Core Routing Lifts Throughput 2.43x

Pinned evidence in `research/deep-surveys/disaggregated-inference-and-kv-serving.md` and `labs/lab06_disaggregated_inference_and_kv_serving.py` quantifies four serving mechanisms:

- **Disaggregated prefill and decode (NVIDIA Dynamo 1.0, GA at GTC 2026):** Separates prefill workers from decode workers and transfers KV caches over RDMA. In `lab06`, baseline decode wait is **18.0 ms** per word piece, while a 16,384-token prefill takes **320.0 ms**. Splitting the pools cuts 99th-percentile wait between words (p99 ITL) by **18.8x**, from **338.0 ms** down to **18.0 ms**.
- **Network transfer breakeven (`lab06`):** A 16,384-token KV cache (60 layers, GQA-8, 16-bit) occupies **4.03 GB**. Over 400 Gbps RDMA (50 GB/s), transfer takes **80.5 ms**, which beats the **320.0 ms** prefill cost. Over 10 Gbps Ethernet (1.25 GB/s), transfer takes **3,221.2 ms**, which breaks disaggregation.
- **KV memory paging and prefix trees:** vLLM's **PagedAttention** stores KV notes in fixed-size non-contiguous blocks to cut memory fragmentation. SGLang's **RadixAttention** stores KV blocks in a prefix tree so shared system prompts and multi-turn chats reuse already-read prefixes.
- **Multi-core host routing (`sglang#21061`, March 2026):** In a high-concurrency stress test, vLLM finished **16,369 requests** at **363.76 req/s** (**0.414 s** average latency). It used ~2.5 host CPU cores (**251.12%** CPU). SGLang finished **6,750 requests** at **150.00 req/s** (**1.013 s** average latency) after hitting a **127.09%** single-core GIL cap. In `lab06`, that cap starves **62.5%** of a 400 req/s GPU pool, while multi-core routing delivers **2.43x** higher throughput.

| Serving Design | Measured Result (Source / `lab06`) | Tradeoff or Failure Mode |
| :--- | :--- | :--- |
| Colocated prefill + decode | **338.0 ms** p99 ITL when a 16K prompt interrupts decode (`lab06`). | Zero KV network transfer, but long prompts stall every streaming user. |
| Disaggregated over 400G RDMA | **18.0 ms** p99 ITL (**18.8x** cut); **80.5 ms** KV transfer (`lab06`). | Needs RDMA fabric and separate prefill/decode pool sizing. |
| Disaggregated over 10G Ethernet | **3,221.2 ms** KV transfer for 4.03 GB KV cache (`lab06`). | Slower than recomputing prefill (320 ms); fails breakeven test. |
| Single-core Python GIL router | **150.00 req/s** (`sglang#21061`); **62.5%** GPU starvation (`lab06`). | Host CPU control plane blocks GPUs; multi-core routing yields **2.43x** throughput. |

## Tiny Prompts or Slow 10G Cables Falsify Split-Pool Serving Gains

Disaggregation fails under two direct physical tests:

1. **Tiny prompts:** Suppose every prompt has 64 word pieces or fewer, so prefill finishes in under a millisecond. Splitting pools then adds network delay without cutting user wait time.
2. **Slow cluster cables:** Suppose cross-node KV transfer runs over slow Ethernet and takes longer than recomputing prefill locally. Disaggregation then increases latency instead of cutting it.

## Pinned Source Hashes and Fixed-Link Models Gate Every Serving Claim

- **Pinned Source:** `research/deep-surveys/disaggregated-inference-and-kv-serving.md`
- **Pinned Source SHA-256:** `f1d559bb632b6f1dc686794fdc24d5ba59373349edc0b52ff9da35e14d8a8ea6`
- **Verification Lab:** `labs/lab06_disaggregated_inference_and_kv_serving.py`
- **What the source does not prove:** `lab06` uses fixed bandwidth and latency inputs rather than a live cluster trace. The `sglang#21061` numbers reflect one March 2026 stress test.
- **Governance Status:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. These gates stay closed until human review and external SLA tests complete.
