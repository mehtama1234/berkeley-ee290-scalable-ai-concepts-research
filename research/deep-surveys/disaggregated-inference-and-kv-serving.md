# Separating Prompt Reading From Reply Writing Eliminates Latency Spikes Over Fast RDMA

- **Theme Slug:** `disaggregated-inference-and-key-value-serving`
- **Fundamental Limit:** `waiting_or_movement`
- **Pinned Local Sources:**
  - `raw-material/auto-ingested/syllabus-f2026.txt` (UC Berkeley EE 290/194 Fall 2026, Part 4: L18–L20 — *High-Performance Inference Frameworks: Dynamo, TRT-LLM, vLLM, and SGLang*)
  - `raw-material/auto-ingested/lecture2.txt` (L2: *Roofline thinking and training vs. serving word economics*)
  - `raw-material/frontier-sources/06-dynamo-vllm-sglang-inference.md` (NVIDIA Dynamo 1.0 GA GTC 2026; vLLM PagedAttention vs. SGLang RadixAttention high-concurrency benchmark `sglang#21061`)
- **review_status:** `draft_awaiting_meaning_review`
- **claims_allowed:** `false`

**Why do prompt reading and one-word reply writing fight when colocated on one chip, and when does separating them onto dedicated pools break down over slow networks or single-threaded host routers?**

## 1. First-Principles Derivation: Why Prefill and Decode Clash on One GPU
LLM inference consists of two physically opposite workloads (`06-dynamo-vllm-sglang-inference.md`):
1. **Prefill (Prompt Processing):** Processes all $L_{\text{in}}$ prompt words in parallel. Large matrix-matrix multiplies push arithmetic intensity above the GPU ridge point (**compute-bound**). Prefill governs **Time-to-First-Word (TTFT)** and prefers smaller layer-width splitting (TP) to minimize communication overhead.
2. **Decode (Word Generation):** Generates one output word per step per active request. Each step reads the entire model weights + accumulated key-value cache from off-chip main memory for just $B$ words (**memory-bandwidth-bound**). Decode governs **Inter-Word Latency (ITL)** and benefits from larger batch sizes $B$ and larger TP (pooling off-chip main memory bandwidth across GPUs).

When prefill and decode are **colocated** on the same GPU pool, every incoming long-context prompt preempts or piggybacks on active decode iterations, causing severe ITL latency spikes (head-of-line blocking) while decode steps leave matrix-multiply units underutilized.

## 2. Disaggregation, key-value Paging & Prefix Trees
- **Disaggregated Serving (NVIDIA Dynamo 1.0):** Splits the serving cluster into dedicated **prefill workers** and **decode workers**, transferring computed key-value caches across pools over high-speed **RDMA** (`06-dynamo-vllm-sglang-inference.md`). Each pool scales independently with its own optimal TP degree, eliminating prefill-induced decode stalls as long as RDMA key-value-transfer time is smaller than the stall it avoids.
- **PagedAttention (vLLM):** Virtualizes key-value caches into fixed-size non-contiguous memory blocks, eliminating contiguous pre-allocation fragmentation so more concurrent decode requests fit in VRAM.
- **RadixAttention (SGLang):** Organizes cached key-value blocks in a radix prefix tree so multi-turn chats, shared system prompts, and agentic tree-of-thought branches reuse already-prefilled key-value prefixes without recomputation.

## 3. Three-Lens Frontier Triangulation
- **Academia:** DistServe and subsequent disaggregated serving formulations proved that colocated continuous batching cannot simultaneously satisfy tight TTFT and ITL SLOs under mixed prompt/output lengths without over-provisioning GPUs.
- **Industrial Lab:** By 2026, nearly every major serving stack—NVIDIA Dynamo 1.0 (GA at GTC 2026), TensorRT-LLM, vLLM, and SGLang—supports prefill-decode disaggregation, key-value-aware routing, and prefix caching.
- **Industry Production Reality:** Real-world clusters frequently fail outside the GPU device routine. In a March 2026 high-concurrency stress test (`sglang#21061`, `06-dynamo-vllm-sglang-inference.md`), vLLM completed **16,369 requests** (**363.76 req/s**, **0.414s** avg latency, **251.12%** host CPU across ~2.5 cores), while SGLang completed **6,750 requests** (**150.00 req/s**, **1.013s** avg latency) because its Python router hit a **127.09% single-core host CPU / GIL bottleneck**—starving the GPU from the host control plane.
- **Gap Diagnosis:** Teams benchmark single-request words/sec or peak offline throughput, overlooking that production serving SLOs are broken by prefill-decode interference, key-value-cache transfer latency over slow networks, or single-threaded host-CPU scheduling under high concurrency.

## 4. Disproof & Verification Criteria
- **Falsification Test:** If prompt lengths are uniformly tiny ($L_{\text{in}} \le 64$ words) so prefill finishes in sub-millisecond time—or if cross-node key-value transfer runs over slow Ethernet where RDMA transfer takes longer than recomputing prefill—disaggregation adds network overhead without improving TTFT or ITL.
- **Verification Lab Anchor:** `labs/lab06_disaggregated_inference_and_kv_serving.py` compares colocated vs. disaggregated TTFT and p99 ITL under mixed short/long prompts, models RDMA vs. slow-network key-value transfer breakeven, and simulates host-CPU router saturation capping GPU throughput.
