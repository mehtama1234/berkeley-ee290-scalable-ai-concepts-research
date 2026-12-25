# Unified Course Topics and Three-Lens Frontier Survey

> **Course:** UC Berkeley EE 290 / 194 — *Scalable AI: Bridging Theory, Understanding, and Practice* (Fall 2026, Prof. Anant Sahai & Prof. Jiantao Jiao).  
> **Primary Course URL:** https://scalable-ai.eecs.berkeley.edu/F2026/.  
> **Pinned Local Corpus:** 17 course PDFs under `raw-material/auto-ingested/` (`index.json`) plus 8 primary frontier dossiers under `raw-material/frontier-sources/` (`index.json`).  
> **Standard:** Three-lens triangulation (`Academia`, `Industrial Lab`, `Industry Production Reality`, and `Gap Diagnosis`) anchored to the six physical limits.  
> **Governance Notice:** `claims_allowed: false` | `production_authorized: false`. All draft synthesis awaits human Meaning Review before external claims or production deployment.

---

## Eight Course Pillars Mapped to Sources and Physical Limits

| # | Wave | Theme Slug | Course Lectures | Primary Frontier Sources | Fundamental Limit |
|---|---|---|---|---|---|
| 1 | Wave 1 | `roofline-io-and-kernel-tiling` | L2, L3, L6 | `01-sonicmoe-io-tile-roofline.md` | `waiting_or_movement` |
| 2 | Wave 1 | `moe-latent-kv-and-sparse-long-context` | L4, L6 | `02-deepseek-v3-mla-moe-fp8.md` | `boundary_constraint` |
| 3 | Wave 1 | `multi-dimensional-parallelism-and-communication` | L5, L7, L11 | `02-deepseek-v3-mla-moe-fp8.md` | `waiting_or_movement` |
| 4 | Wave 1 | `pretraining-data-scaling-and-matrix-optimizers` | L8, L9, L10 | `03-beyond-chinchilla-t2-scaling.md`, `04-mars-muon-optimizers.md` | `sample_support` |
| 5 | Wave 2 | `posttraining-rlvr-and-reasoning-inference` | L13, L14, L15–L17 | `05-nemotron-nemo-rl-posttraining.md` | `feedback_or_delay` |
| 6 | Wave 2 | `disaggregated-inference-and-kv-serving` | L18–L20 | `06-dynamo-vllm-sglang-inference.md` | `waiting_or_movement` |
| 7 | Wave 2 | `context-engineering-and-harness-design` | L22, L23 | `07-context-engineering-harness-design.md` | `feedback_or_delay` |
| 8 | Wave 2 | `deployment-guardrails-and-open-weight-safety` | L24, L25 | `08-guardrails-garak-open-weight-safety.md` | `incentive_or_proxy_gap` |

---

## Keeping Math Units Fed Through Fast On-Chip Memory

- **Theme Slug:** `roofline-io-and-kernel-tiling`
- **Subthemes:** Math-to-byte balance (`arithmetic intensity`), main-memory (`HBM`) speed ceilings, `Triton` block scheduling, utilization profiling (`MFU`), scratchpad blocking (`FlashAttention`), and overlap plus block rounding (`SonicMoE`).
- **Course Anchor:** `raw-material/auto-ingested/lecture2.txt`, `lecture3.txt`, and `lecture6.txt`. At length $L=32{,}768$ in `BF16`, one attention head's score table takes **2 GiB** in main memory (`HBM`).
- **Academia Signal:** Memory-aware exact algorithms (`FlashAttention`, `SonicMoE` — Guo, Mishra, Cheng, Stoica, Tri Dao, ICLR 2026) prove that raw operation counts fail when memory traffic dominates. Recomputing small blocks inside fast on-chip scratchpad memory (`SRAM`) beats saving large intermediate tables to main memory.
- **Industrial Lab Signal:** `SonicMoE` cuts sparse-expert activation memory by **45%** and lifts Hopper `BF16` throughput **1.86×** over `ScatterMoE`. That hits **213B** units/day on 64 H100s vs. **225B** on 96 H100s. It beats `DeepGEMM` by **25%** forward and **15%** backward on Blackwell, plus adds **1.16×** speedup from block-aligned rounding.
- **Industry Production Signal:** Teams chase peak hardware math ratings yet run at **20–35%** real utilization (`MFU`). Unfused operations, small-batch padding waste, and scattered memory layouts leave math units idle waiting on main memory.
- **Gap Diagnosis:** Hardware marketing highlights peak math speed, yet real runtime obeys the byte-transfer balance point (`ridge point`). Without scratchpad blocking and tile alignment, cutting math counts yields zero wall-clock speedup.
- **Fundamental Limit:** `waiting_or_movement`

---

## Shrinking Stored Context and Active Weights for Long Inputs

- **Theme Slug:** `moe-latent-kv-and-sparse-long-context`
- **Subthemes:** Sparse expert routing (`MoE`) and load balance, bias-nudged balancing, compressed context storage (`MLA`), recurrent-attention hybrids (`Mamba-Transformer`), and length extension (`YaRN`).
- **Course Anchor:** `raw-material/auto-ingested/lecture4.txt` and `lecture6.txt`.
- **Academia Signal:** Dense full attention hits an unavoidable quadratic math cost ($O(L^2)$) and linear per-word memory wall ($O(L)$). Long inputs therefore require low-rank context compression, sparse routing, or recurrent state hybrids to fit fixed chip memory.
- **Industrial Lab Signal:** DeepSeek-V3 combines compressed context (`MLA`), sparse experts (`DeepSeekMoE`), and bias-nudged balancing that avoids penalty-loss quality drops. NVIDIA Nemotron 3 Nano pairs recurrent-attention hybrid layers with sparse experts (**30B** total, **~3B** active, up to **256K** context).
- **Industry Production Signal:** Sparse expert models cut per-word math, yet all expert weights must still reside in chip memory. Small serving batches therefore hit a sharp wall between low active math and heavy weight memory plus cross-chip routing delay.
- **Gap Diagnosis:** Sparse weights cut arithmetic per word, not total memory footprint. Unless saved context and expert weights shrink together or share across large batches, serving stays memory-capacity bound.
- **Fundamental Limit:** `boundary_constraint`

---

## Splitting Training Work Across Many Chips Without Network Stalls

- **Theme Slug:** `multi-dimensional-parallelism-and-communication`
- **Subthemes:** Training memory layout (weights, gradients, optimizer state, activations) and data copies (`DP`). Also state sharding (`ZeRO`/`FSDP`), layer splits (`TP`), pipelines (`PP`), expert routing (`EP`), and fault recovery.
- **Course Anchor:** `raw-material/auto-ingested/lecture5.txt` (117 pages), `lecture7.txt` (`NeMo AutoModel`), and `lecture11.txt` (large-scale pre-training clusters).
- **Academia Signal:** First-order network models show every split trades local memory for specific group transfers (`AllReduce`, `AllGather`, `ReduceScatter`, point-to-point activations, `AllToAll`). Transfer delay depends strictly on fast intra-server links (`NVLink`) versus slower cross-server InfiniBand.
- **Industrial Lab Signal:** DeepSeek-V3 trains **1T** text units in **180K H800 chip-hours** (**3.7 days** on 2,048 H800s; **2.788M** total chip-hours). It hides network delay behind 8-bit (`FP8`) math and tuned pipeline schedules, while `NeMo AutoModel` unifies PyTorch splits and custom kernels.
- **Industry Production Signal:** Multi-server runs stall when layer splits cross slow network cables or when pipeline stages run unevenly. Slow straggler chips and silent hardware faults also freeze synchronous group barriers across thousands of accelerators.
- **Gap Diagnosis:** Textbooks model network traffic as a clean bandwidth average. Real multi-server fleets lose throughput to tail stragglers, synchronous barriers, and checkpoint restart pauses.
- **Fundamental Limit:** `waiting_or_movement`

---

## Choosing Model Size, Clean Data, and Matrix Updates for Lifetime Cost

- **Theme Slug:** `pretraining-data-scaling-and-matrix-optimizers`
- **Subthemes:** Causal text prediction, subword splitting, and cleaning across **4–40T** units. Also repetition decay, inference-aware and test-time ($T^2$) overtraining, and matrix updates (`AdamW` vs. `Muon` / `MARS-M`).
- **Course Anchor:** `raw-material/auto-ingested/lecture8.txt`, `lecture9.txt`, and `lecture10.txt`.
- **Academia Signal:** Training-only scaling (`Chinchilla`, $D \approx 20N$) ignores serving cost. Sardana et al. (2024/2025) and $T^2$ Scaling Laws (Apr 2026) prove that smaller overtrained models win under heavy serving or repeated `pass@k` sampling. `MARS-M` (Oct 2025) also proves faster convergence by pairing variance reduction with matrix preconditioning (`Muon`).
- **Industrial Lab Signal:** Frontier labs routinely overtrain **10×–100×** past training-only ratios using **4–40T** cleaned text units and mid-training annealing. Labs also test matrix-orthogonalized optimizers (`Muon`) while checking whether gains survive fair baseline tuning.
- **Industry Production Signal:** Raw web crawls hold heavy duplication and boilerplate text, so repeating low-diversity data gives fading gains. Switching optimizer families between pre-training and full fine-tuning also increases forgetting (`arXiv:2605.06654`).
- **Gap Diagnosis:** Training-only scaling curves ignore both lifetime serving volume and finite clean data supply. Once unique clean text runs out, extra compute stalls unless better filtering or verified synthetic data adds real signal.
- **Fundamental Limit:** `sample_support`

---

## Turning Delayed Reasoning Checks Into High-Speed Generation Pipelines

- **Theme Slug:** `posttraining-rlvr-and-reasoning-inference`
- **Subthemes:** Chat formatting (`SFT`), rejection sampling, preference tuning (`DPO`/`RLHF`), verifiable-reward training (`RLVR`/`GRPO`), generation-heavy training loops, and `NeMo RL` plus `NeMo Gym`.
- **Course Anchor:** `raw-material/auto-ingested/lecture13.txt` and `lecture14.txt` ("How reasoning RL is run today, why it is an inference problem, and what it changes in the model").
- **Academia Signal:** Deterministic checkers replace noisy human preference scores in math, code, and unit-tested tasks. Yet learning speed stays gated by generating long reasoning chains and passing delayed end-of-chain feedback backward.
- **Industrial Lab Signal:** DeepSeek-V3.2 reports post-training compute now exceeds **10%** of pre-training cost. NVIDIA Nemotron 3 Nano uses `NeMo RL` and `NeMo Gym` (`GRPO`/`MPO`) to raise OSWorld GUI task accuracy from **11.1** to **47.4**.
- **Industry Production Signal:** In reasoning reinforcement loops, **70–90%** of wall-clock time goes to generating candidate answers rather than weight updates. Long-tail candidate chains leave other chips idle waiting for the slowest sample in a batch.
- **Gap Diagnosis:** Teams often treat post-training as a pure learning-algorithm choice. At scale, its true bottlenecks are serving speed, straggler tail latency, and checker coverage outside strictly verifiable tasks.
- **Fundamental Limit:** `feedback_or_delay`

---

## Separating Prompt Reading From Reply Generation During Live Serving

- **Theme Slug:** `disaggregated-inference-and-kv-serving`
- **Subthemes:** Prompt-reading (`prefill`) vs. reply-generation (`decode`) mismatch, paged memory (`PagedAttention`), and prefix trees (`RadixAttention`). Also continuous batching, `NVIDIA Dynamo` direct transfers (`RDMA`), and host-CPU routing limits.
- **Course Anchor:** `raw-material/auto-ingested/syllabus-f2026.txt` (Part 4: L18–L20 — `Dynamo`, `TRT-LLM`, `vLLM`, `SGLang`).
- **Academia Signal:** Sharing one accelerator pool for prompt reading and reply generation forces direct interference. Long prompts stall per-word wait times (`ITL`) for active replies, while single-word replies underuse math units.
- **Industrial Lab Signal:** `NVIDIA Dynamo 1.0` (GA GTC 2026) places prompt reading and reply generation on separate pools linked by direct memory transfers (`RDMA`). `vLLM` virtualizes context blocks (`PagedAttention`), while `SGLang` reuses shared prompt prefixes with a radix tree (`RadixAttention`).
- **Industry Production Signal:** High-concurrency runs expose host-server limits. In March 2026 (`sglang#21061`), `SGLang` capped at **150 req/s** (**127%** single-core Python lock CPU). `vLLM` reached **363.76 req/s** (**251%** CPU), proving host routers can starve multi-H100 pools.
- **Gap Diagnosis:** Serving teams focus heavily on accelerator kernels. Yet live latency violations (`TTFT` and `ITL`) often come from prompt-reply interference, fragmented context memory, or single-threaded host scheduling.
- **Fundamental Limit:** `waiting_or_movement`

---

## Compacting Working Memory and Checking Every Step in Long Agent Runs

- **Theme Slug:** `context-engineering-and-harness-design`
- **Subthemes:** Long-context coherence decay, prompt/retrieval/memory budgets, generator-checker loops, deterministic execution sandboxes, and cost per completed task.
- **Course Anchor:** `raw-material/auto-ingested/syllabus-f2026.txt` (Part 5: L22 Context Engineering, L23 Harness Design).
- **Academia Signal:** Attention dilution and compounding step errors ($p^T$ survival over $T$ unchecked steps) cause open-loop multi-step runs to fail exponentially. Long workflows degrade unless intermediate state is compacted and checked externally.
- **Industrial Lab Signal:** Anthropic's March 2026 long-running harness research and LangChain's deep-agent studies show that structured wrappers sustain multi-hour task completion without changing model weights. Key controls include state compaction, explicit verification gates, and bounded tool retries.
- **Industry Production Signal:** Adding a step checker raises per-step latency and API spend slightly. Yet it stops runaway loops from wasting tens of thousands of units on broken state. Task-specific harnesses consistently beat generic prompts on total cost per successful task.
- **Gap Diagnosis:** Teams keep stuffing raw logs into **256K+** context windows assuming length creates reliability. Unfiltered noise lowers signal quality, and unchecked steps multiply small mistakes.
- **Fundamental Limit:** `feedback_or_delay`

---

## Layering Runtime Defenses Around Hosted Apps and Open Weights

- **Theme Slug:** `deployment-guardrails-and-open-weight-safety`
- **Subthemes:** Automated offensive scanning (`NVIDIA Garak`), runtime policy checks (`NeMo Guardrails`), fine-tuning removal of open-weight refusal, and tamper-resistant training (`TAR`) durability tradeoffs.
- **Course Anchor:** `raw-material/auto-ingested/syllabus-f2026.txt` (Part 5: L24 Deployment Guardrails, L25 Open-Weight Safety).
- **Academia Signal:** Standard refusal training (`RLHF`/`DPO`) is a shallow behavioral layer that a few fine-tuning steps erase. Tamper-resistant training (`TAR`, Tamirisa et al., ICLR 2025) resists **26** fine-tuning adversaries at a **10.6%** benign accuracy drop. Yet 2026 studies (`arXiv:2605.26526`, `TamperBench`) still find adaptive bypasses.
- **Industrial Lab Signal:** NVIDIA ships `Garak` (`v0.17.1`, **50+** probe modules) for automated red-team testing of prompt injection, encoding tricks, and data leaks. Teams pair it with `NeMo Guardrails` for live input and output policy checks.
- **Industry Production Signal:** Many organizations treat model refusal training as a complete security boundary. They skip scanning the wider app stack, including system prompts, retrieval (`RAG`) documents, tool permissions, and outbound checks.
- **Gap Diagnosis:** Safety teams optimize an easy benchmark proxy (static refusal scores). Real attackers target the live system boundary through weight tampering, indirect retrieval injection, and encoding tricks.
- **Fundamental Limit:** `incentive_or_proxy_gap`
