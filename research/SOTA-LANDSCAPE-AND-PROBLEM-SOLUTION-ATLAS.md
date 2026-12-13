# Scalable AI Research Landscape & Problem-Solution Atlas

> **Evidence boundary:** Every topic, subtopic, equation, and quantitative figure below is pinned to local files in this repository (`research/deep-surveys/`, `mml/`, `labs/lab01`–`lab13`, `site/unit-1.html`–`unit-8.html`, and `data/exports/lab-verification-results.json`). All 12 MML packets remain `draft_awaiting_meaning_review` (`claims_allowed: false`). Lab numbers are fixed-input Zero-GPU model calculations, not live multi-node cluster measurements. All external identity, data-rights, custody, held-out execution, and production authorization gates remain `false`.

---

## 1. Master Taxonomy: 5 Planes, 8 Course Units, 12 Surveys, 13 Deterministic Labs

| Plane | Illustrated Course Unit (Static Site) | Deep Research Question ("Why?") | Core Topics & Subtopics | Fundamental Limit | Verified Surveys (`sha256` prefix) & Labs |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Plane 1: Silicon-Aware Runtime & Kernel Tiling** | `site/unit-1.html` — *Why does a fast chip sit waiting?* | Why do fast GPUs run at under 1% of peak math speed on small batches, and why do fused tiled kernels cut memory traffic without changing math? | Roofline ridge point, HBM vs. SRAM bandwidth, FlashAttention tiling, grouped-GEMM padding waste, SonicMoE tile-aware rounding & IO overlap | `waiting_or_movement` | `roofline-io-and-kernel-tiling.md` (`af0f6422`), `sonicmoe-io-tile-roofline.md` (`41b515df`); `lab01`, `lab10` |
| **Plane 2: Memory-Bounded Sparse Architecture & 5D Training** | `site/unit-2.html` — *Why can a smaller model still fill the memory?* | Why does long-context KV cache exhaust VRAM faster than weights, and how do latent KV compression and sparse experts decouple compute from memory? | MHA vs. GQA vs. Multi-Head Latent Attention (MLA), hybrid sliding-window/linear attention, fine-grained MoE, auxiliary-loss-free load balancing, FP8 scaling | `boundary_constraint`, `waiting_or_movement` | `moe-latent-kv-and-sparse-long-context.md` (`2feb0cfb`), `deepseek-v3-mla-moe-fp8.md` (`8517f0f9`); `lab02`, `lab11` |
| **Plane 2: 5D Parallelism & Interconnect Economics** | `site/unit-3.html` — *Why can more machines make training slower?* | Why does splitting one layer across nodes stall on network latency, and how do sharding and microbatching trade memory against bubbles? | Static optimizer/weight state, Data Parallel vs. FSDP/ZeRO sharding, Tensor Parallelism (NVLink vs. InfiniBand), Pipeline Parallelism bubbles, Expert Parallelism | `waiting_or_movement`, `boundary_constraint` | `multi-dimensional-parallelism-and-communication.md` (`cde78e98`); `lab03` |
| **Plane 2: Pre-Training Scaling, Data & Matrix Optimizers** | `site/unit-4.html` — *Why do teams train smaller models for longer?* | Why does training-only scaling (Chinchilla) misprice models served trillions of times, why does repeated data lose value, and why do matrix optimizers beat scalar updates? | Inference-aware lifecycle scaling, Beyond-Chinchilla T² test-time trade-offs, epoch repetition decay, matrix preconditioning (Muon, MARS / MARS-M variance reduction), W4A16 quantization vs. test-time search | `sample_support`, `information`, `boundary_constraint` | `pretraining-data-scaling-and-matrix-optimizers.md` (`4d3ffa9f`), `beyond-chinchilla-t2-scaling.md` (`bdc0830f`), `mars-muon-optimizers.md` (`b4372df8`); `lab04`, `lab09`, `lab12`, `lab13` |
| **Plane 3: Asynchronous Reasoning Post-Training (RLVR)** | `site/unit-5.html` — *Why is teaching a model to reason mostly a waiting problem?* | Why do synchronous RL rollouts leave 80%+ of GPUs idle waiting for the longest trace, and why do extreme prompts produce zero learning signal in group-relative RL? | Verifiable-reward RL (RLVR), rollout tail-latency stragglers, sync vs. async/capped rollouts, GRPO zero-advantage collapse, mid-difficulty curriculum scheduling, off-peak GPU leasing | `waiting_or_movement`, `feedback_or_delay`, `sample_support` | `posttraining-rlvr-and-reasoning-inference.md` (`69de355e`); `lab05` |
| **Plane 4: Disaggregated Serving & Non-GIL Control** | `site/unit-6.html` — *Why does one long prompt make everyone else's chat stutter?* | Why does prompt-reading stall every active reply on a shared GPU, when does KV-transfer bandwidth break disaggregation, and why does a single-threaded Python router starve GPUs? | Prefill-Decode disaggregation, inter-token latency (ITL) tail spikes, 400G RDMA vs. 10G Ethernet KV transfer, radix prefix-cache affinity, non-GIL Go routing, interactive preemption, shadow mirroring | `waiting_or_movement`, `boundary_constraint` | `disaggregated-inference-and-kv-serving.md` (`f1d559bb`); `lab06`; `services/router-go/` |
| **Plane 5: Agent Harness Compaction & Verification** | `site/unit-7.html` — *Why does a long agent job fail when each step is usually right?* | Why does 90% per-step reliability drop to 12.2% over 20 open-loop steps, and why does feeding raw tool logs into every turn multiply cost and distraction? | Compounding error math ($p^T$), test-verified retry loops, structured context compaction, full retry-attributed cost accounting, shadow circuit breakers | `feedback_or_delay`, `information` | `context-engineering-and-harness-design.md` (`d874ea5f`); `lab07`; `app/backend/shadow_evaluator.py` |
| **Plane 5: Layered Safety, Tamper Resistance & Custody** | `site/unit-8.html` — *Why is a model's refusal not enough to keep it safe?* | Why does a single refusal layer fail against encoding, indirect prompt injection, and open-weight fine-tuning, and why do local hashes not prove external audit custody? | Layered runtime guardrails (jailbreak, encoding, indirect RAG quarantine, tool allowlists), Tamper-Attack Resistance (TAR) vs. benign accuracy tax, WORM Object-Lock & KMS custody contracts | `incentive_or_proxy_gap`, `boundary_constraint` | `deployment-guardrails-and-open-weight-safety.md` (`d40f3ec5`); `lab08`; `services/guardrails/`, `services/audit_retention/` |

---

## 2. Plane-by-Plane Research Problems, Solution Approaches & Breakpoints

### Plane 1 — Silicon-Aware Runtime & Kernel Tiling
- **Subtopics:** Roofline arithmetic intensity, HBM-to-SRAM data movement, FlashAttention online-softmax tiling, MoE grouped-GEMM padding waste, SonicMoE tile-aware token rounding and memory-compute overlap.
- **Core research problem:** Modern accelerators execute math orders of magnitude faster than they can move bytes from main GPU memory (HBM). In `lab01`, an H100's ridge point is **295.2 FLOP/byte**: at batch size `M = 1`, GEMM utilization drops to **0.3%** because the chip sits waiting for weights; naive single-head attention at 32k tokens materializes a **2.0 GiB** score matrix in HBM; and MoE grouped GEMMs waste **43.3%** of tile compute on zero-padding (`lab01`) or **9.86%** padded tokens (`lab10`).
- **Solution approaches:**
  1. **Tiled fused attention (FlashAttention):** Keep `Q/K/V` blocks in fast on-chip SRAM and maintain running softmax statistics instead of writing the full $N \times N$ score matrix to HBM (**28.6×** HBM traffic reduction in `lab01`).
  2. **Tile-aware token rounding & IO overlap (SonicMoE):** Round expert token counts to hardware tile boundaries and overlap weight/activation movement with compute, raising tile utilization from **90.14% → 98.46%** and cutting activation memory by **45.0%** (`lab10`, **1.77×** grouped-GEMM compute reduction in `lab01`).
- **Where the solution breaks (disproof condition):** If a workload is already compute-bound at large batch (`M >= 1024`, 100% utilization in `lab01`) or sequence length is short enough that score matrices fit in L2/SRAM, extra tiling complexity yields zero wall-clock gain.

---

### Plane 2 — Memory-Bounded Sparse Architecture, 5D Parallelism & Training Scaling
- **Subtopics:**
  - *Memory & sparsity:* Multi-Head Attention (MHA) vs. Grouped-Query Attention (GQA) vs. Multi-Head Latent Attention (MLA), hybrid attention, fine-grained MoE routing skew, auxiliary-loss-free expert balancing, FP8 training.
  - *Distributed execution:* Data Parallelism (DP), FSDP/ZeRO sharding, Tensor Parallelism (TP), Pipeline Parallelism (PP), Expert Parallelism (EP).
  - *Scaling laws & optimizers:* Chinchilla compute-optimal scaling, inference-aware lifecycle scaling, Beyond-Chinchilla T² test-time scaling, multi-epoch repetition decay, matrix-preconditioned optimizers (Muon, MARS / MARS-M), W4A16 quantization vs. test-time pass@k co-design.
- **Core research problems:**
  1. **Long-context KV explosion & MoE memory/skew:** At 128k context, standard MHA KV cache consumes **240.0 GiB** (`lab02`, **0** concurrent sessions in 40 GiB KV budget). Sparse MoE cuts active FLOPs **10.0×** (30B total / 3B active), but all **55.9 GiB** of weights still sit in VRAM, and imbalanced routing creates a **2.31×** straggler slowdown (`lab02`). Auxiliary balancing penalties fight the language-modeling objective (`0.16` residual error in `lab11`).
  2. **Interconnect & pipeline stalls:** A 70B model holds **1,043.1 GiB** of static training state (`lab03`). Running 8-way TP over InfiniBand takes **18.79 ms** of communication against **7.17 ms** of layer compute (**2.62×** stall ratio), whereas NVLink takes **2.09 ms**. Small microbatch counts (`M = 8` on PP=8) waste **46.7%** of time in pipeline bubbles.
  3. **Training-only scaling blindness & optimizer ill-conditioning:** Optimizing only pre-training FLOPs (Chinchilla `D/N ≈ 69.9` at 10B in `lab04`) ignores 20T+ serving tokens. Repeating 1T unique tokens for 8 epochs yields only **6.59T** effective tokens (`0.82` efficiency in `lab04`). Scalar step sizes stall along flat curvature directions (`0.1492` vs. `0.0083` loss in `lab04`).
- **Solution approaches:**
  1. **Latent KV & hybrid sparsity:** MLA compresses KV cache **28.4×** (`8.44 GiB` at 128k in `lab02`; **56.89×** / `2.145 GiB` at 32k in `lab11`), and hybrid attention reaches `3.05 GiB` (**13** concurrent 128k sessions). Auxiliary-loss-free bias updates cut residual objective error from `0.16` to `3e-6` (`lab11`).
  2. **Topology-matched 5D parallelism:** Keep TP strictly inside NVLink nodes, shard static state across 64 GPUs with FSDP (**16.3 GiB/GPU**, fits 80 GiB in `lab03`), and scale microbatches (`M = 64`) to shrink PP bubbles to **9.9%**.
  3. **Inference-aware & test-time scaling + matrix optimizers:** Over-train smaller models (`3B` at `D/N = 1560.2` saves **2.16×** total lifecycle compute in `lab04`; `8B @ 15T` beats `70B @ 20N` by **1.15×** total lifecycle compute in `lab12`). Pair W4A16 quantization (raising interactive batch utilization from **21.7% → 86.7%**) with compact-model pass@k verification (**12.9×** lower cost per verified success in `lab09`, dropping to **60.3%** proxy pass rate if verifier noise rises). Use variance-reduced / matrix-equalized updates (MARS-M, Muon: `lab04`, `lab13`).
- **Where the solutions break:** Over-training loses its advantage if total lifetime serving demand is low (`<= 0.1T` tokens in `lab04`); TP across slow inter-node links stalls immediately; compact pass@k loses its cost edge if attempt cost ratio exceeds the verifier's precision gain (`lab09`).

---

### Plane 3 — Asynchronous Reasoning Post-Training (RLVR)
- **Subtopics:** Verifiable-reward RL (code/math tests), long-tail reasoning rollouts, synchronous barrier stalls, GRPO zero-advantage collapse, mid-difficulty curriculum filtering, off-peak GPU leasing.
- **Core research problem:** In synchronous RLVR, every GPU in a batch waits for the single longest chain-of-thought trace before the gradient step begins. In `lab05`, a `16,000`-token straggler against a `3,172.5`-token mean leaves GPUs **80.2% idle**, with rollouts consuming **99.2%** of wall-clock step time. Meanwhile, in group-relative RL (`G = 8`), prompts that almost always fail (`p = 0.05`) produce **66.3%** zero-advantage groups with zero learning signal.
- **Solution approaches:**
  1. **Length-capped & asynchronous rollout engines:** Cap or decouple rollout generation from weight updates, raising utilization to **55.3%** and delivering a **3.91×** step speedup (`lab05`).
  2. **Mid-difficulty curriculum prioritization:** Route RLVR compute toward prompts near `p ≈ 0.45`, cutting zero-advantage group waste from **66.3% → 1.0%** (`lab05`), and lease spare serving GPUs only when interactive queues are empty (`services/orchestrator/` + `services/router-go/`).
- **Where the solution breaks:** Excessive policy staleness in async rollouts destabilizes updates, and missing/noisy verifiers turn RLVR into reward hacking (`incentive_or_proxy_gap`).

---

### Plane 4 — Disaggregated Serving, KV-Cache Scheduling & Non-GIL Control
- **Subtopics:** Prefill vs. decode compute profiles, head-of-line blocking, 400G RDMA vs. 10G Ethernet KV handoff, radix prefix-cache affinity, non-GIL Go data-plane routing, W3C `traceparent` tracing, real SSE TTFT/TPOT accounting, non-blocking shadow mirroring, vLLM/SGLang telemetry adaptation.
- **Core research problem:** Prompt-reading (prefill) is compute-heavy and runs in one burst, while token-writing (decode) is memory-bandwidth-bound and latency-sensitive. Sharing one GPU causes a 320 ms prefill burst to spike active users' p99 inter-token latency from **18.0 ms → 338.0 ms** (`lab06`). Separately, a single-core Python GIL router starves downstream GPUs by **62.5%** (`lab06`).
- **Solution approaches:**
  1. **Prefill-Decode disaggregation over fast fabrics:** Split prefill and decode pools over 400G RDMA (**80.5 ms** KV transfer for 16k tokens, cutting p99 ITL **18.8×** to **18.0 ms** in `lab06`).
  2. **Auto-collapse on slow links + non-GIL Go router:** Automatically collapse back to colocated mode when link bandwidth drops (10G Ethernet takes **3,221.2 ms**, breaking disaggregation in `lab06`). Run radix prefix-cache routing, live atomic interactive preemption of RLVR leases, W3C `traceparent` propagation, SSE token/TTFT/TPOT accounting, and non-blocking shadow mirroring in Go (`services/router-go/`, **2.43×** throughput over GIL routing in `lab06`, >97k–100k local mock routes/sec in `go test -race`).
- **Where the solution breaks:** Disaggregation hurts latency whenever prompts are tiny (<1 ms prefill) or interconnect bandwidth cannot move the KV cache faster than recomputing prefill (`kv_transfer_ms > prefill_ms`).

---

### Plane 5 — Agent Harness Compaction, Verification & Layered Deployment Safety
- **Subtopics:** Multi-step error compounding, deterministic test-verified retry loops, context compaction, full retry-attributed cost evaluation with Wilson 95% CIs & reversible circuit breakers, 4-layer runtime guardrails, open-weight tamper resistance (TAR), tenant-scoped OIDC review, WORM Object-Lock & KMS custody contracts.
- **Core research problems:**
  1. **Compounding failures & context bloat:** At 90% per-step reliability, a 20-step open-loop agent succeeds only **12.2%** of the time ($0.9^{20}$), while replaying raw logs burns **325,000** prompt tokens (`lab07`).
  2. **Single-layer refusal bypasses & open-weight fragility:** Base refusal alone suffers **37.5%** average bypass across jailbreak, encoding, indirect RAG injection, and tool-misuse probes (`lab08`). For open-weight releases, standard RLHF refusal collapses to **3.6%** survival after just 50 fine-tuning steps (`lab08`).
  3. **Unattributed retries & local-only audit logs:** Reporting only winning-attempt token cost hides retry and guardrail-blocked spend; local SQLite hashes alone cannot prove external durability or prevent rollback.
- **Solution approaches:**
  1. **Verified retry harnesses + structured compaction:** Pair deterministic test verifiers with rolling state compaction, lifting 20-step task success **7.24×** (**12.2% → 88.0%**), cutting prompt tokens **6.5×** (`325k → 50k`), and reducing cost per verified success **40.9×** (`lab07`).
  2. **Retry-attributed shadow evaluation & reversible circuit breakers:** Attribute full retry + blocked-attempt cost with Wilson 95% confidence intervals and trip automatic rollback recommendations when TTFT, cost multiplier, guardrail block rate, or error budgets breach (`app/backend/shadow_evaluator.py`).
  3. **Layered runtime guardrails + TAR + WORM/KMS custody contracts:** Stack input, encoding, indirect-RAG quarantine, and tool-allowlist checks to cut hosted bypass **20.6×** (**37.5% → 1.8%** in `lab08`; `services/guardrails/`). For open weights, Tamper-Attack Resistance preserves **64.1%** survival at 200 fine-tuning steps at a **10.6%** benign accuracy tax (`lab08`). Enforce monotonic create-only checkpoint publication and KMS-signed envelopes via `services/audit_retention/custody_adapters.py` while keeping all external durability/production gates `false` until real owner-provisioned custody exists.
- **Where the solutions break:** If tasks are single-step (`T = 1`) or lack an objective verifier, retry loops add cost without reliable error detection; for open weights, no weight-level defense provides an absolute guarantee against arbitrary white-box retraining.

---

## 3. Three-Lens Reality Check (Where Hype Diverges From First Principles)

Full contradiction entries are maintained in `findings/CONTRADICTIONS-AND-GAPS.md` and `findings/BY-LIMIT.md`. Five recurring gaps span the stack:
1. **Peak TFLOPS vs. Memory Roofline:** Lab headlines quote peak dense FLOPs, but small-batch interactive decoding sits deep in the memory-bound regime (`0.3%` utilization at `M = 1`).
2. **Active MoE FLOPs vs. Total VRAM & Routing Skew:** Cutting active FLOPs 10× does not cut static weight VRAM, and skewed expert loads create straggler ceilings.
3. **Training-Only Chinchilla vs. Serving-Lifetime Compute:** A model that looks optimal at training end can cost >2× more over a 20T-token serving lifetime than a smaller over-trained model.
4. **Disaggregation Everywhere vs. Fabric Bandwidth:** Splitting prefill and decode speeds up serving 18.8× on 400G RDMA, yet fails catastrophically on 10G Ethernet.
5. **Model Refusal & Local Hashes vs. System-Level Safety & Custody:** Refusal alone is bypassed 37.5% of the time in synthetic probes, and local self-signed hashes never substitute for independently administered WORM custody, real enterprise OIDC, and owner-reviewed held-out trials.

---

## 4. Verification & Gate Status

- **Static Course Site (`site/`):** All 8 illustrated, plain-language units (`site/unit-1.html`–`unit-8.html`), `site/index.html`, and `site/sources.html` rebuilt from `signal-desk-ui` (`cca78029`), passing 65/65 kit quality/plain-language/visual/axe tests and 40/40 Playwright checks.
- **Live Operator Workbench (`app/frontend/` + `app/backend/`):** Surfaces all 13 papers, 13 deterministic Zero-GPU labs (`lab01`–`lab13`), 12 MML packets (`draft_awaiting_meaning_review`, `claims_allowed: false`), 36 NotebookLM files, interactive Flywheel/Tradeoff/Learning/Atlas views, and tenant-scoped review workflows.
- **Production & External Gates:** `data_rights_authorized`, `held_out_execution_authorized`, `external_durability_verified`, `anti_rollback_verified`, and `production_authorized` remain strictly `false` pending real external owner evidence.
