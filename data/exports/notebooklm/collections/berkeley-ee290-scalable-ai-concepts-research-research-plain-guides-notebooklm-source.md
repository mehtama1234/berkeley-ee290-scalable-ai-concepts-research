# berkeley-ee290-scalable-ai-concepts-research — Collection: research-plain-guides

> Auto-compiled by Signal-Desk Backfill Engine (`2026-12-21`) | Files: 13

## Source: `research/plain-guides/INDEX.md`

# Plain-Language Companion Guides Index (EE 290 Scalable AI)

- **Repository:** `berkeley-ee290-scalable-ai-concepts-research`
- **Scope:** 12 plain-language guides across 5 engineering planes. Each guide pins an immutable survey in `research/deep-surveys/` and a lab in `labs/`.
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## How to Use This Directory

Every guide starts from zero assumed background knowledge. Each guide defines technical terms in everyday words first. It then drills through 5 Whys to a physical or mathematical limit. Every number pins a local survey and deterministic lab script.

The 12 guides cover **Plane 1** through **Plane 5** of scalable AI systems:

- **Plane 1 — Chip Memory & Block Math:** Fast math circuits sit idle waiting on main chip memory and uneven block sizes.
- **Plane 2 — Notes, Cables, Lifetime Cost & Optimizers:** Long-chat notes fill chip memory, and slow cables stall layer splitting. Smaller overtrained models cut lifetime compute, while noise-reduced matrix updates converge faster.
- **Plane 3 — Training Models to Reason Without Waiting:** Pass/fail reasoning practice stalls on slow straggler replies and zero-contrast groups.
- **Plane 4 — Split Serving & Multi-Core Routing:** Reading long prompts stalls live reply streaming, and single-core routers starve graphics chips.
- **Plane 5 — Checked Tool Loops & Layered Safety:** Unchecked 20-step agents fail exponentially. Single-layer refusal also fails against live and open-weight attacks.

---

## Directory of All 12 Plain Guides

| # | Plane | Plain Guide | Pinned Source Survey | Verification Lab(s) |
| :--- | :--- | :--- | :--- | :--- |
| 01 | Plane 1: Chip Memory & Block Math | [roofline-io-and-kernel-tiling.md](roofline-io-and-kernel-tiling.md) | `research/deep-surveys/roofline-io-and-kernel-tiling.md` | `labs/lab01_roofline_io_and_kernel_tiling.py` |
| 02 | Plane 1: Chip Memory & Block Math | [sonicmoe-io-tile-roofline.md](sonicmoe-io-tile-roofline.md) | `research/deep-surveys/sonicmoe-io-tile-roofline.md` | `labs/lab10_sonicmoe_io_tile_roofline.py` |
| 03 | Plane 2A: Compact Notes & Specialist Models | [moe-latent-kv-and-sparse-long-context.md](moe-latent-kv-and-sparse-long-context.md) | `research/deep-surveys/moe-latent-kv-and-sparse-long-context.md` | `labs/lab02_moe_latent_kv_and_sparse_long_context.py` |
| 04 | Plane 2A: Compact Notes & Specialist Models | [deepseek-v3-mla-moe-fp8.md](deepseek-v3-mla-moe-fp8.md) | `research/deep-surveys/deepseek-v3-mla-moe-fp8.md` | `labs/lab11_deepseek_v3_mla_moe_fp8.py` |
| 05 | Plane 2B: Multi-Chip Splitting & Cables | [multi-dimensional-parallelism-and-communication.md](multi-dimensional-parallelism-and-communication.md) | `research/deep-surveys/multi-dimensional-parallelism-and-communication.md` | `labs/lab03_multi_dimensional_parallelism_and_communication.py` |
| 06 | Plane 2C: Lifetime Cost, Data Limits & Updates | [pretraining-data-scaling-and-matrix-optimizers.md](pretraining-data-scaling-and-matrix-optimizers.md) | `research/deep-surveys/pretraining-data-scaling-and-matrix-optimizers.md` | `labs/lab04_pretraining_data_scaling_and_matrix_optimizers.py`, `labs/lab09_horizon3_hardware_testtime_codesign.py` |
| 07 | Plane 2C: Lifetime Cost, Data Limits & Updates | [beyond-chinchilla-t2-scaling.md](beyond-chinchilla-t2-scaling.md) | `research/deep-surveys/beyond-chinchilla-t2-scaling.md` | `labs/lab12_beyond_chinchilla_t2_scaling.py` |
| 08 | Plane 2C: Lifetime Cost, Data Limits & Updates | [mars-muon-optimizers.md](mars-muon-optimizers.md) | `research/deep-surveys/mars-muon-optimizers.md` | `labs/lab13_mars_muon_optimizers.py` |
| 09 | Plane 3: Training Models to Reason Without Waiting | [posttraining-rlvr-and-reasoning-inference.md](posttraining-rlvr-and-reasoning-inference.md) | `research/deep-surveys/posttraining-rlvr-and-reasoning-inference.md` | `labs/lab05_posttraining_rlvr_and_reasoning_inference.py` |
| 10 | Plane 4: Split Serving & Multi-Core Routing | [disaggregated-inference-and-kv-serving.md](disaggregated-inference-and-kv-serving.md) | `research/deep-surveys/disaggregated-inference-and-kv-serving.md` | `labs/lab06_disaggregated_inference_and_kv_serving.py` |
| 11 | Plane 5A: Checked Tool Loops & Log Trimming | [context-engineering-and-harness-design.md](context-engineering-and-harness-design.md) | `research/deep-surveys/context-engineering-and-harness-design.md` | `labs/lab07_context_en

## Source: `research/plain-guides/beyond-chinchilla-t2-scaling.md`

# Plain Guide 07: Training Smaller Models Longer for Lifetime Cost (Beyond Chinchilla & T2)

- **Pinned Source:** `research/deep-surveys/beyond-chinchilla-t2-scaling.md`
- **Pinned Source SHA-256:** `bdc0830fb886cb80a0cc6b76c307dfe91119daaf86c71be0a7048a01ea23cf41`
- **Verification Lab:** `labs/lab12_beyond_chinchilla_t2_scaling.py` (also cross-checked by `labs/lab04_pretraining_data_scaling_and_matrix_optimizers.py`)
- **Plane:** Plane 2C — Lifetime Cost, Data Limits & Updates
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## 1. The Plain Question

How big should an AI model be when millions of people will use it every day?

An older rule tries to minimize only the one-time bill to build the model. It picks a large model with many stored learned numbers (parameters) and feeds it a moderate amount of text.

That rule breaks once the model goes live. Every user question forces the computer chips to read and multiply all of those stored numbers again. When a system serves a billion requests, or tries multiple draft answers per question, that repeated serving bill overwhelms the one-time training bill.

Training a smaller model on far more text costs more up front. Yet the smaller model costs much less to run on every future user request.

## 2. Everyday Words Before Technical Names

| Everyday Words | Technical Term | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Stored learned numbers | Parameters ($N$) | The billions of numbers stored in memory that the model multiplies during every text step. |
| Word pieces | Tokens ($D$) | Short chunks of text converted into integer IDs for reading during training or writing during serving. |
| One-time training math | Training FLOPs ($C_{\text{train}}$) | Total multiply-add steps spent building the model, approximated as $6 \times N \times D$. |
| Per-reply serving math | Inference FLOPs ($C_{\text{inf}}$) | Total multiply-add steps spent answering live user requests, approximated as $2 \times N$ per generated word piece. |
| 20-to-1 training rule | Chinchilla scaling ($D = 20N$) | The 2022 rule (Hoffmann et al.) that trains on 20 word pieces per stored number to minimize training cost alone. |
| Extra training on small models | Overtraining | Feeding a smaller model far more than 20 word pieces per stored number to lower future serving cost. |
| Multiple tries at answer time | Test-time scaling (`pass@k`, T2) | Generating $k$ candidate replies for one prompt and picking the best one, optimized jointly with $N$ and $D$. |

## 3. Deep 5-Whys Root Cause

1. **Why does a training-optimal model waste total compute in production?**
   Because it picks a large parameter count $N$ that minimizes one-time training cost while ignoring how many times users will run it.
2. **Why does serving a larger model cost so much more over its lifetime?**
   Because generating each output word piece multiplies the active weights, costing about $2 \times N$ math steps per word piece served.
3. **Why does test-time sampling make a large model even more expensive?**
   Because drawing $k$ candidate answers (`pass@k`) multiplies serving math by $k$ on every single user prompt.
4. **Why can a smaller model match quality without keeping that huge serving bill?**
   Because training the smaller model on far more text shifts work into the one-time training phase while shrinking per-request math.
5. **Why does this shift hit a hard ceiling at the bottom? (Fundamental Limit: `boundary_constraint`)**
   A fixed total lifecycle compute budget bounds training, live serving, and test-time sampling together. Moving word pieces into a smaller parameter budget relaxes the recurring per-request math wall until data quality or model capacity saturates.

## 4. What Actually Works (Verified Mechanisms & Tradeoffs)

Two verified studies cited in `research/deep-surveys/beyond-chinchilla-t2-scaling.md` replace training-only rules with lifecycle math:

- **Inference-aware overtraining (Sardana et al., arXiv:2401.00448):** At about 1 billion requests, smaller models trained past 20 word pieces per parameter cut total compute. Across **47 validation runs**, quality kept rising up to **10,000 word pieces per parameter**.
- **Joint test-time optimization (T2 Scaling Laws, arXiv:2604.01411v1, Apr 2026):** This study optimizes parameter count $N$, training text $D$, and test-time samples $k$ together. It spans **more than 100 model

## Source: `research/plain-guides/context-engineering-and-harness-design.md`

# Plain Guide 11: Catching Mistakes Early and Trimming Logs (Context & Harness Design)

- **Pinned Source:** `research/deep-surveys/context-engineering-and-harness-design.md`
- **Pinned Source SHA-256:** `d874ea5fff95e7cfe736346d542291f781910c56b87833aff543077033e94d92`
- **Verification Lab:** `labs/lab07_context_engineering_and_harness_design.py`
- **Plane:** Plane 5A — Checked Tool Loops & Log Trimming
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## 1. The Plain Question

Why does an AI agent that gets 9 out of 10 steps right still fail almost 9 out of 10 times on a 20-step job?

When an AI agent runs 20 actions in a row without checking its work, every single step must succeed for the final result to hold. One silent mistake on step 3 poisons steps 4 through 20. Multiplying 90% reliability twenty times drops end-to-end success to **12.2%**.

Dumping every raw error log, tool output, and failed attempt into the model's input prompt makes the problem worse. Key instructions get buried inside growing text while every turn pays to re-read hundreds of thousands of noisy word pieces.

## 2. Everyday Words Before Technical Names

| Everyday Words | Technical Term | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Unchecked multi-step run | Open-loop trajectory | Running $T$ agent steps sequentially without intermediate checks; survival decays as $p^T$. |
| Step-checked control loop | Verification harness | Software rails around the model: sandboxes, schema/type/test checks, bounded retries, and state checkpoints. |
| Choosing what the model sees | Context engineering | Curating the minimal high-signal prompt on each call: rules, retrieved facts, compacted state, and scoped tools. |
| Shrinking old history | Context compaction | Replacing raw tool dumps and stale retries with a short structured summary of current state. |
| Signal buried in noise | Context coherence decay | Loss of instruction adherence when raw logs and failed attempts dilute relevant rules in a long prompt. |
| Local error fix | Bounded step retry | Re-running only the failed step up to $r$ times after a deterministic verifier catches the error. |

## 3. Deep 5-Whys Root Cause

1. **Why do long automated agent workflows fail even when the underlying model is strong on single turns?**
   Because without step-level checks, independent step errors multiply exponentially: $P_{\text{open-loop}}(T) = p^T$, so $0.90^{20} \approx 12.2\%$.
2. **Why does an early mistake keep ruining every remaining step?**
   Because later steps read the broken output from step $t$ as true state and build on top of it.
3. **Why does passing a larger context window (128K to 1M word pieces) not fix this failure?**
   Because appending raw logs, stack traces, and failed tries dilutes key rules and drives prefill token cost up every turn.
4. **Why does wrapping the same model weights in a verification harness change completion rates so sharply?**
   Because a deterministic checker with recall $v$ catches errors right after step $t$. Up to $r$ local retries then lift per-step survival toward $1 - (1 - p)^r$.
5. **Why is this a fundamental constraint? (Fundamental Limit: `feedback_or_delay`)**
   Delaying error detection until the end of a $T$-step chain turns small single-step error rates into exponential failure. Closing the feedback loop at every step converts exponential collapse into bounded local retry cost.

## 4. What Actually Works (Verified Mechanisms & Tradeoffs)

Pinned research in `research/deep-surveys/context-engineering-and-harness-design.md` (Anthropic Mar 2026, LangChain Feb 2026, Martin Fowler Apr 2026) and `labs/lab07_context_engineering_and_harness_design.py` separates two control layers:

- **Context engineering (curated working set):** Send only active rules, grounded snippets, compacted state summaries, and narrow tool schemas. Cache stable prefixes to keep prompt-reading latency low.
- **Harness engineering (outer deterministic loop):** Run sandboxes, type/schema/unit-test checks, state checkpoints, and traces after every step. Task-specific harnesses beat generic wrappers using the exact same weights.
- **Reliability math (`lab07`):** Over **20 steps** at **90%** single-step reliability, an open-loop agent succeeds only **12.2%** of the time. A step verifier (catch recall **0.95**) with up to 3 attempts raises success to **88.0%**, a **7.24x** gain.
- **Token 

## Source: `research/plain-guides/deepseek-v3-mla-moe-fp8.md`

# Plain Guide: Shrinking History Memory and Removing Routing Penalties in DeepSeek-V3

- **Pinned Source:** `research/deep-surveys/deepseek-v3-mla-moe-fp8.md`
- **Pinned Source SHA-256:** `8517f0f9081051f16c0f30c89fadd03f3347227a2a58f8096a383a8899c333b3`
- **Verification Lab:** `labs/lab11_deepseek_v3_mla_moe_fp8.py`
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## 1. The Plain Question

How did DeepSeek-V3 cut pre-training compute to 180,000 GPU hours per trillion tokens without letting its sparse expert router collapse or degrade text quality?

Large Transformer models hit three separate walls. Dense feed-forward layers spend math on every weight for every word piece (token). Long-context serving spends most of its time moving saved conversation history (Key-Value cache) from main GPU memory (HBM).

Sparse Mixture-of-Experts (MoE) layers cut per-token math, yet they introduce a third wall. To stop all tokens from crowding onto a few experts, older methods add a balance penalty to the training loss. That penalty fights the main word-prediction goal and lowers model quality.

---

## 2. Everyday Words Before Technical Names

| Everyday Phrase | Technical Name | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Compressed history vector | Multi-Head Latent Attention (MLA) | Compresses each token's Key and Value tensors into one small shared vector before saving to HBM. |
| Fine-grained sparse experts | DeepSeekMoE | Splits feed-forward layers into many small expert networks and activates only a small subset per token. |
| Next-several-words training | Multi-Token Prediction (MTP) | Training objective that predicts multiple future tokens per step and supports speculative decoding at serving time. |
| Competing balance penalty | Auxiliary load-balancing loss | Extra math term added to training loss to force even expert usage, which distorts word-prediction gradients. |
| Penalty-free routing balance | Auxiliary-loss-free load balancing | Keeps expert loads even through routing bias updates without adding a competing term to the training loss. |
| Low-precision 8-bit math | 8-bit floating point (FP8) | Compact 8-bit number format that cuts memory movement and speeds up GPU matrix multiplications. |

---

## 3. Deep 5-Whys Root Cause

1. **Why do traditional sparse MoE models lose language quality when engineers force balanced expert routing?**
   Traditional training adds an auxiliary balance penalty directly into the model's total loss function.
2. **Why does adding a balance penalty into the loss function hurt word prediction?**
   Every weight update follows the combined gradient of word prediction plus routing balance. When those two goals pull in opposite directions, the weights compromise on predicting text.
3. **Why can engineers not simply delete the balance penalty and let the router run freely?**
   Without any balance mechanism, a few experts receive most tokens while others stay idle, causing routing collapse and severe multi-GPU stalls.
4. **Why does long-context serving still stall even after MoE shrinks feed-forward math?**
   Standard Multi-Head Attention (MHA) stores full Key and Value vectors for every head and token. Reading that history from HBM dominates token generation time.
5. **Why do these two issues require structural fixes rather than tuning hyperparameters?**
   They hit two fundamental limits: `incentive_or_proxy_gap` (the auxiliary penalty distorts the training objective) and `waiting_or_movement` (moving large KV tensors from HBM stalls decode).

---

## 4. What Actually Works (Verified Mechanisms & Tradeoffs)

### Verified Mechanisms

- **Multi-Head Latent Attention (MLA):** Compresses each token's Key and Value tensors into a shared low-rank latent vector before storing them in GPU memory. This reduces HBM storage and memory traffic while preserving multi-head attention expressivity. In `labs/lab11_deepseek_v3_mla_moe_fp8.py`, standard MHA needs **3,904.0 KB per token** (**122.0 GiB** at 32,768 tokens). MLA shrinks this to **68.62 KB per token** (**2.145 GiB** at 32,768 tokens)—a **56.89x** compression ratio.
- **Auxiliary-Loss-Free Load Balancing:** Removes the competing balance penalty from the training loss and balances expert loads separately via routing adjustments. In `labs/lab11_deepseek_v3_mla_moe_fp8.py`, an auxiliary penalty leaves a **0.16** residual objective error, while auxili

## Source: `research/plain-guides/deployment-guardrails-and-open-weight-safety.md`

# Plain Guide 12: Layered Safety Checks and Hardened Open Weights (Guardrails & TAR)

- **Pinned Source:** `research/deep-surveys/deployment-guardrails-and-open-weight-safety.md`
- **Pinned Source SHA-256:** `d40f3ec57d047e14a11e1ae7f2206fb14ee5c1e3a4066cb89340358c9defe5ff`
- **Verification Lab:** `labs/lab08_deployment_guardrails_and_open_weight_safety.py`
- **Plane:** Plane 5B — Layered Safety, Hardened Weights & Records
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## 1. The Plain Question

Why does teaching an AI model to say "no" to harmful requests still leave real applications and open-weight releases exposed?

Training a model to refuse bad prompts only covers what the model says on familiar test phrasing. In a live hosted app, attackers hide instructions inside retrieved documents, encode banned requests in new formats, or trick connected software tools into unsafe actions.

Once a team publishes the model's stored numbers (open weights), the threat changes completely. Anyone with those weights can run a few dozen extra training updates on uncensored data and strip standard refusal behavior away.

## 2. Everyday Words Before Technical Names

| Everyday Words | Technical Term | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Hosted API threat model | Black-box input access | Attackers send prompts or poisoned documents, while the defender controls system prompts, tools, and filters. |
| Released weight threat model | White-box weight access | Attackers download model weights $\theta$ and run direct gradient updates $\theta' = \text{FineTune}(\theta, D_{\text{adv}})$. |
| Hidden document hijack | Indirect RAG injection | Malicious instructions planted inside retrieved documents (Retrieval-Augmented Generation) that hijack model actions. |
| Automated security scanner | NVIDIA Garak (v0.17.1) | An offensive scanner with 50+ probe modules that tests the full deployed endpoint, including prompts, retrieval, and rails. |
| External policy filter | NeMo Guardrails | Programmable input, output, topic, and tool-permission checks enforced outside the model weights at runtime. |
| Fine-tuning resistant training | Tamper-Resistant Safeguards (TAR) | A two-stage meta-learning loop that simulates fine-tuning attacks during training so weights resist safeguard removal. |
| Normal-task accuracy cost | Benign retain-accuracy tax | The drop in everyday helpful task scores paid when hardening open weights against adversarial fine-tuning. |

## 3. Deep 5-Whys Root Cause

1. **Why do models that score well on static safety benchmarks still fail in live production apps?**
   Because base refusal training optimizes responses to known test prompts, while live apps add retrieved documents, encoding tricks, and software tools.
2. **Why do standard refusal rules collapse so quickly when model weights are released publicly?**
   Because Reinforcement Learning from Human Feedback (RLHF) and Direct Preference Optimization (DPO) suppress harmful outputs near the surface without locking out gradient updates.
3. **Why can a defender not fix every live app exploit by retraining the base model alone?**
   Because retraining is slow and cannot enforce hard external permissions on what files, databases, or APIs a tool call may touch.
4. **Why do even hardened open weights still face an ongoing arms race?**
   Because TamperBench (Feb 2026) and arXiv:2605.26526 (Oct 2026) show that adaptive and non-fine-tuning attacks can still bypass weight-level defenses.
5. **Why is this a fundamental gap? (Fundamental Limit: `incentive_or_proxy_gap`)**
   Defenders measure a static proxy, such as refusal rate on fixed prompts. Adversaries optimize directly against the real boundary using encodings, indirect injections, or weight updates.

## 4. What Actually Works (Verified Mechanisms & Tradeoffs)

Pinned evidence in `research/deep-surveys/deployment-guardrails-and-open-weight-safety.md` and `labs/lab08_deployment_guardrails_and_open_weight_safety.py` separates hosted runtime defense from open-weight defense:

- **Continuous endpoint scanning (NVIDIA Garak v0.17.1):** Runs 50+ probe modules in CI against the full deployed app. It tests system prompts, retrieval pipelines, and guardrails together to catch real exploits.
- **Layered runtime guardrails (NeMo Guardrails + tool sandboxing):** External checks enforce input, output, and tool permissions outside the 

## Source: `research/plain-guides/disaggregated-inference-and-kv-serving.md`

# Plain Guide 10: Splitting Prompt Reading from Reply Writing (Disaggregated Serving & KV Cache)

- **Pinned Source:** `research/deep-surveys/disaggregated-inference-and-kv-serving.md`
- **Pinned Source SHA-256:** `f1d559bb632b6f1dc686794fdc24d5ba59373349edc0b52ff9da35e14d8a8ea6`
- **Verification Lab:** `labs/lab06_disaggregated_inference_and_kv_serving.py`
- **Plane:** Plane 4 — Split Serving & Multi-Core Routing
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## 1. The Plain Question

Why does one user pasting a long document freeze live replies for everyone else on the same AI server?

Answering a user request has two opposite hardware phases. First, the chip reads the whole prompt at once in a heavy math burst. Second, the chip writes the reply one word piece at a time. That writing phase spends most of its time loading stored weights and saved word notes from main chip memory.

When both jobs share the same graphics chips, every new long prompt interrupts active reply streams. Every streaming user stalls while the chip finishes reading that long prompt. Meanwhile, even fast graphics chips can sit starved if a single-core host CPU router falls behind.

## 2. Everyday Words Before Technical Names

| Everyday Words | Technical Term | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Reading a full prompt | Prefill | Processing all input word pieces together in parallel; limited by chip math speed (compute-bound). |
| Writing a reply word by word | Decode | Generating one output word piece per step per active user; limited by main chip memory speed (memory-bandwidth-bound). |
| Saved word notes | Key-Value (KV) cache | Per-word summary numbers kept in chip memory (HBM) so the model avoids re-reading earlier text. |
| Wait before the first word | Time-to-First-Token (TTFT) | Milliseconds from request arrival until the user receives the first output word piece. |
| Wait between reply words | Inter-Token Latency (ITL / TPOT) | Milliseconds between consecutive output word pieces while a reply streams to the user. |
| Separate read and write pools | Disaggregated serving | Running prompt reading on dedicated prefill chips and reply writing on dedicated decode chips, linked by fast cables. |
| Direct chip-to-chip network | Remote Direct Memory Access (RDMA) | High-speed network transfer (such as 400 Gbps) that copies saved word notes between servers without host CPU stalls. |

## 3. Deep 5-Whys Root Cause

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

## 4. What Actually Works (Verified Mechanisms & Tradeoffs)

Pinned evidence in `research/deep-surveys/disaggregated-inference-and-kv-serving.md` and `labs/lab06_disaggregated_inference_and_kv_serving.py` quantifies four serving mechanisms:

- **Disaggregated prefill and decode (NVIDIA Dynamo 1.0, GA at GTC 2026):** Separates prefill workers from decode workers and transfers KV caches over RDMA. In `lab06`, baseline decode wait is **18.0 ms** per word piece, while a 16,384-token prefill takes **320.0 ms**. Splitting the pools cuts 99th-percentile wait between words (p99 ITL) by **18.8x**, from **338.0 ms** down to **18.0 ms**.
- **Network transfer breakev

## Source: `research/plain-guides/mars-muon-optimizers.md`

# Plain Guide 08: Cleaning Noisy Training Updates with Matrix Rules (MARS & Muon)

- **Pinned Source:** `research/deep-surveys/mars-muon-optimizers.md`
- **Pinned Source SHA-256:** `b4372df8983ff01a51d04eebcbea28ea7df409d16b145beed4552780508c36c8`
- **Verification Lab:** `labs/lab13_mars_muon_optimizers.py`
- **Plane:** Plane 2C — Lifetime Cost, Data Limits & Updates
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## 1. The Plain Question

Why do standard training update rules waste steps when adjusting billions of numbers in a large language model?

During training, the model reads one small batch of text at a time and computes which direction should lower its prediction error. Because each batch is only a tiny sample of all text, that error direction jumps around with random noise.

Standard rules such as Adam and AdamW treat every single stored number on its own. They scale each entry one by one without looking at the rows and columns of the full weight grid (matrix). Random batch noise forces smaller step sizes, and ignoring grid structure slows progress across linked weights.

## 2. Everyday Words Before Technical Names

| Everyday Words | Technical Term | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Error direction | Gradient | The slope telling each stored number whether to move up or down to cut prediction error. |
| Small text sample | Minibatch | A small slice of training text used to compute one approximate error direction per step. |
| Random sample jitter | Stochastic gradient noise | Step-to-step fluctuation in the error direction caused by sampling different small batches. |
| One-by-one update rule | Scalar adaptive optimizer (Adam / AdamW) | An update rule that tracks moving averages for each individual stored number separately. |
| Noise-canceling momentum | Variance reduction (MARS) | A momentum update that subtracts step-to-step batch jitter to extract a cleaner error direction. |
| Balanced grid step | Matrix orthogonalization (Muon / MARS-M) | Reshaping a weight-grid update so all independent directions in the matrix move at balanced scales. |
| Keeping the same update family | Optimizer continuity | Using the same optimizer family in full fine-tuning as in pre-training to limit forgetting. |

## 3. Deep 5-Whys Root Cause

1. **Why do standard optimizers need so many training steps to lower language-modeling loss?**
   Because high batch-to-batch error jitter forces cautious step sizes, while per-entry scaling ignores how weight grids act together.
2. **Why does error jitter stay high during large-model pre-training?**
   Because each update sees only one minibatch of text rather than the full training set.
3. **Why does scaling each weight coordinate alone miss important structure?**
   Because linear layers multiply whole matrices, so directions across rows and columns have coupled scales that single-entry averages cannot separate.
4. **Why does combining MARS with Muon speed up convergence?**
   Because MARS cancels batch-to-batch noise in the momentum signal, and Muon orthogonalizes the resulting matrix update across spectral directions.
5. **Why is this a hard mathematical limit? (Fundamental Limit: `information`)**
   Each minibatch carries a noisy estimate of the true error slope across billions of coupled weights. Variance reduction extracts cleaner signal from noisy batches, while matrix orthogonalization uses spectral structure instead of noisy per-coordinate estimates.

## 4. What Actually Works (Verified Mechanisms & Tradeoffs)

Three verified findings in `research/deep-surveys/mars-muon-optimizers.md` address minibatch noise, matrix structure, and post-training stability:

- **Variance-reduced pre-training (MARS, Yuan et al., arXiv:2411.10438v4):** Adapts variance-reduced momentum to large language model pre-training. By canceling stochastic gradient jitter across minibatches, it lowers loss faster than non-variance-reduced baselines.
- **Variance reduction plus matrix orthogonalization (MARS-M, arXiv:2510.21800, Oct 2025):** Combines MARS variance reduction with Muon matrix preconditioning. The paper proves a faster convergence rate to first-order stationary points than standard Muon and achieves lower language-modeling loss on downstream benchmarks.
- **Optimizer continuity (arXiv:2605.06654, May 2026):** Keep the pre-training optimizer family during full fine-tuning. Switching op

## Source: `research/plain-guides/moe-latent-kv-and-sparse-long-context.md`

# Plain Guide: Breaking Dense Weight Walls and Long-Context Memory Limits

- **Pinned Source:** `research/deep-surveys/moe-latent-kv-and-sparse-long-context.md`
- **Pinned Source SHA-256:** `2feb0cfb74be0ad74915f0196c230aa7de717a45da82c1dba14fb66e583df97e`
- **Verification Lab:** `labs/lab02_moe_latent_kv_and_sparse_long_context.py`
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## 1. The Plain Question

Why do standard language models run out of GPU memory on long conversations? Why does storing more knowledge slow down every single word?

A standard dense Transformer faces two hard walls. First, every output word piece (token) multiplies through every weight in its feed-forward layers. Doubling stored model weights doubles math per token.

Second, standard attention saves two lookup vectors (Keys and Values) for every past token in every layer. At 128,000 to 256,000 tokens, this saved history fills GPU main memory (HBM). That memory wall forces the server to handle fewer users at once.

---

## 2. Everyday Words Before Technical Names

| Everyday Phrase | Technical Name | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Full-network dense layer | Dense feed-forward network (FFN) | A layer where every token multiplies through all stored weights ($2N$ math steps per forward token). |
| Saved conversation memory | Key-Value cache (KV cache) | Stored Key and Value vectors from earlier tokens kept in GPU memory to speed up new token generation. |
| Standard full-head attention | Multi-Head Attention (MHA) | Attention that stores separate Key and Value vectors for every head ($2 \cdot 2 \cdot n_l \cdot n_h \cdot d_h$ bytes/token in BF16). |
| Selective expert sub-networks | Sparse Mixture-of-Experts (MoE) | Splits a dense layer into $E$ expert networks and activates only top-$k$ experts per token ($k \ll E$). |
| Compressed history vector | Multi-Head Latent Attention (MLA) | Compresses each token's Key and Value into one small shared vector ($c_t^{KV}$) before caching it. |
| Fixed-size running summary | Hybrid Mamba-Transformer | Replaces most full-attention layers with constant-size recurrent state layers and keeps only a few attention layers. |
| Penalty-free routing balance | Auxiliary-loss-free load balancing | Adjusts per-expert routing bias terms directly instead of adding a competing penalty to training loss. |

---

## 3. Deep 5-Whys Root Cause

1. **Why do dense Transformers stall or run out of memory at long contexts and large parameter counts?**
   Both their per-token math cost and their saved history memory grow linearly with scale.
2. **Why does dense model knowledge force higher per-token compute?**
   Every token passes through all parameters in a dense feed-forward network. Total parameter count directly sets math per token.
3. **Why does standard attention exhaust GPU memory at 128,000 to 256,000 tokens?**
   Exact arbitrary recall over length $L$ requires storing $O(L)$ Key and Value vectors per user. In `labs/lab02_moe_latent_kv_and_sparse_long_context.py`, one 128K-token MHA session consumes **240.0 GiB**.
4. **Why does running out of KV-cache memory hurt serving speed even for small prompts?**
   When saved history fills GPU memory, the server cannot batch many users together. Tiny batches drop below the GPU's memory-bandwidth balance point.
5. **Why can no software tweak remove these ceilings on a dense MHA architecture?**
   They enforce a fundamental `boundary_constraint`. Physical GPU memory (VRAM) and $O(L)$ exact-recall state growth set hard caps on concurrency and parameter count.

---

## 4. What Actually Works (Verified Mechanisms & Tradeoffs)

### Verified Mechanisms

- **Sparse Mixture-of-Experts (MoE):** Replaces one dense FFN with $E$ smaller experts and activates only $k$ per token. Total stored parameters grow with $E$, while active math scales only with $k$. In `labs/lab02_moe_latent_kv_and_sparse_long_context.py`, a 30B-total, 3B-active MoE cuts active math by **10.0x**. DeepSeek-V3 prevents expert collapse by adjusting per-expert bias terms instead of adding a competing training loss penalty.
- **Multi-Head Latent Attention (MLA):** Compresses Keys and Values into one low-rank vector $c_t^{KV}$ ($d_c \ll n_h d_h$). It stores only that vector and absorbs up-projection weights during serving. In `labs/lab02_moe_latent_kv_and_sparse_long_context.py` at 128K tokens, standard MHA needs *
