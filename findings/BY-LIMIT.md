# Empirical Findings Rollup — By Fundamental Limit

> Grouping findings across all 8 UC Berkeley Scalable AI themes by the **6 Fundamental Limits** reveals a deep architectural truth: **problems that look unrelated at the API layer are governed by the exact same physical law underneath.**

---

## 1. `waiting_or_movement` (Themes 1, 3, 6 — The Dominant Systems Limit)
**Unifying Principle:** *Moving bits across a memory or network boundary (HBM ↔ SRAM, GPU ↔ GPU via NVLink/InfiniBand, Prefill ↔ Decode via RDMA, or Host CPU ↔ GPU) is orders of magnitude slower than arithmetic—so hardware stalls unless movement is tiled, overlapped, or isolated.*

| Layer | Manifestation | Verified Evidence | Architectural Cure |
|---|---|---|---|
| **On-Chip Kernel (T1)** | HBM score-matrix traffic & MoE padding | 2.0 GiB/head at `L=32K`; `M=1` GEMM = 0.3% peak; 43.3% padding waste | SRAM tiling (FlashAttention 28.6× less HBM), IO overlap + tile rounding (SonicMoE 1.86×) |
| **Multi-Node Cluster (T3)** | Inter-node TP cliff & PP bubbles | `TP=8` over IB = 2.62× compute stall; `PP=8, M=8` = 46.7% bubble | Confine TP to NVLink; shard via FSDP-64; scale `M=64` (bubble → 9.9%) |
| **Serving Plane (T6)** | Prefill-decode interference & GIL router | Colocated p99 ITL = 338 ms; GIL router starves 62.5% GPU capacity | Disaggregate over 400G RDMA (p99 ITL → 18 ms); native multi-core router |

**Platform Design Rule:** Never buy faster FLOPs before measuring where bytes are waiting. Every plane must instrument **bandwidth utilization, collective overlap, RDMA transfer ratio, and host-CPU scheduler saturation** as first-class metrics.

---

## 2. `boundary_constraint` (Theme 2 — Finite HBM Capacity)
**Unifying Principle:** *GPU HBM capacity (e.g., 80–192 GiB) is a hard physical box that must simultaneously hold all total model weights (even inactive MoE experts) plus every concurrent request's KV cache.*

| Manifestation | Verified Evidence | Architectural Cure |
|---|---|---|
| **Long-Context KV Explosion** | 128K MHA KV = 240 GiB/req (0 concurrent requests fit in 40 GiB budget) | Low-rank KV compression (MLA: 8.44 GiB, 28.4×) or Mamba-Transformer hybrid (3.05 GiB) |
| **Sparse MoE VRAM Floor** | 30B-A3B cuts active FLOPs 10× but still requires 55.9 GiB VRAM for weights | Combine MoE with MLA/hybrid KV compression + high batch concurrency to amortize VRAM |

**Platform Design Rule:** Size serving hardware by **total resident weights + peak concurrent KV cache**, never by "active parameter count."

---

## 3. `sample_support` (Theme 4 — Finite Unique Information & Lifecycle Sizing)
**Unifying Principle:** *Compute cannot invent unique information that is absent from the data distribution; repeating stale tokens yields decaying marginal signal, while optimizing only for training FLOPs ignores lifetime serving volume.*

| Manifestation | Verified Evidence | Architectural Cure |
|---|---|---|
| **Training-Only Chinchilla Trap** | Ignoring 20T serving tokens picks 10B model instead of overtrained 3B model (2.16× higher lifetime compute) | Size `(N, D)` jointly for `C_train + C_inf` and test-time `pass@k` ($T^2$ scaling) |
| **Data Exhaustion / Repetition** | 8 epochs on 1T unique tokens yields 6.59T effective tokens (0.82 efficiency) | Multi-stage deduplication, quality filtering (NeMo Curator), domain mixtures (4–40T tokens) |
| **Ill-Conditioned Optimization** | Scalar GD stalls on flat singular directions (0.1492 vs 0.0083 equalized loss) | Matrix orthogonalization (Muon) + variance reduction (MARS-M) + optimizer continuity in FT |

**Platform Design Rule:** Treat **data lineage, deduplication ratio, and serving-volume forecasts** as inputs to pre-training architecture sizing.

---

## 4. `feedback_or_delay` (Themes 5 & 7 — Delayed Verification & Error Compounding)
**Unifying Principle:** *When feedback arrives only at the end of a long sequential chain (a 16K-token RLVR rollout or a 20-step agent workflow), small errors compound exponentially ($p^T$) and tail stragglers stall the entire system.*

| Layer | Manifestation | Verified Evidence | Architectural Cure |
|---|---|---|---|
| **Reasoning RLVR (T5)** | Heavy-tailed rollout stragglers & zero-variance batches | 80.2% GPU idle; 99.2% step time in inference; 66.3% zero-advantage waste at `p=0.05` | Async/capped rollouts (3.91× step speedup) + mid-difficulty curriculum (`p ≈ 0.45`) |
| **Agent Harnesses (T7)** | Open-loop $p^T$ collapse & context clutter | 20 steps at `p=0.90` → 12.2% success; 325K raw prompt tokens | Step-level deterministic verifiers (→ 88.0% success) + state compaction (40.9× fewer tokens/success) |

**Platform Design Rule:** Pull deterministic verification **as close to each step as possible**, cap tail latency asynchronously, and route failed traces directly into verifiable post-training datasets.

---

## 5. `incentive_or_proxy_gap` (Theme 8 — Static Safety Proxies vs. Real Adversaries)
**Unifying Principle:** *Defenders optimize static refusal benchmarks; adversaries optimize against the real system boundary (indirect RAG injection, encoding bypasses, tool escalation, or direct fine-tuning on open weights).*

| Manifestation | Verified Evidence | Architectural Cure |
|---|---|---|
| **Hosted App Attack Surface** | Base RLHF refusal alone leaves 37.5% average 4-vector bypass | Continuous offensive probing (Garak, 50+ modules) + runtime rails (NeMo Guardrails) + tool sandboxes (→ 1.8% bypass, 20.6× reduction) |
| **Open-Weight Weight Control** | RLHF drops to 3.6% survival at 50 FT steps; TAR holds 64.1% at 200 steps with 10.6% retain tax; 2026 adaptive bypasses persist | Separate hosted security policy from open-weight release governance; never assume weight refusal is permanent |

**Platform Design Rule:** Security is a **continuous adversarial CI/CD loop**, not a one-time alignment score.

---

## 6. `information` (Cross-Cutting Meta-Limit)
**Unifying Principle:** *Compression (tokenization, MLA latent projections, Mamba fixed-size state, context compaction) always trades exact verbatim recall for finite-memory capacity.* Every compression layer in the platform must expose an explicit **recall-vs-compression diagnostic** so exact-copy tasks (code identifiers, legal citations, financial numbers) are never silently corrupted.
