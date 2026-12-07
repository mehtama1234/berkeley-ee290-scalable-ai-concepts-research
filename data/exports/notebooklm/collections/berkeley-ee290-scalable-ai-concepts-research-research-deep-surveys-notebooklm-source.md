# berkeley-ee290-scalable-ai-concepts-research — Collection: research-deep-surveys

> Auto-compiled by Signal-Desk Backfill Engine (`2026-12-07`) | Files: 8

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

## Source: `research/deep-surveys/posttraining-rlvr-and-reasoning-inference.md`

# Deep Survey 05: Post-Training Data, RLVR & Why Reasoning RL Is an Inference Problem

- **Theme Slug:** `posttraining-rlvr-and-reasoning-inference`
- **Fundamental Limit:** `feedback_or_delay`
- **Pinned Local Sources:**
  - `raw-material/auto-ingested/lecture13.txt` (UC Berkeley EE 290/194 Fall 2026, L13: *Introduction to Post-Training — Structured data, chat templates, tool use, preference tuning, RL with verifiable rewards, and evaluation*, 54 pages)
  - `raw-material/auto-ingested/lecture14.txt` (L14: *Reasoning Models — How reasoning RL is run today, why it is an inference problem, and what it changes in the model*, 49 pages)
  - `raw-material/frontier-sources/02-deepseek-v3-mla-moe-fp8.md` (DeepSeek-V3.2 post-training budget exceeding 10% of pre-training cost)
  - `raw-material/frontier-sources/05-nemotron-nemo-rl-posttraining.md` (NVIDIA Nemotron 3 Nano, NeMo RL, NeMo Gym GRPO/MPO, OSWorld 11.1 -> 47.4)

---

## 1. First-Principles Derivation: Turning a Base Model into a Reasoner
Pre-training teaches next-token prediction over web text, code, and books; post-training specializes that base distribution into an interactive, tool-using, reasoning assistant (`lecture13.txt`). The pipeline splits into two distinct phases:
1. **Supervised Fine-Tuning (SFT) & Preference Tuning (DPO/RLHF):** Teaches chat templates, tool-call schemas, and response style via curated or rejection-sampled synthetic data.
2. **RL with Verifiable Rewards (RLVR / GRPO):** Samples a group of $G$ candidate reasoning trajectories $\{y_1, \dots, y_G\}$ for each prompt $x$, grades each trajectory with a deterministic verifier $r(x, y_i) \in \{0, 1\}$ (unit tests, math equivalence, sandboxed GUI checks in NeMo Gym), computes group-relative advantages $A_i = (r_i - \bar{r}) / \sigma_r$, and updates the policy without needing a learned critic network.

## 2. Why Reasoning RL Is Fundamentally an Inference Problem
As highlighted in `lecture14.txt` (Page 2), modern reasoning RL is dominated not by backpropagation, but by **autoregressive rollout generation**:
- Each training step must generate $G$ long chain-of-thought completions (often 4K–32K tokens each) sequentially, token-by-token—a memory-bandwidth-bound decode workload.
- **The Straggler Tail-Latency Trap:** In synchronous RL batches, the entire GPU cluster must wait for the **single longest rollout** in the batch to hit `<EOS>` before the verifier runs and the gradient step executes. If median rollout length is 1,500 tokens but the 99th-percentile rollout hits 16,000 tokens, GPUs sit mostly idle waiting for stragglers.
- **Delayed Credit Assignment:** Because the verifier scores only the final answer after thousands of reasoning tokens, noisy or sparse rewards (e.g., all $G$ rollouts fail or all pass, yielding zero advantage variance) waste entire rollout batches.

## 3. Three-Lens Frontier Triangulation
- **Academia:** RLVR replaces reward-model hacking with exact programmatic checks on math/code/logic, but formalizes a new bottleneck: delayed end-of-trajectory feedback requires many samples to discover rare high-reward chains (echoing AlphaGo's Move 37 rated 1-in-10,000 by the base policy, `lecture14.txt` Page 3).
- **Industrial Lab:** Post-training compute has shifted from ~0.2% of pre-training in DeepSeek-V3 (5K of 2.788M GPU-hours) to **exceeding 10% of pre-training cost** in DeepSeek-V3.2 (`02-deepseek-v3-mla-moe-fp8.md`). NVIDIA's **Nemotron 3 Nano Omni** uses **NeMo RL + NeMo Gym** (GRPO/MPO) to jump OSWorld GUI agent accuracy from **11.1 to 47.4** (`05-nemotron-nemo-rl-posttraining.md`).
- **Industry Production Reality:** Teams building RL post-training pipelines spend most engineering effort on asynchronous/in-flight weight syncing between inference engines (vLLM/SGLang) and training engines (FSDP/NeMo AutoModel), rollout length capping, and building reliable sandboxed verifiers that cannot be gamed by reward-hacking code.
- **Gap Diagnosis:** Treating RLVR as a pure loss-function tweak misses the systems reality: throughput is bounded by inference rollout stragglers, and capability is bounded by verifier coverage—domains without fast, cheat-proof verifiers still fall back to noisy preference proxies.

## 4. Disproof & Verification Criteria
- **Falsification Test:** If all rollouts in a batch had identical short lengths (zero length variance) and inference decode speed matched training prefill throughput, rollout generation would no longer dominate wall-clock RL step time; likewise, 

## Source: `research/deep-surveys/pretraining-data-scaling-and-matrix-optimizers.md`

# Deep Survey 04: Pre-Training Data Mixtures, Inference-Aware Scaling & Matrix Optimizers

- **Theme Slug:** `pretraining-data-scaling-and-matrix-optimizers`
- **Fundamental Limit:** `sample_support`
- **Pinned Local Sources:**
  - `raw-material/auto-ingested/lecture8.txt` (UC Berkeley EE 290/194 Fall 2026, L8: *Introduction to Pre-Training — Objective, compute budgets, and training stability*, 49 pages)
  - `raw-material/auto-ingested/lecture9.txt` (L9: *Data for Pre-Training — Sources, filtering, repetition, synthetic data, mixtures, and curation at scale*, 51 pages)
  - `raw-material/auto-ingested/lecture10.txt` (L10: *Modern Optimizers and Architectures — Muon at scale, stable optimizers, evaluating optimizer claims*, 55 pages)
  - `raw-material/frontier-sources/03-beyond-chinchilla-t2-scaling.md` (Sardana et al. 2024/2025; $T^2$ Scaling Laws, arXiv:2604.01411, Apr 2026)
  - `raw-material/frontier-sources/04-mars-muon-optimizers.md` (MARS arXiv:2411.10438; MARS-M arXiv:2510.21800)

---

## 1. First-Principles Derivation: Scaling Beyond Training-Only FLOPs
For a fixed pre-training compute budget $C_{\text{train}} \approx 6ND$, Chinchilla scaling laws (Hoffmann et al., 2022) model cross-entropy loss as:
$$L(N, D) = E + \frac{A}{N^\alpha} + \frac{B}{D^\beta}$$
yielding a training-compute-optimal ratio of roughly **$D \approx 20N$** (20 tokens per parameter). However, two physical realities break this training-only optimum (`lecture8.txt`, `03-beyond-chinchilla-t2-scaling.md`):
1. **Serving Amortization & Test-Time Scaling:** Total lifecycle compute is $C_{\text{total}} = 6ND + 2N \cdot D_{\text{inf}}$. When a model serves billions of requests (Sardana et al.) or uses repeated test-time sampling ($k$ attempts for `pass@k` in $T^2$ Scaling Laws, Apr 2026), inference cost scales linearly with $N$. Training a **smaller model on far more tokens** ($D/N \gg 20$, up to $100\times$–$10{,}000\times$) strictly lowers total cost for a target quality.
2. **Finite Unique Token Support & Repetition Decay:** Modern pre-training consumes **4–40 trillion tokens** (`lecture9.txt`), mixing web text, code, papers, books, and math, followed by higher-quality mid-training/annealing stages. Repeating identical low-diversity tokens yields rapidly diminishing returns compared to fresh, deduplicated, domain-balanced samples.

## 2. Modern Optimizers: Matrix Geometry & Variance Reduction
Standard AdamW maintains scalar per-coordinate second moments, ignoring the 2D matrix structure of linear-layer weights (`lecture10.txt`). Two recent advances reshape pre-training optimization (`04-mars-muon-optimizers.md`):
- **Muon (Matrix Orthogonalization):** Preconditions 2D weight gradients using approximate orthogonalization (Newton-Schulz iterations), equalizing singular values so updates make uniform progress across matrix directions rather than collapsing onto top singular vectors. Scaling Muon across GPUs requires carefully handling weight matrices sharded by FSDP/TP (`lecture10.txt`).
- **MARS & MARS-M (Variance Reduction):** MARS reduces stochastic minibatch gradient variance during momentum updates; **MARS-M** (Oct 2025) combines MARS variance reduction with Muon matrix preconditioning, proving a tighter convergence rate to first-order stationary points and achieving lower language-modeling loss.

## 3. Three-Lens Frontier Triangulation
- **Academia:** $T^2$ Scaling Laws (Apr 2026) validate across >100 models and 12 compute levels that Chinchilla-optimal checkpoints exhibit non-monotonic scaling once test-time compute is counted, whereas smaller overtrained models improve monotonically across all 8 tested tasks. Meanwhile, `arXiv:2605.06654` (May 2026) shows full fine-tuning with the *same* optimizer family used in pre-training forgets less.
- **Industrial Lab:** Frontier labs routinely train compact models far past Chinchilla (e.g., 1T–15T+ tokens on 7B–30B active-parameter models) using multi-stage curation pipelines (deduplication, quality classifiers, synthetic textbooks/math via NeMo Curator) and constant-LR-plus-cooldown schedules instead of fixed-horizon cosine decay.
- **Industry Production Reality:** Optimizer benchmark claims frequently collapse when learning rates, batch sizes, and weight decay are fairly tuned for the AdamW baseline (`lecture10.txt`). Worse, garbage or duplicated data cannot be rescued by a clever optimizer—data curation and mixture weighting consistently move downstream quality more than optimizer swaps.
- **Gap Dia

## Source: `research/deep-surveys/roofline-io-and-kernel-tiling.md`

# Deep Survey 01: Roofline Ceilings, FlashAttention Tiling & SonicMoE IO Optimization

- **Theme Slug:** `roofline-io-and-kernel-tiling`
- **Fundamental Limit:** `waiting_or_movement`
- **Pinned Local Sources:**
  - `raw-material/auto-ingested/lecture2.txt` (UC Berkeley EE 290/194 Fall 2026, L2: *All About Performance — Hardware ceilings, roofline thinking, and transformer bottlenecks*, 86 pages)
  - `raw-material/auto-ingested/lecture3.txt` (L3: *Performance Strikes Back — Profiling, MFU, and bottlenecks*, 48 pages)
  - `raw-material/auto-ingested/lecture6.txt` (L6: *Attention and MoE Kernels — FlashAttention, Context Parallelism, and SonicMoE*, 23 pages)
  - `raw-material/frontier-sources/01-sonicmoe-io-tile-roofline.md` (Guo, Mishra, Cheng, Stoica, Tri Dao, ICLR 2026 / arXiv:2512.14080)

---

## 1. First-Principles Derivation: The Roofline Ridge Point
Every GPU operation is bounded by two independent physical ceilings: peak arithmetic throughput $\pi$ (FLOP/s on Tensor Cores) and off-chip HBM memory bandwidth $\beta$ (bytes/s). For a kernel performing $F$ floating-point operations while moving $B$ bytes between HBM and on-chip SRAM, its **arithmetic intensity** is:
$$I = \frac{F}{B} \quad [\text{FLOP/byte}]$$
The attainable compute throughput is strictly capped by:
$$P_{\text{attainable}} = \min(\pi,\; \beta \cdot I)$$
The crossover is the **hardware ridge point** $I^* = \pi / \beta$. Whenever $I < I^*$, the kernel is **memory-bandwidth bound**: Tensor Cores sit idle waiting for bytes to arrive from HBM. For an $M \times K$ by $K \times N$ BF16 GEMM (2 bytes/element), $F = 2MKN$ and $B = 2(MK + KN + MN)$, giving high intensity only when $M, N, K$ are large enough to amortize weight loads across many output elements.

In contrast, naive self-attention computes $S = QK^\top / \sqrt{d}$, $P = \text{softmax}(S)$, and $O = PV$ by writing the $L \times L$ matrices $S$ and $P$ to HBM and reading them back. As shown in `lecture6.txt` (Page 3), at sequence length $L = 32{,}768$, a single BF16 attention score matrix takes **2 GiB** of HBM traffic per head—turning attention into a severe HBM bottleneck despite moderate FLOP count.

## 2. How FlashAttention and SonicMoE Break the Movement Wall
- **FlashAttention (SRAM Tiling + Online Softmax):** Splits $Q, K, V$ into small tiles that fit inside fast on-chip SRAM, maintains running row-max and normalization statistics so softmax never needs the full $L \times L$ matrix in HBM, and recomputes attention scores in the backward pass rather than storing them. Result: HBM traffic drops from $O(L^2)$ to $O(L^2 d / M_{\text{SRAM}})$ with exact numerical equivalence.
- **SonicMoE (IO Overlap + Tile-Aware Token Rounding):** Mixture-of-Experts layers suffer from two additional movement/tiling penalties: (1) caching intermediate expert activations blows up memory, and (2) variable token counts routed to each expert force Grouped GEMM kernels to zero-pad partial tiles, wasting Tensor Core cycles. SonicMoE (`01-sonicmoe-io-tile-roofline.md`) solves both by overlapping HBM IO with compute, minimizing backward activation caching, and rounding routed token counts to hardware tile boundaries.

## 3. Three-Lens Frontier Triangulation
- **Academia:** IO-aware algorithm design establishes that wall-clock runtime on modern accelerators is governed by the memory hierarchy (HBM ↔ SRAM ↔ registers), not asymptotic FLOP count. Recomputing cheap tiles in SRAM beats materializing large intermediates in HBM.
- **Industrial Lab (SonicMoE, ICLR 2026):** On Hopper (H100), SonicMoE reduces MoE activation memory by **45%** and achieves **1.86x compute throughput** over ScatterMoE's BF16 kernel on a fine-grained 7B MoE—delivering **213B tokens/day on 64 H100s** (matching ScatterMoE's **225B tokens/day on 96 H100s**). On Blackwell, it achieves **25% forward** and **15% backward** speedups over DeepGEMM, and tile-aware token rounding adds an extra **1.16x kernel speedup** under high sparsity.
- **Industry Production Reality:** Production training and serving stacks routinely measure 20–35% Model FLOPs Utilization (MFU) because un-fused elementwise layers (LayerNorm, RoPE, activations), small batch sizes, and unaligned MoE buckets push kernels far left of the roofline ridge point (`lecture3.txt`).
- **Gap Diagnosis:** Optimizing FLOPs without raising arithmetic intensity above the ridge point delivers zero speedup—and can even slow a workload down if sparse indexing fragments memory coalescing.

## 4. Disproof & V
