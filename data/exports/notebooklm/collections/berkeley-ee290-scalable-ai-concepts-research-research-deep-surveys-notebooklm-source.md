# berkeley-ee290-scalable-ai-concepts-research — Collection: research-deep-surveys

> Auto-compiled by Signal-Desk Backfill Engine (`2026-12-15`) | Files: 12

## Source: `research/deep-surveys/beyond-chinchilla-t2-scaling.md`

# Deep Survey: Inference-Optimal & Test-Time Scaling Laws (Beyond Chinchilla)

- **Domain:** `berkeley-ee290-scalable-ai-concepts-research`
- **Primary Local Source:** `raw-material/frontier-sources/03-beyond-chinchilla-t2-scaling.md` (SHA-256: `146c76d0fdd8d5ba59b78404a4b694dbefce643dcd7b00e227ad09036bf334fa`, `inspection_scope: selected_sections_read`)
- **Course Context Source:** `raw-material/auto-ingested/lecture8.txt` (Lecture 8: Introduction to Pre-Training — Objective, compute budgets, and training stability; `SOURCE_URL: https://scalable-ai.eecs.berkeley.edu/F2026/assets/lecture_slides/lecture8.pdf`)
- **External Primary References Cited in Source:**
  - Beyond Chinchilla-Optimal: Accounting for Inference in Language Model Scaling Laws (Sardana et al.): https://arxiv.org/abs/2401.00448 (Dec 2023 / Apr 2025)
  - Test-Time Scaling Makes Overtraining Compute-Optimal (T2 Scaling Laws): https://arxiv.org/html/2604.01411v1 (Apr 2026)

---

## 1. Problem Framing: Why Training-Only Scaling Laws Misallocate Lifecycle Compute

Classical Chinchilla scaling (Hoffmann et al., 2022) minimizes pre-training loss under a fixed training FLOPs budget, prescribing roughly $D = 20N$ (20 training tokens per parameter). However, as noted in `raw-material/frontier-sources/03-beyond-chinchilla-t2-scaling.md`, real-world deployments pay inference FLOPs on every served request and, increasingly, on repeated test-time sampling (`pass@k`). Optimizing training FLOPs alone ignores the dominant recurring cost of serving a larger parameter count $N$.

## 2. Core Changes: Inference-Aware Overtraining & Joint T2 Optimization

From `raw-material/frontier-sources/03-beyond-chinchilla-t2-scaling.md`:

1. **Inference-Aware Overtraining (Sardana et al.):** When accounting for high serving demand (~1B requests), total lifecycle cost (training + inference) is minimized by training **smaller models for far more tokens** than the $D = 20N$ Chinchilla ratio. Across **47 validation runs**, model quality continues improving up to **10,000 tokens per parameter**, though naive extrapolation from low token-per-parameter ratios overestimates gains at extreme overtraining.
2. **Test-Time Scaling Joint Optimization (T2 Scaling Laws, Apr 2026):** Extends Chinchilla to jointly optimize model size $N$, training dataset size $D$, and repeated test-time samples $k$ (`pass@k`) across **>100 models** and **12 compute levels**.

## 3. Verified Measurements & Findings

From `raw-material/frontier-sources/03-beyond-chinchilla-t2-scaling.md`:

- Under fixed training + inference budgets ($C_{\text{train}} = 2.56 \times 10^{19}$, $C_{\text{inf}} = 2 \times 10^9$ FLOPs), **Chinchilla-optimal models exhibit non-monotonic scaling** when inference-corrected.
- Smaller, overtrained models **consistently outperform** across all **8 tested tasks**, and this advantage **persists after post-training**.

## 4. Fundamental Limit & Evidence Boundaries

- **Fundamental Limit:** `boundary_constraint` — under a joint lifecycle budget constraint (training + serving + test-time sampling), shifting tokens into a smaller parameter budget relaxes the per-request inference cost wall.
- **What the inspected source does not establish:** `raw-material/frontier-sources/03-beyond-chinchilla-t2-scaling.md` is a selected-sections summary; it does not provide the exact fitted power-law exponents for every task, nor does it guarantee that quality gains continue linearly past 10,000 tokens per parameter without data-quality saturation.

## Source: `research/deep-surveys/context-engineering-and-harness-design.md`

# Deep Survey 07: Context Engineering & Verification Harness Design

- **Theme Slug:** `context-engineering-and-harness-design`
- **Fundamental Limit:** `feedback_or_delay`
- **Pinned Local Sources:**
  - `raw-material/auto-ingested/syllabus-f2026.txt` (UC Berkeley EE 290/194 Fall 2026, Part 5: L22 *Fundamentals of Context Engineering*, L23 *Harness Design*)
  - `raw-material/frontier-sources/07-context-engineering-harness-design.md` (Anthropic Research Mar 2026 *Harness Design for Long-Running Application Development*; Martin Fowler Apr 2026; LangChain Feb 2026)

---

## 1. First-Principles Derivation: Compounding Error & Attention Dilution
An LLM agent executing a $T$-step workflow without intermediate verification succeeds only if every step succeeds. If each unverified step has reliability $p = 0.90$, end-to-end reliability decays exponentially:
$$P_{\text{open-loop}}(T) = p^T \implies 0.90^{20} \approx 12.2\%$$
Compounding this failure, appending raw tool outputs, stack traces, and stale intermediate attempts into an ever-growing context window causes **context coherence decay** (`07-context-engineering-harness-design.md`): relevant instructions and state invariants get diluted by noisy tokens while prefill cost grows linearly or quadratically with accumulated history.

## 2. Context Engineering vs. Harness Engineering
Modern production LLM applications separate two distinct control layers (`syllabus-f2026.txt`, `07-context-engineering-harness-design.md`):
1. **Context Engineering (What the Model Sees):** Curating the minimal high-signal working set on each inference call—system constraints, retrieved grounding chunks, compacted state summaries, and tightly scoped tool schemas—while caching stable prefixes to control latency and cost.
2. **Harness Engineering (The Outer Control Loop):** Wrapping the model in deterministic software rails: execution sandboxes, schema/type/test verifiers, bounded retry budgets, state checkpoints, and observability traces that detect errors immediately after step $t$ instead of letting a broken assumption poison steps $t+1 \dots T$.

With a step-level verifier that catches errors with recall $v$ and allows up to $r$ local retries, per-step survival jumps from $p$ to $p_{\text{eff}} = 1 - (1 - p)^r$ (when verified), turning an exponentially collapsing open-loop trajectory into a high-reliability bounded loop.

## 3. Three-Lens Frontier Triangulation
- **Academia:** Sequential decision theory and reliability engineering show that open-loop multi-step policies suffer exponential error accumulation ($p^T$), whereas closed-loop feedback with local error correction converts exponential failure into linear retry overhead.
- **Industrial Lab:** Anthropic's March 2026 long-running harness research and LangChain's February 2026 deep-agent studies demonstrate that structured harnesses (state compaction, explicit verification gates, isolated sub-task contexts) dramatically raise completion rates on multi-hour software tasks using the *exact same* underlying model weights.
- **Industry Production Reality:** Verification harnesses add per-step latency and extra tool/LLM calls, making single turns look more expensive. However, total cost per *successful* task drops sharply because early catches prevent runaway loops from burning tens of thousands of tokens on unusable output (`07-context-engineering-harness-design.md`). Task-specific harnesses consistently beat generic prompt wrappers.
- **Gap Diagnosis:** Teams treat larger context windows (128K–1M tokens) as a substitute for state management and verification, dumping raw logs into every call—paying more per token while driving coherence down and leaving silent early mistakes unchecked.

## 4. Disproof & Verification Criteria
- **Falsification Test:** On single-turn tasks ($T = 1$) where no multi-step error compounding occurs, or when the verifier itself has high false-negative/false-positive noise (failing to distinguish good steps from bad ones), a verification harness adds latency and token cost without improving task success.
- **Zero-GPU Lab Anchor:** `labs/lab07_context_engineering_and_harness_design.py` compares open-loop ($p^T$) vs. verified closed-loop multi-step reliability over $T=20$ steps, computes expected total token cost per *successful* completion, and models context-compaction token savings over a 20-turn trajectory.

## Source: `research/deep-surveys/deepseek-v3-mla-moe-fp8.md`

# Deep Survey: DeepSeek-V3 MLA, DeepSeekMoE & Auxiliary-Loss-Free Balancing

- **Domain:** `berkeley-ee290-scalable-ai-concepts-research`
- **Primary Local Source:** `raw-material/frontier-sources/02-deepseek-v3-mla-moe-fp8.md` (SHA-256: `af85c13f2d4095ec30a4b65963d5eeaab8638dab11e82573342f0bf226f2a4fa`, `inspection_scope: selected_sections_read`)
- **Course Context Source:** `raw-material/auto-ingested/lecture4.txt` (Lecture 4: Architectures to Break Bottlenecks — MoE, Latent KV, and Sparse (or Hybrid) Long-Context; `SOURCE_URL: https://scalable-ai.eecs.berkeley.edu/F2026/assets/lecture_slides/lecture4.pdf`)
- **External Primary References Cited in Source:**
  - DeepSeek-V3 Technical Report: https://arxiv.org/abs/2412.19437 (DeepSeek-AI, Dec 2024 / Feb 2025)
  - DeepSeek-V3 Scaling Reflections: https://arxiv.org/html/2505.09343v1 (May 2025)
  - DeepSeek-V3.2: https://arxiv.org/abs/2512.02556 (Dec 2025)

---

## 1. Problem Framing: Breaking FFN, KV-Cache, and MoE Routing Bottlenecks

As framed in UC Berkeley EE 290/194 Lecture 4 (`raw-material/auto-ingested/lecture4.txt`), scaling transformer models hits three distinct structural walls:

1. **FFN parameter & FLOPs dominance:** Dense feed-forward layers scale compute with every parameter on every token.
2. **KV-cache memory & bandwidth bottleneck:** Long-context inference is bounded by the size of stored key-value tensors moved from HBM per decode token.
3. **MoE load-balancing interference:** Traditional Mixture-of-Experts training adds an auxiliary load-balancing loss to keep experts evenly utilized, which competes with the primary language-modeling objective and degrades model capability.

## 2. Core Architectural & Training Changes

From `raw-material/frontier-sources/02-deepseek-v3-mla-moe-fp8.md`:

1. **Multi-head Latent Attention (MLA):** Compresses the KV-cache representation into a shared low-rank latent vector, reducing KV-cache storage and memory-bandwidth movement while preserving attention expressivity.
2. **DeepSeekMoE + Multi-Token Prediction (MTP):** Uses fine-grained sparse expert computation (DeepSeekMoE) together with an MTP training objective that can also be repurposed for speculative decoding at inference time.
3. **Auxiliary-Loss-Free Load Balancing:** Replaces or avoids the capability-degrading auxiliary load-balancing loss term with an auxiliary-loss-free balancing mechanism for MoE routing.

## 3. Verified Compute & Budget Measurements

From `raw-material/frontier-sources/02-deepseek-v3-mla-moe-fp8.md`:

- **Pre-training efficiency (DeepSeek-V3):** **180K H800 GPU hours per trillion tokens** (~3.7 days on 2,048 H800 GPUs).
- **Official DeepSeek-V3 training run breakdown:**
  - Pre-training: **2.664M H800 GPU hours**
  - Context extension: **119K H800 GPU hours**
  - Post-training: **5K H800 GPU hours**
  - Total: **2.788M H800 GPU hours** (~**$5.576M** at $2/GPU-hr, explicitly excluding prior R&D and ablations).
- **Post-training budget shift (DeepSeek-V3.2, Dec 2025):** Post-training compute budgets grew to **exceed 10% of pre-training cost** (up from ~0.2% in DeepSeek-V3), reflecting the rise of RL-heavy post-training.

## 4. Fundamental Limit & Evidence Boundaries

- **Fundamental Limit:** `incentive_or_proxy_gap` (for auxiliary-loss-free balancing, which removes the competing proxy penalty from the training objective) alongside `waiting_or_movement` (MLA shrinking KV-cache traffic).
- **What the inspected source does not establish:** `raw-material/frontier-sources/02-deepseek-v3-mla-moe-fp8.md` is based on selected arXiv HTML excerpts; it does not include full ablation tables comparing MLA vs. GQA at every context length, nor does the $5.576M figure include prior R&D, architecture search, and failed ablation runs.

## Source: `research/deep-surveys/deployment-guardrails-and-open-weight-safety.md`

# Deep Survey 08: Deployment Guardrails & Open-Weight Tamper Resistance

- **Theme Slug:** `deployment-guardrails-and-open-weight-safety`
- **Fundamental Limit:** `incentive_or_proxy_gap`
- **Pinned Local Sources:**
  - `raw-material/auto-ingested/syllabus-f2026.txt` (UC Berkeley EE 290/194 Fall 2026, Part 5: L24 *Deployment Guardrails*, L25 *Open-Weight Safety*; Practical Tools: *NeMo Guardrails / Garak*)
  - `raw-material/frontier-sources/08-guardrails-garak-open-weight-safety.md` (TAR — Tamirisa et al., ICLR 2025 / arXiv:2408.00761; TamperBench Feb 2026; arXiv:2605.26526 Oct 2026; NVIDIA Garak v0.17.1 & NeMo Guardrails)

---

## 1. First-Principles Derivation: Proxy Safety vs. Adversarial Threat Models
AI safety splits sharply depending on what an adversary can access (`08-guardrails-garak-open-weight-safety.md`):
1. **Hosted / API Deployment (Black-Box Input Access):** The defender controls the runtime stack (system prompts, RAG pipeline, tool permissions, and input/output filters), while the attacker sends adversarial prompts (prompt injection, jailbreaks, encoding bypasses, indirect injection inside retrieved documents).
2. **Open-Weight Release (White-Box Weight Access):** Once weights $\theta$ are published, an adversary can run gradient updates $\theta' = \text{FineTune}(\theta, D_{\text{adv}})$ directly on the model. Standard RLHF/DPO refusal training only suppresses harmful completions on the surface—a few dozen fine-tuning steps on uncensored data reliably strip refusal behavior.

In both settings, safety failures stem from an **incentive and proxy gap**: defenders optimize and measure a static proxy (refusal rate on known benchmark prompts), whereas adversaries optimize directly against the real system boundary (unseen encodings, indirect tool injections, or gradient steps on weights).

## 2. Defense-in-Depth: Garak + NeMo Guardrails vs. Tamper-Resistant Training (TAR)
- **Continuous Vulnerability Scanning (NVIDIA Garak):** Modeled on network security scanners like Nmap/Nessus, Garak (v0.17.1, 50+ probe modules) attacks the *entire* deployed application endpoint (including system prompts, RAG retrieval, and guardrails) to surface concrete exploitable hits rather than static capability leaderboard scores (`08-guardrails-garak-open-weight-safety.md`).
- **Runtime Programmable Enforcement (NeMo Guardrails):** Enforces input/output policies, topic bounds, and tool-authorization rails outside the base model weights so newly discovered exploits can be patched without retraining the LLM.
- **Tamper-Resistant Safeguards (TAR, ICLR 2025):** Uses a two-stage meta-learning adversarial training loop that simulates fine-tuning adversaries inside the outer optimization step so weights resist removal of unlearning/refusal safeguards.

## 3. Three-Lens Frontier Triangulation
- **Academia:** TAR (`arXiv:2408.00761`) demonstrates that meta-learned weight defenses can survive **26 fine-tuning adversaries** over hundreds of steps on WMDP Bio/Chem/Cyber domains—keeping post-attack forget accuracy near random chance—but at a measured **10.6% average drop in benign retain accuracy**. Crucially, 2026 follow-ups (`TamperBench`, `arXiv:2605.26526`) show that adaptive and non-fine-tuning attacks can still bypass open-weight defenses, proving weight-level durability remains an open arms race.
- **Industrial Lab:** NVIDIA pairs **Garak** (offensive scanning in CI/CD) with **NeMo Guardrails** (runtime dialog/policy enforcement) so safety operates as a continuous scan-and-patch security loop rather than a one-time pre-release alignment check.
- **Industry Production Reality:** Many teams treat a single safety-benchmark score on the base model as proof of production safety, leaving real apps exposed to indirect prompt injection through RAG documents, overly broad agent tool permissions, or encoding bypasses that skip static filters.
- **Gap Diagnosis:** Refusal training inside model weights is neither sufficient for hosted apps (where RAG/tools expand the attack surface) nor permanent for open weights (where adversaries control gradients). Durable safety requires layered runtime boundaries plus adversarial testing against the full application stack.

## 4. Disproof & Verification Criteria
- **Falsification Test:** If static RLHF refusal alone blocked 100% of adaptive encoding, indirect RAG injection, and weight fine-tuning attacks with zero benign-utility loss, external runtime guardrails, continuous Garak probing, and tamper-resistanc

## Source: `research/deep-surveys/disaggregated-inference-and-kv-serving.md`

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
- **Zero-GPU Lab Anchor:** `labs/lab06_disaggregated_inference_and_kv_serving.py` compares colocated vs. disaggregated TTFT and p99 ITL unde

## Source: `research/deep-surveys/mars-muon-optimizers.md`

# Deep Survey: Pre-Training Optimizers — MARS & MARS-M Variance Reduction + Matrix Preconditioning

- **Domain:** `berkeley-ee290-scalable-ai-concepts-research`
- **Primary Local Source:** `raw-material/frontier-sources/04-mars-muon-optimizers.md` (SHA-256: `37f4acd753686619c3fb770dc95bc77a50dbbd227c701fc9079cf3b7442c20fa`, `inspection_scope: selected_sections_read`)
- **Course Context Source:** `raw-material/auto-ingested/syllabus-f2026.txt` (Syllabus explicitly highlights emerging optimizers including Muon and SOAP; L10 Modern Optimizers, L11 MARS Lecture)
- **External Primary References Cited in Source:**
  - MARS: Unleashing the Power of Variance Reduction for Training Large Models (Yuan et al.): https://arxiv.org/html/2411.10438v4 (Nov 2024 / Sep 2025)
  - MARS-M: When Variance Reduction Meets Matrices: https://arxiv.org/abs/2510.21800 (Oct 2025)
  - Benchmarking Optimizers for LLM Pretraining: https://arxiv.org/html/2509.01440v1 (Sep 2025)
  - Optimizer Continuity Finding: arXiv:2605.06654 (May 2026)

---

## 1. Problem Framing: Why Scalar Adaptive Optimizers Stall on Minibatch Noise

Standard adaptive scalar optimizers such as Adam and AdamW estimate first and second moments coordinate-by-coordinate. As documented in `raw-material/frontier-sources/04-mars-muon-optimizers.md`, they suffer from two limitations during large-scale language model pre-training:

1. **Stochastic gradient noise across minibatches:** High gradient variance forces smaller step sizes and slows convergence.
2. **Coordinate-wise scaling ignores matrix structure:** Treating each weight entry independently misses the spectral/orthogonal structure of linear-layer weight matrices.

## 2. Core Algorithmic Changes: Variance Reduction Meets Matrix Orthogonalization

From `raw-material/frontier-sources/04-mars-muon-optimizers.md`:

1. **MARS (Yuan et al.):** Adapts variance-reduced momentum to large-scale language model pre-training, reducing stochastic gradient noise across minibatches and achieving faster loss reduction than standard non-variance-reduced baselines.
2. **MARS-M (Oct 2025):** Combines MARS-style variance reduction with **Muon**—a matrix-based preconditioned optimizer that orthogonalizes weight-matrix updates rather than scaling coordinates independently.
3. **Optimizer Continuity (May 2026, arXiv:2605.06654):** Full fine-tuning with the **same optimizer family** used during pre-training exhibits less catastrophic forgetting than switching optimizers.

## 3. Verified Claims & Theoretical Guarantees

From `raw-material/frontier-sources/04-mars-muon-optimizers.md`:

- **MARS-M convergence:** Proves an improved convergence rate to first-order stationary points over standard Muon.
- **Empirical language modeling:** Achieves lower language-modeling loss across downstream benchmarks compared to baselines.
- **Post-training stability:** Maintaining optimizer family continuity from pre-training to full fine-tuning reduces catastrophic forgetting.

## 4. Fundamental Limit & Evidence Boundaries

- **Fundamental Limit:** `information` — variance reduction extracts a cleaner gradient signal from noisy minibatches, while matrix orthogonalization uses spectral structure across weights rather than noisy per-coordinate estimates.
- **What the inspected source does not establish:** `raw-material/frontier-sources/04-mars-muon-optimizers.md` is a selected-sections summary of arXiv abstracts and excerpts; it does not report exact memory-overhead ratios of storing variance-reduction states at 100B+ parameter scales or wall-clock speedups under every distributed parallelism scheme.

## Source: `research/deep-surveys/moe-latent-kv-and-sparse-long-context.md`

# Deep Survey 02: MoE, Multi-Head Latent KV & Sparse Long-Context Architectures

- **Theme Slug:** `moe-latent-kv-and-sparse-long-context`
- **Fundamental Limit:** `boundary_constraint`
- **Pinned Local Sources:**
  - `raw-material/auto-ingested/lecture4.txt` (UC Berkeley EE 290/194 Fall 2026, L4: *Architectures to Break Bottlenecks — MoE, Latent KV, and Sparse (or Hybrid) Long-Context*, 54 pages)
  - `raw-material/auto-ingested/lecture6.txt` (L6: *Attention and MoE Kernels*, 23 pages)
  - `raw-material/frontier-sources/02-deepseek-v3-mla-moe-fp8.md` (DeepSeek-V3 Technical Report, arXiv:2412.19437)
  - `raw-material/frontier-sources/05-nemotron-nemo-rl-posttraining.md` (NVIDIA Nemotron 3 Nano 30B-A3B Hybrid Mamba-Transformer MoE)

---

## 1. First-Principles Derivation: Two Hard Capacity Walls
Standard dense Transformers hit two distinct architectural boundaries as model capacity and context length scale (`lecture4.txt`):
1. **The Dense Parameter-Compute Coupling Wall:** In a dense feed-forward network (FFN), doubling model knowledge capacity doubles FLOPs per token ($2N$ per forward token). You cannot grow parameter memory without linearly increasing per-token compute.
2. **The KV-Cache Capacity Wall:** In Multi-Head Attention (MHA), each token across $n_l$ layers, $n_h$ heads, head dimension $d_h$, and 2 bytes (BF16) stores $2 \cdot 2 \cdot n_l \cdot n_h \cdot d_h$ bytes for Keys and Values. At long contexts ($L = 128\text{K}$–$256\text{K}$) and high batch concurrency, the KV cache exceeds GPU HBM capacity, forcing batch-size collapse and low utilization.

## 2. Architectural Mechanisms That Decouple Capacity from Cost
- **Sparse Mixture-of-Experts (MoE):** Replaces a single dense FFN with $E$ expert FFNs and a router activating only top-$k$ experts per token ($k \ll E$). Total parameter capacity scales with $E$ while active FLOPs scale only with $k$. DeepSeek-V3 (`02-deepseek-v3-mla-moe-fp8.md`) pairs fine-grained MoE with **auxiliary-loss-free load balancing** (adjusting per-expert bias terms rather than adding a competing penalty to the training loss) to prevent routing collapse without degrading language-modeling quality.
- **Multi-Head Latent Attention (MLA):** Compresses each token's Key and Value representations into a single low-rank latent vector $c_t^{KV} \in \mathbb{R}^{d_c}$ ($d_c \ll n_h d_h$), caching only $c_t^{KV}$ per token and absorbing up-projection matrices into attention weights during inference. This shrinks KV-cache memory by an order of magnitude compared to MHA while preserving multi-head expressivity.
- **Hybrid State-Space + Attention (Mamba-Transformer):** Replaces most full-attention layers with constant-state recurrent/Mamba layers and retains only a sparse subset of attention layers (e.g., NVIDIA Nemotron 3 Nano 30B-A3B activating ~3B parameters/token with up to 256K context, `05-nemotron-nemo-rl-posttraining.md`).

## 3. Three-Lens Frontier Triangulation
- **Academia:** Formal analyses of dense attention confirm an irreducible $O(L)$ KV state growth for exact arbitrary recall, whereas fixed-size recurrent states compress history into $O(1)$ memory at the cost of exact associative recall over long spans—motivating hybrid architectures and low-rank KV compression.
- **Industrial Lab:** DeepSeek-V3 combines MLA + DeepSeekMoE + FP8 + Multi-Token Prediction (MTP) to train 14.8T tokens in **2.664M H800 GPU hours** (180K GPU-hours per trillion tokens). Nemotron 3 Nano combines Mamba-Transformer hybrid layers with 30B-A3B MoE to serve 256K-token agentic workflows at up to 9x higher throughput than dense/heavier omni baselines at matched interactivity.
- **Industry Production Reality:** Sparse MoE slashes per-token FLOPs, **not** GPU HBM weight capacity—all $E$ experts must still reside in VRAM. At low batch sizes (interactive single-user serving), loading sparse expert weights from HBM per token remains bandwidth-bound, and imbalanced expert routing creates tail stragglers across GPUs.
- **Gap Diagnosis:** Many teams assume "3B active parameters" means "3B-model hosting cost." In reality, MoE trades active FLOPs for memory footprint and all-to-all routing complexity, paying off only when serving batches are large enough to amortize weight loads or when KV compression (MLA/hybrid) unlocks much higher concurrency.

## 4. Disproof & Verification Criteria
- **Falsification Test:** If serving concurrency is locked at batch size 1 on a single memory-constrained GPU where all 30B–671B expert weight

## Source: `research/deep-surveys/multi-dimensional-parallelism-and-communication.md`

# Deep Survey 03: 5D Parallelism (DP/FSDP/TP/PP/EP) & Interconnect Economics

- **Theme Slug:** `multi-dimensional-parallelism-and-communication`
- **Fundamental Limit:** `waiting_or_movement`
- **Pinned Local Sources:**
  - `raw-material/auto-ingested/lecture5.txt` (UC Berkeley EE 290/194 Fall 2026, L5: *Parallelism Strategies — Scaling Transformers Across Many GPUs, Nodes, and Clusters*, 117 pages)
  - `raw-material/auto-ingested/lecture7.txt` (L7: *NeMo AutoModel Guest Lecture*, 76 pages)
  - `raw-material/auto-ingested/lecture11.txt` (L11: *Building AI/HPC Systems for Pre-Training*, 50 pages)
  - `raw-material/frontier-sources/02-deepseek-v3-mla-moe-fp8.md` (DeepSeek-V3 cluster throughput: 180K H800 GPU-hours/T tokens on 2,048 H800s)

---

## 1. First-Principles Derivation: Memory Anatomy & Collective Cost Models
Training a model with $P$ parameters in mixed precision with AdamW requires roughly **16 bytes per parameter** in static model state (2B BF16 weights + 2B gradients + 4B FP32 master weights + 8B Adam first/second moments), plus dynamic activation memory that grows with batch size, sequence length, and hidden width (`lecture5.txt`). Once static state + activations exceed a single GPU's HBM (e.g., 80 GB on H100), work must be split across five complementary parallelism axes:
1. **Data Parallelism (DP):** Replicates weights; splits batch; requires AllReduce of gradients ($2P$ bytes per rank in ring AllReduce).
2. **FSDP / ZeRO:** Shards optimizer states, gradients, and weights across $N_{\text{FSDP}}$ GPUs; trades memory for AllGather (before forward/backward) and ReduceScatter (after backward).
3. **Tensor Parallelism (TP):** Splits weight matrices within each layer across $N_{\text{TP}}$ GPUs; requires two blocking AllReduces per Transformer layer in both forward and backward passes, demanding ultra-high intra-node NVLink bandwidth.
4. **Pipeline Parallelism (PP):** Splits layers across $N_{\text{PP}}$ stages; communicates only boundary activations (small point-to-point volume), but incurs a **pipeline bubble fraction** of $(N_{\text{PP}} - 1) / (M + N_{\text{PP}} - 1)$ for $M$ microbatches in naive 1F1B schedules.
5. **Expert Parallelism (EP):** Places distinct MoE experts on different GPUs; requires AllToAll token dispatch and combine collectives whose latency is dictated by the most loaded expert.

## 2. Interconnect Hierarchy Governs Placement
Modern GPU clusters have a steep bandwidth cliff between **intra-node NVLink** (~900 GB/s bidirectional per H100) and **inter-node InfiniBand/RoCE** (~50–100 GB/s per GPU—roughly an order of magnitude slower). Placing high-frequency blocking collectives (TP) across inter-node links stalls compute immediately. Good 5D topologies map **TP inside the node**, **PP/EP/FSDP across nodes** with aggressive compute-communication overlap (`lecture5.txt`, `lecture11.txt`).

## 3. Three-Lens Frontier Triangulation
- **Academia:** First-order collective communication models (alpha-beta latency + bandwidth) accurately predict which parallelism combinations are communication-bound vs. compute-overlapable for a given global batch size and interconnect topology.
- **Industrial Lab:** DeepSeek-V3 achieves **180K H800 GPU-hours per trillion tokens** (3.7 days on **2,048 H800 GPUs**) by overlapping cross-node AllToAll and pipeline communication with FP8 compute kernels (`02-deepseek-v3-mla-moe-fp8.md`). NVIDIA's **NeMo AutoModel** (`lecture7.txt`) unifies PyTorch DTensor/FSDP2 parallelism with custom kernel acceleration so teams avoid maintaining separate bespoke training forks.
- **Industry Production Reality:** At 1,000+ GPU scale (`lecture11.txt`), real goodput is eroded not only by theoretical collective volume, but by **straggler GPUs**, thermal throttling, silent data corruption, network congestion, and frequent failure-recovery checkpoint restarts—where a single slow GPU halts every synchronous AllReduce barrier.
- **Gap Diagnosis:** Textbook parallelism diagrams assume homogeneous, fault-free links and zero stragglers; in production AI/HPC fleets, tail latency and mean-time-between-failures (MTBF) dominate effective training throughput as cluster size grows.

## 4. Disproof & Verification Criteria
- **Falsification Test:** If inter-node network bandwidth matched intra-node NVLink bandwidth and microbatch count $M \gg N_{\text{PP}}$ with zero hardware failures, then TP across nodes and deep PP would show negligible communication or bubble overhead.
- **Zero-GPU Lab Anchor:**
