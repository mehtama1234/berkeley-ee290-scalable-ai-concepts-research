# Frontier Source 06: Disaggregated Serving (NVIDIA Dynamo) & Engine Tradeoffs (vLLM vs SGLang)

- **Primary URLs:**
  - NVIDIA Dynamo Disaggregated Serving Docs: https://docs.nvidia.com/dynamo/v-0-7-1/design-docs/disaggregated-serving
  - NVIDIA Dynamo Blog: https://developer.nvidia.com/blog/introducing-nvidia-dynamo-a-low-latency-distributed-inference-framework-for-scaling-reasoning-ai-models/ (Mar 2025 / GA GTC 2026)
  - High-Concurrency SGLang vs vLLM Benchmark Issue: https://github.com/sgl-project/sglang/issues/21061 (Mar 2026)
  - Course Link: L18–L20 (High-Performance Inference Engines: Dynamo, TRT-LLM, vLLM, SGLang).
- **Inspection Scope:** `selected_sections_read` (verified NVIDIA design docs and GitHub benchmark issue)

## Verified Claims & Numbers
1. **Prefill vs. Decode Hardware Mismatch:** Prefill is **compute-bound** (high arithmetic intensity over all prompt tokens in parallel) and prefers smaller Tensor Parallelism (TP), whereas decode is **memory-bandwidth-bound** (loading model weights + KV cache per single output token) and benefits from larger TP or larger batch sizes.
2. **Disaggregated Execution (NVIDIA Dynamo):** Splits inference into dedicated prefill workers and decode workers with **RDMA KV-cache transfer** between pools. This prevents long-context prefill bursts from stalling inter-token latency (ITL) of ongoing decode streams and enables independent autoscaling.
3. **Engine Mechanisms & Real Production Bottlenecks:** vLLM centers on **PagedAttention** (virtualized KV blocks), while SGLang centers on **RadixAttention** (radix-tree prefix KV reuse). In a March 2026 high-concurrency stress benchmark (`sglang#21061`), vLLM completed **16,369 requests** (**363.76 req/s**, **0.414s** avg latency, **251.12%** host CPU across ~2.5 cores), whereas SGLang completed **6,750 requests** (**150.00 req/s**, **1.013s** avg latency) because its Python router hit a **127.09% single-core host CPU / GIL bottleneck**—proving that host-side orchestration can starve GPUs even when GPU kernels are fast.
