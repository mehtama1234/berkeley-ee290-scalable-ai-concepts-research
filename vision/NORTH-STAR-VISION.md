# Platform Visionary: AetherStack — The First-Principles Unified AI Platform

> **Thesis:** Modern AI infrastructure fails at the **seams**. Organizations build pre-training clusters, RL post-training pipelines, inference serving fleets, agent harnesses, and security scanners as five disconnected silos—and pay a **2× to 40× compounding tax** at every handoff.
>
> **AetherStack** is a visionary, first-principles AI Platform Architecture that unifies all five planes into a single **closed-loop compounding flywheel**, where every product plane is explicitly engineered to break one of the **6 Fundamental Physical & Economic Limits** verified in UC Berkeley Scalable AI (EE 290/194, Fall 2026) and our 13 pinned frontier papers.

---

## 1. The 5 Unified Product Planes (North Stars, SOTA Bets & Kill Criteria)

### Plane 1: Silicon-Aware Kernel & Model Runtime (*"Zero Idle Tensor Cores, Zero Bloated KV"*)
- **Fundamental Limits Attacked:** `waiting_or_movement` & `boundary_constraint`
- **Themes Anchored:** T1 (`roofline-io-and-kernel-tiling`), T2 (`moe-latent-kv-and-sparse-long-context`)
- **Verified SOTA Stack:**
  - Roofline-guided kernel autotuning & SRAM-tiled exact attention (FlashAttention: **28.6×** HBM reduction at 32K).
  - IO-overlapped MoE kernels + tile-aware token rounding (SonicMoE, ICLR 2026: **45%** less activation memory, **1.86×** Hopper throughput, **43.3%** padding waste eliminated).
  - Low-rank KV compression (DeepSeek-V3 MLA: **28.4×** KV reduction at 128K) & Hybrid Mamba-Transformer state compression (Nemotron 3 Nano: **3.05 GiB** at 128K).
- **North-Star KPIs:** Sustained MFU `>= 55%` on dense & MoE; `>= 10×` concurrent 128K sessions per 80 GiB GPU vs. MHA baseline.
- **Disproof / Kill Criterion:** Do not deploy MoE on single-user low-batch tiers where resident VRAM (`55.9 GiB` for 30B-A3B) cannot be amortized across concurrent requests.

### Plane 2: Lifecycle-Optimal Training Fabric (*"Optimize Lifetime Cost, Not Training-Only FLOPs"*)
- **Fundamental Limits Attacked:** `waiting_or_movement` & `sample_support`
- **Themes Anchored:** T3 (`multi-dimensional-parallelism-and-communication`), T4 (`pretraining-data-scaling-and-matrix-optimizers`)
- **Verified SOTA Stack:**
  - **Serving-Backward Sizing Engine:** Jointly optimizes `(N, D, k)` for `C_train + C_inf` and test-time `pass@k` ($T^2$ Scaling Laws Apr 2026 + Sardana et al.: **2.16×** lifecycle compute saving at 20T serving tokens).
  - **Topology-Aware 5D Parallelism Orchestrator:** Enforces `TP` strictly inside NVLink nodes (`2.09 ms` vs. `18.79 ms` InfiniBand cliff), FSDP/ZeRO-3 sharding (`1,043 → 16.3 GiB/GPU`), and `M >> PP` microbatching (`46.7% → 9.9%` bubble), wrapped with automated straggler ejection & fast checkpointing.
  - **Data-Support & Matrix-Optimizer Engine:** Multi-stage deduplication (tracking repetition decay across 4–40T tokens) + Muon / MARS-M variance-reduced matrix preconditioning with optimizer continuity into fine-tuning.
- **North-Star KPIs:** Cluster effective goodput `>= 88%` across 1,000+ GPUs; verified lifecycle $/unit-quality beating Chinchilla baseline by `>= 2×`.
- **Disproof / Kill Criterion:** Fall back to Chinchilla-balanced `D ≈ 20N` when forecasted serving demand is negligible (`D_inf << D_train`, e.g., internal one-off research models).

### Plane 3: Rollout-Native Post-Training & Verifier Studio (*"Turn Reasoning RL Into a Straggler-Free Verifier Factory"*)
- **Fundamental Limit Attacked:** `feedback_or_delay`
- **Themes Anchored:** T5 (`posttraining-rlvr-and-reasoning-inference`)
- **Verified SOTA Stack:**
  - **Async Rollout Engine:** Built directly on Plane 4's disaggregated inference workers with dynamic length capping + continuous prompt refill—eliminating the **80.2%** synchronous GPU idle tax (`lab05`, **3.91×** step speedup).
  - **Curriculum Difficulty Router:** Continuously tracks per-prompt pass rate `p` and prioritizes the informative middle band (`0.2 <= p <= 0.8`), eliminating **66.3%** zero-advantage GRPO group waste.
  - **Sandboxed Verifier Marketplace (NeMo Gym Pattern):** Plug-in deterministic checkers for code, math, SQL, API tool calls, and GUI environments (modeled on Nemotron 3 Nano's `11.1 → 47.4` OSWorld jump).
- **North-Star KPIs:** Rollout GPU idle fraction `< 15%`; zero-advantage group waste `< 10%`; verifiable pass@1 lift per 1K GPU-hours.
- **Disproof / Kill Criterion:** Never apply RLVR blindly to subjective domains lacking a cheat-proof verifier; route those to hybrid rubric/preference pipelines with strict reward-hacking monitors.

### Plane 4: Disaggregated SLO Serving Plane (*"Predictable TTFT & ITL at Any Context Length"*)
- **Fundamental Limit Attacked:** `waiting_or_movement`
- **Themes Anchored:** T6 (`disaggregated-inference-and-kv-serving`)
- **Verified SOTA Stack:**
  - **RDMA Prefill-Decode Disaggregation (NVIDIA Dynamo 1.0):** Dedicated compute-bound prefill pool + memory-bandwidth-bound decode pool with 400G+ RDMA KV transfer (**18.8×** p99 ITL reduction: `338 ms → 18 ms`, `lab06`).
  - **Hybrid Paged + Radix Prefix KV Fabric:** Virtualized KV pages (vLLM) + radix prefix trees (SGLang) for multi-turn/agentic prefix reuse.
  - **Native Non-GIL Control Plane (Rust/C++/Go):** Eliminates the Python GIL single-core router ceiling observed in `sglang#21061` (**62.5%** GPU starvation eliminated).
- **North-Star KPIs:** p99 ITL `<= 25 ms` under mixed 1K–128K traffic; host-CPU control-plane utilization `< 50%` at peak GPU saturation; RDMA KV transfer `< 25%` of prefill time.
- **Disproof / Kill Criterion:** Auto-collapse to colocated serving when median prompt length `< 128` tokens or when cluster interconnect lacks RDMA (`< 100 Gbps`).

### Plane 5: Verified Agent Harness & Continuous Security OS (*"Turn $p^T$ Collapse Into Auditable, Defended Workflows"*)
- **Fundamental Limits Attacked:** `feedback_or_delay` & `incentive_or_proxy_gap`
- **Themes Anchored:** T7 (`context-engineering-and-harness-design`), T8 (`deployment-guardrails-and-open-weight-safety`)
- **Verified SOTA Stack:**
  - **Context Compaction Engine:** Treats the context window as a curated L1 cache—pruning raw logs into verified state checkpoints (**6.5×** fewer prompt tokens over 20 steps, `lab07`).
  - **Deterministic Step-Verification Harness:** Wraps every agent turn in sandboxed execution + schema/unit-test checks + bounded local retries (lifting 20-step success **12.2% → 88.0%** and cutting tokens per successful task **40.9×**, `lab07`).
  - **Continuous Security Loop (Garak + NeMo Guardrails):** Automated 50+ module offensive scanning in CI/CD against the *full* RAG + tool stack, paired with programmable runtime input/output/tool rails (**20.6×** residual bypass reduction: `37.5% → 1.8%`, `lab08`) and explicit governance gates for open-weight releases (accounting for TAR's **10.6%** retain-accuracy tax and 2026 adaptive bypasses).
- **North-Star KPIs:** End-to-end multi-step task completion `>= 85%`; total tokens per *successful* task; zero unpatched Garak critical hits in production.
- **Disproof / Kill Criterion:** Bypass heavy verification loops on single-turn (`T=1`) low-risk queries where extra latency adds cost without error-compounding benefit.

---

## 2. The 3 Cross-Plane Compounding Flywheels

```mermaid
flowchart LR
    P4["Plane 4: Disaggregated Serving Plane"] -->|"1. Live Traffic, Prefix & Cost Telemetry"| P2["Plane 2: Lifecycle-Optimal Training Fabric"]
    P2 -->|"Overtrained MLA/MoE Checkpoints"| P1["Plane 1: Silicon-Aware Kernel Runtime"]
    P1 -->|"High-MFU Kernels (FlashAttn + SonicMoE)"| P4
    P4 -->|"2. Async Straggler-Free Rollout Capacity"| P3["Plane 3: Rollout-Native Post-Training Studio"]
    P3 -->|"RLVR-Specialized Reasoning Weights"| P4
    P4 -->|"Low-Latency Inference"| P5["Plane 5: Verified Agent Harness & Security OS"]
    P5 -->|"3. Harness Verifier Failures + Garak Exploits"| P3
```

1. **Flywheel 1 (Serving Telemetry → Lifecycle Sizing):** Plane 4's real token volume, context-length distribution, and prefix-hit ratio continuously compute the exact $T^2$ overtraining target `(N*, D*)` and MLA/hybrid ratio for Plane 2's next pre-training run.
2. **Flywheel 2 (Shared Inference Engine → Rollout-Native RLVR):** Plane 3 never builds a separate slow rollout stack—it leases elastic decode capacity from Plane 4's disaggregated serving pool with live weight-delta streaming, turning idle off-peak serving GPUs into async RLVR rollout workers.
3. **Flywheel 3 (Production Harness & Security Hits → Verifiable RLVR Data):** Every step failure caught by Plane 5's deterministic harness and every exploit surfaced by Garak probes becomes a **high-signal, mid-difficulty verifiable task** fed directly back into Plane 3's RLVR curriculum and Plane 5's runtime guardrails.

---

## 3. Three-Horizon Execution Roadmap
- **Horizon 1 (Ship Now — Verified SOTA Consolidation):** Unify all 13 pinned papers, 8 Zero-GPU physics/economics labs, and the 5-Plane Visionary into a live **AetherStack Architecture & Tradeoff Workbench** (FastAPI backend + React/TS frontend) so engineers can simulate every hardware/serving/RLVR/harness tradeoff before spending a dollar of GPU compute.
- **Horizon 2 (Cross-Plane Co-Design):** Wire live telemetry connectors (Prometheus/eBPF/NCCL/vLLM/Dynamo metrics) into the 5-Plane control plane so breakpoint alerts (e.g., GIL saturation, RDMA cliff, zero-advantage GRPO collapse) trigger automated topology/routing adjustments.
- **Horizon 3 (Berkeley L26–L28 Research Greenfields):** Extend the platform to next-generation accelerators (Blackwell/Rubin/LPX-class inference chips), verifier-free self-evolution, and joint hardware-algorithm test-time compute co-design.
