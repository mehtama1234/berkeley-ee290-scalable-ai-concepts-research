# Why One Long Prompt Freezes Every Active Chat — and How Splitting Reading From Writing Ends the Stall

- **Pinned Source:** `research/deep-surveys/disaggregated-inference-and-kv-serving.md`
- **Pinned Source SHA-256:** `aef21ec7cd3b83e2a3f777d03356fef833972ec289155f8e99b786e67d75d1f5`
- **Verification Lab:** `labs/lab06_disaggregated_inference_and_kv_serving.py`
- **Plane:** Plane 4 — Split Serving & Multi-Core Routing
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Sharing One Chip Between Long Prompts and Live Replies Freezes Every Active User

Why does one person pasting a long document freeze live replies for everyone else on the same AI server?

Answering a request has two opposite hardware phases. First, the chip reads the entire prompt at once in a heavy burst of math.

Second, the chip writes the reply one word piece at a time. That writing phase spends most of its time loading stored model numbers and saved word notes from chip memory.

When both jobs share the same chips, every new long prompt interrupts active reply streams. Every typing user pauses while the chip finishes reading that long prompt.

Meanwhile, even fast AI chips can sit starved if a single-core host router falls behind while sorting incoming requests.

## Everyday Words to Formal Engineering Names

| Everyday Words | Formal Engineering Name | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Reading a full prompt | Prefill | Processing all input word pieces together in parallel; limited by chip math speed (compute-bound). |
| Writing a reply word by word | Decode | Generating one output word piece per step per user; limited by chip memory speed (memory-bandwidth-bound). |
| Saved word notes | Key-Value (KV) cache | Per-word summary numbers kept in chip memory (HBM) so the model avoids re-reading earlier text. |
| Wait before the first word | Time-to-First-Token (TTFT) | Milliseconds from request arrival until the user sees the first reply word piece. |
| Wait between reply words | Inter-Token Latency (ITL / TPOT) | Milliseconds between consecutive reply word pieces while an answer streams live. |
| Separate read and write pools | Disaggregated serving | Running prompt reading on dedicated reader chips and reply writing on dedicated writer chips over fast links. |
| Fast direct network link | Remote Direct Memory Access (RDMA) | High-speed server-to-server link (such as 400 Gbps) that copies saved word notes without host processor stalls. |

## Five Whys Tracing Sudden Typing Pauses and Starved Chips Back to Waiting and Movement

1. **Why do active users see sudden typing pauses whenever someone sends a long prompt?**
   Shared-pool serving runs prompt reading and reply writing on the same chips, so long reading bursts interrupt live reply steps.
2. **Why can one chip layout not run both prompt reading and reply writing at peak speed together?**
   Prompt reading needs heavy math with lighter chip splitting (Tensor Parallelism). Reply writing needs fast memory loading across larger user groups and wider splitting.
3. **Why does moving prompt reading and reply writing onto separate servers still risk delays?**
   The reading pool must copy all saved word notes across the network to the writing pool before live replies can start.
4. **Why can a fast cluster of AI chips still lose most of its capacity under heavy traffic?**
   The host server processor routes and schedules every request. A single-core Python lock (Global Interpreter Lock) maxes out before the AI chips fill up.
5. **Why is this a physical wall? (Fundamental Limit: `waiting_or_movement`)**
   Shared reply writing waits behind reading bursts, and slow cables stall copied word notes. Fast AI chips also sit empty whenever a single-core host router jams scheduling.

## Fast Links Keep Split Pools Smooth While Multi-Core Routing Stops Control-Loop Bottlenecks

Pinned evidence in `research/deep-surveys/disaggregated-inference-and-kv-serving.md` and `labs/lab06_disaggregated_inference_and_kv_serving.py` measures four serving mechanisms:

- **Separate read and write pools (NVIDIA Dynamo 1.0, GTC 2026):** Moves prompt reading and reply writing onto separate servers over fast direct cables. In `lab06`, normal typing wait is **18.0 ms** per word piece, while reading a 16,384-piece prompt takes **320.0 ms**. Splitting the pools removes head-of-line queueing stalls, holding slowest 1% typing wait (p99) at **18.0 ms** instead of **338.0 ms**.
- **Network link breakeven (`lab06`):** Saved word notes for a 16,384-piece prompt (60 layers, grouped attention, 16-bit) take **4.03 GB**. Over a 400 Gbps direct link (50 GB/s), copying takes **80.5 ms**, beating the **320.0 ms** read cost. Over a slow 10 Gbps office-style link (1.25 GB/s), copying takes **3,221.2 ms**, which breaks split serving.
- **Memory paging and shared-prefix reuse:** vLLM's PagedAttention stores saved word notes in fixed-size blocks to stop wasted memory gaps. SGLang's RadixAttention organizes those blocks in a prefix tree so shared instructions and multi-turn chats reuse earlier reading work.
- **Multi-core host routing (`sglang#21061`, March 2026):** Under heavy traffic, vLLM finished **16,369 requests** at **363.76 req/s** (**0.414 s** average wait). It used about 2.5 host cores (**251.12%** load). SGLang finished **6,750 requests** at **150.00 req/s** (**1.013 s** average wait) after hitting a **127.09%** single-core lock ceiling. In `lab06`, that single-core ceiling starves downstream chips well below their 400 req/s capacity, while multi-core routing removes host-side blocking.

| Serving Design | Measured Result (Source / `lab06`) | Concrete Tradeoff or Failure Mode |
| :--- | :--- | :--- |
| Shared read + write pool | **338.0 ms** slowest typing wait when a 16K prompt interrupts (`lab06`). | Zero network copying, but long prompts freeze every live reply. |
| Split pools over fast 400 Gbps link | **18.0 ms** slowest wait (no head-of-line stall); **80.5 ms** note copy (`lab06`). | Needs fast direct network cables and balanced read/write pool sizes. |
| Split pools over slow 10 Gbps link | **3,221.2 ms** note copy for 4.03 GB of saved word notes (`lab06`). | Slower than re-reading the prompt locally (320 ms); fails breakeven. |
| Single-core host router | **150.00 req/s** (`sglang#21061`); starves downstream AI chips (`lab06`). | Single-core host lock blocks dispatch; multi-core routing feeds chips directly. |

## When Tiny Prompts or Slow Cables Break Split-Pool Serving Gains

Split-pool serving fails under two direct physical tests:

1. **Tiny prompts:** Suppose every prompt has 64 word pieces or fewer, so reading finishes in under one millisecond. Splitting pools then adds network delay without cutting user wait time.
2. **Slow server cables:** Suppose copying saved word notes across servers takes longer than re-reading the prompt locally. Split serving then increases wait time instead of cutting it.

## Evidence Boundaries and Review Gates

- **Pinned Source:** `research/deep-surveys/disaggregated-inference-and-kv-serving.md`
- **Pinned Source SHA-256:** `aef21ec7cd3b83e2a3f777d03356fef833972ec289155f8e99b786e67d75d1f5`
- **Verification Lab:** `labs/lab06_disaggregated_inference_and_kv_serving.py`
- **What the source does not prove:** `lab06` uses fixed link speeds and wait inputs rather than a live cluster trace. The `sglang#21061` numbers reflect one March 2026 stress test.
- **Governance Status:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. These gates stay closed until human review and external service-level tests complete.
