# UC Berkeley Scalable AI (EE 290 / 194, Fall 2026) — Unified Themes, Subthemes & 3-Lens Frontier Survey

> **Course:** UC Berkeley EE 290 / 194 — *Scalable AI: Bridging Theory, Understanding, and Practice* (Fall 2026, Prof. Anant Sahai & Prof. Jiantao Jiao)  
> **Primary Course URL:** https://scalable-ai.eecs.berkeley.edu/F2026/  
> **Pinned Local Corpus:** 17 course PDFs extracted under `raw-material/auto-ingested/` (`index.json`) + 8 frontier primary-source dossiers under `raw-material/frontier-sources/` (`index.json`).  
> **Standard:** 3-Lens Triangulation (`Academia` · `Industrial Lab` · `Industry Production Reality` · `Gap Diagnosis`) + 6 Fundamental Limits.

---

## Course Lifecycle Map & 8 Canonical Thematic Pillars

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

## Theme 1: Roofline, FlashAttention & SonicMoE Kernel Tiling (`roofline-io-and-kernel-tiling`)
- **Subthemes:** Arithmetic intensity, HBM bandwidth ceilings vs. Tensor Core FLOP/s, Triton block/warp launch hierarchy, MFU profiling, FlashAttention SRAM tiling, SonicMoE IO overlap & tile-aware token rounding.
- **Course Anchor:** `raw-material/auto-ingested/lecture2.txt`, `lecture3.txt`, `lecture6.txt` (e.g., at $L=32{,}768$, a single BF16 attention score matrix takes 2 GiB in HBM).
- **Academia Signal:** IO-aware exact algorithms (FlashAttention, SonicMoE — Guo, Mishra, Cheng, Stoica, Tri Dao, ICLR 2026) prove that asymptotic FLOP counts fail to predict runtime when HBM traffic dominates; recomputing small tiles inside SRAM beats materializing intermediate tensors.
- **Industrial Lab Signal:** SonicMoE cuts MoE activation memory by 45%, lifts Hopper BF16 throughput by 1.86x over ScatterMoE (213B tokens/day on 64 H100s vs. 225B on 96 H100s), beats DeepGEMM by 25% fwd / 15% bwd on Blackwell, and adds 1.16x speedup via tile-aware token rounding.
- **Industry Production Signal:** Teams chase peak GPU FLOP specs while running at 20–35% MFU because un-fused ops, small-batch Grouped GEMM padding, and non-contiguous memory layouts leave Tensor Cores idle waiting on HBM.
- **Gap Diagnosis:** Hardware marketing emphasizes peak TFLOP/s, yet real training and serving speed is governed by the byte-transfer ridge point; without IO-aware tiling and alignment to hardware tile sizes, FLOP reductions yield zero wall-clock gain.
- **Fundamental Limit:** `waiting_or_movement`

---

## Theme 2: MoE, Multi-Head Latent KV & Sparse Long-Context Architectures (`moe-latent-kv-and-sparse-long-context`)
- **Subthemes:** Sparse Mixture-of-Experts routing & load balancing, auxiliary-loss-free balancing, Multi-Head Latent Attention (MLA) KV compression, hybrid Mamba-Transformer state compression, YaRN context extension.
- **Course Anchor:** `raw-material/auto-ingested/lecture4.txt`, `lecture6.txt`.
- **Academia Signal:** Dense full attention faces an unavoidable $O(L^2)$ compute and $O(L)$ per-token KV memory wall, forcing architectural compression (low-rank KV projections, sparse routing, or recurrent state-space hybrids) to fit long contexts within fixed HBM capacity.
- **Industrial Lab Signal:** DeepSeek-V3 pairs MLA + DeepSeekMoE + auxiliary-loss-free load balancing (avoiding quality loss from auxiliary balancing penalties); NVIDIA Nemotron 3 Nano pairs Mamba-Transformer hybrid layers with MoE (30B total / ~3B active, up to 256K context).
- **Industry Production Signal:** Sparse MoE models slash per-token FLOPs but still require holding all expert weights in GPU memory, creating a sharp tension between low active compute and high memory-capacity / all-to-all routing overhead at small serving batch sizes.
- **Gap Diagnosis:** Parameter sparsity reduces arithmetic per token, not total memory footprint; unless KV cache and expert weights are jointly compressed or batched across enough requests, serving remains memory-capacity bound.
- **Fundamental Limit:** `boundary_constraint`

---

## Theme 3: Multi-Dimensional Parallelism (DP/FSDP/TP/PP/EP) & Interconnect Economics (`multi-dimensional-parallelism-and-communication`)
- **Subthemes:** Anatomy of GPU training memory (weights, gradients, optimizer states, activations), Data Parallelism, ZeRO/FSDP, Tensor Parallelism, Pipeline Parallelism bubbles, Expert Parallelism all-to-all, AI/HPC cluster fault tolerance.
- **Course Anchor:** `raw-material/auto-ingested/lecture5.txt` (117 pages), `lecture7.txt` (NeMo AutoModel), `lecture11.txt` (AI/HPC pre-training clusters).
- **Academia Signal:** First-order communication models show every parallelism axis trades memory capacity for specific collective traffic (AllReduce, AllGather/ReduceScatter, P2P activations, AllToAll) whose overhead is bounded by intra-node NVLink vs. inter-node InfiniBand bandwidth.
- **Industrial Lab Signal:** DeepSeek-V3 trains 1T tokens in 180K H800 GPU-hours (3.7 days on 2,048 H800s; 2.788M GPU-hours total) by overlapping communication with FP8 compute and careful pipeline scheduling; NeMo AutoModel exposes unified PyTorch parallelism + custom kernel paths.
- **Industry Production Signal:** Scaling across nodes fails when Tensor Parallelism crosses slow inter-node links, when pipeline stages are unbalanced, or when straggler GPUs and silent hardware faults stall synchronous AllReduce collectives across thousands of accelerators.
- **Gap Diagnosis:** Parallelism textbooks treat communication as a clean bandwidth term, whereas real multi-node fleets lose efficiency to tail stragglers, collective synchronization barriers, and checkpoint recovery overhead.
- **Fundamental Limit:** `waiting_or_movement`

---

## Theme 4: Pre-Training Data Mixtures, Inference-Aware Scaling & Matrix Optimizers (`pretraining-data-scaling-and-matrix-optimizers`)
- **Subthemes:** Causal language modeling & tokenization, web/code/math data curation & deduplication (4–40T tokens), repetition decay, Chinchilla vs. inference-aware and test-time ($T^2$) overtraining, AdamW vs. Muon & MARS/MARS-M.
- **Course Anchor:** `raw-material/auto-ingested/lecture8.txt`, `lecture9.txt`, `lecture10.txt`.
- **Academia Signal:** Chinchilla ($D \approx 20N$) minimizes *training-only* FLOPs, but Sardana et al. (2024/2025) and $T^2$ Scaling Laws (Apr 2026) prove that under high serving demand or repeated test-time sampling (`pass@k`), smaller aggressively overtrained models strictly dominate; MARS-M (Oct 2025) proves faster stationary-point convergence by combining variance reduction with matrix preconditioning (Muon).
- **Industrial Lab Signal:** Frontier labs routinely overtrain 10x–100x past Chinchilla (e.g., 4–40T curated tokens with multi-stage mid-training annealing) and adopt matrix-orthogonalized optimizers like Muon while carefully auditing whether optimizer claims hold when tuned fairly.
- **Industry Production Signal:** Raw web crawls are flooded with duplicates and low-signal boilerplate; repeating low-diversity tokens yields diminishing returns, while switching optimizers between pre-training and full fine-tuning increases forgetting (`arXiv:2605.06654`).
- **Gap Diagnosis:** Training-only scaling laws ignore both serving amortization and finite high-quality token supply; once unique clean tokens run dry, extra compute hits a data-support ceiling unless better curation or synthetic verification supplies genuine new signal.
- **Fundamental Limit:** `sample_support`

---

## Theme 5: Post-Training Data, RLVR & Why Reasoning RL Is an Inference Problem (`posttraining-rlvr-and-reasoning-inference`)
- **Subthemes:** SFT chat templating & tool formatting, synthetic data & rejection sampling, preference tuning (DPO/RLHF), RL with Verifiable Rewards (RLVR / GRPO), rollout-dominated RL compute, NeMo RL + NeMo Gym.
- **Course Anchor:** `raw-material/auto-ingested/lecture13.txt`, `lecture14.txt` ("How reasoning RL is run today, why it is an inference problem, and what it changes in the model").
- **Academia Signal:** Verifiable rewards replace noisy human preference proxies with deterministic checkers (math, code, unit tests), but policy improvement is gated by the sample efficiency and latency of generating long chain-of-thought rollouts and propagating delayed end-of-trajectory credit.
- **Industrial Lab Signal:** DeepSeek-V3.2 notes post-training compute now exceeds 10% of pre-training cost; NVIDIA Nemotron 3 Nano uses NeMo RL + NeMo Gym (GRPO/MPO) to lift OSWorld GUI agent accuracy from 11.1 to 47.4.
- **Industry Production Signal:** In reasoning RL loops, 70–90% of wall-clock time is spent in autoregressive *rollout generation* (inference), not gradient updates; long-tail rollouts create straggler bubbles where GPUs sit idle waiting for the slowest trajectory in a batch to finish.
- **Gap Diagnosis:** Post-training is often framed as a learning-algorithm problem, yet at scale its bottleneck is serving throughput, rollout straggler tail latency, and verifier coverage outside easily checkable domains.
- **Fundamental Limit:** `feedback_or_delay`

---

## Theme 6: Disaggregated Prefill-Decode Serving & KV-Cache Scheduling (`disaggregated-inference-and-kv-serving`)
- **Subthemes:** Prefill (compute-bound) vs. decode (memory-bandwidth-bound) phase mismatch, PagedAttention vs. RadixAttention prefix caching, continuous batching, NVIDIA Dynamo RDMA KV transfer, host-CPU orchestration bottlenecks.
- **Course Anchor:** `raw-material/auto-ingested/syllabus-f2026.txt` (Part 4: L18–L20 — Dynamo, TRT-LLM, vLLM, SGLang).
- **Academia Signal:** Colocating prefill and decode on the same GPU pool forces a structural interference tradeoff: long-context prefills stall inter-token latency (ITL) for active decode streams, while decode's low arithmetic intensity wastes compute capacity.
- **Industrial Lab Signal:** NVIDIA Dynamo 1.0 (GA GTC 2026) separates prefill and decode onto independently scaled GPU pools with RDMA KV-cache transfer; vLLM virtualizes KV blocks (PagedAttention) and SGLang reuses shared prompt prefixes via a radix tree (RadixAttention).
- **Industry Production Signal:** Real high-concurrency deployments reveal unexpected host bottlenecks—e.g., March 2026 benchmarks (`sglang#21061`) showed SGLang's Python router capping at 127% single-core host CPU (150 req/s) vs. vLLM's 363.76 req/s (251% CPU), proving Python GIL/control-plane overhead can bottleneck multi-H100 clusters.
- **Gap Diagnosis:** Inference optimization focuses heavily on CUDA kernels, yet production SLO violations (TTFT and ITL tail latency) frequently stem from prefill-decode interference, KV-cache fragmentation, or single-threaded host scheduling.
- **Fundamental Limit:** `waiting_or_movement`

---

## Theme 7: Context Engineering & Verification Harness Design (`context-engineering-and-harness-design`)
- **Subthemes:** Context window coherence decay, prompt/retrieval/memory budgeting, generator-verifier loops, deterministic execution sandboxes, cost-latency vs. reliability economics.
- **Course Anchor:** `raw-material/auto-ingested/syllabus-f2026.txt` (Part 5: L22 Context Engineering, L23 Harness Design).
- **Academia Signal:** Attention dilution and compounding per-step error rates ($p^T$ survival over $T$ unverified steps) guarantee that long-horizon open-loop generation degrades exponentially unless intermediate state is compressed and externally verified.
- **Industrial Lab Signal:** Anthropic's March 2026 long-running harness research and LangChain's deep-agent studies demonstrate that structured harnesses (state compaction, explicit verification gates, tool-call retry boundaries) unlock multi-hour reliability without changing model weights.
- **Industry Production Signal:** Adding a verifier harness increases per-step latency and API spend, yet prevents runaway loops that burn tens of thousands of tokens on broken intermediate states; task-specific harnesses consistently beat generic prompts on total cost per successful task.
- **Gap Diagnosis:** Teams keep stuffing larger raw logs into 256K+ context windows assuming long context equals long-horizon reliability, ignoring that uncurated noise degrades signal-to-noise ratio and unverified steps compound errors.
- **Fundamental Limit:** `feedback_or_delay`

---

## Theme 8: Deployment Guardrails & Open-Weight Safety (`deployment-guardrails-and-open-weight-safety`)
- **Subthemes:** Offensive LLM vulnerability scanning (NVIDIA Garak), runtime programmable enforcement (NeMo Guardrails), fine-tuning removal of open-weight safeguards, Tamper-Resistant Safeguards (TAR) and capability-durability tradeoffs.
- **Course Anchor:** `raw-material/auto-ingested/syllabus-f2026.txt` (Part 5: L24 Deployment Guardrails, L25 Open-Weight Safety).
- **Academia Signal:** Standard RLHF/DPO refusal is a shallow behavioral patch removable in a few fine-tuning steps; TAR (Tamirisa et al., ICLR 2025) uses meta-learned adversarial training to resist 26 fine-tuning adversaries over hundreds of steps, but incurs a 10.6% average benign retain-accuracy drop—and 2026 studies (`arXiv:2605.26526`, `TamperBench`) show adaptive/non-fine-tuning bypasses remain possible.
- **Industrial Lab Signal:** NVIDIA ships Garak (v0.17.1, 50+ probe modules) for automated red-team probing of prompt injection, jailbreaks, encoding bypasses, and data extraction, paired with NeMo Guardrails for runtime input/output policy enforcement.
- **Industry Production Signal:** Organizations treat model-level refusal training as a complete security boundary rather than scanning the full application stack (system prompts, RAG retrieval, tool permissions, and egress guardrails).
- **Gap Diagnosis:** Safety policies optimize for an easy-to-measure proxy (static refusal on benchmark prompts), while adversaries optimize against the real system boundary (weight tampering, indirect prompt injection via retrieved docs, or encoding obfuscation).
- **Fundamental Limit:** `incentive_or_proxy_gap`
