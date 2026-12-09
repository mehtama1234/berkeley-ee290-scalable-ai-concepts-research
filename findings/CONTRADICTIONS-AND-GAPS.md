# Contradictions, Tradeoffs & Where SOTA Hype Breaks

> A visionary platform is defined as much by **what it refuses to believe** as by what it ships. Below are the 6 sharpest contradictions surfaced across our 13 pinned papers, 17 Berkeley lecture decks, and 8 Zero-GPU verification labs.

---

## Contradiction 1: "Smaller Active Parameters" vs. "Real Hosting Cost" (MoE Trap)
- **The Hype:** *"Our 30B-A3B / 671B-A37B MoE only activates 3B–37B parameters, so it's as cheap to host as a tiny dense model."*
- **The Verified Reality:** Every expert weight must still reside in GPU VRAM (`55.9 GiB` for 30B-A3B in BF16, `lab02`). At batch size 1, loading sparse weights from HBM remains bandwidth-bound, and expert routing skew adds **2.31×** straggler latency.
- **Platform Implication:** Only deploy sparse MoE on high-concurrency serving tiers (or paired with MLA/hybrid KV compression) where batch size amortizes VRAM residency.

## Contradiction 2: Chinchilla Compute-Optimal ($D = 20N$) vs. Lifecycle & Test-Time ($T^2$) Optimal
- **The Hype:** *"Follow Chinchilla's 20 tokens per parameter to get the most out of your training cluster."*
- **The Verified Reality:** Chinchilla assumes **zero serving compute**. Once a model serves 20T tokens (or runs repeated test-time `pass@k` sampling), training a 3.3× smaller model for 22× more tokens/param cuts **total lifecycle compute by 2.16×** (`lab04`, Sardana et al., $T^2$ Scaling Laws Apr 2026).
- **Platform Implication:** Training budgets must be derived *backward* from forecasted serving volume and test-time sampling depth—never from training-only FLOP curves.

## Contradiction 3: "Post-Training Is an ML Algorithm Problem" vs. "99% Inference Straggler Problem"
- **The Hype:** *"Better RL loss functions (PPO vs. GRPO vs. DPO) are the main lever for reasoning models."*
- **The Verified Reality:** Post-training now exceeds **10% of pre-training compute** (DeepSeek-V3.2), and in synchronous reasoning RL, **99.2%** of step wall-clock time is spent generating autoregressive rollouts while GPUs sit **80.2% idle** waiting on the longest 16K-token straggler (`lab05`, `lecture14.txt`).
- **Platform Implication:** The RLVR trainer must be architected on top of the **disaggregated serving engine** with asynchronous rollout queues, tail capping, and mid-difficulty (`p ≈ 0.45`) curriculum filtering.

## Contradiction 4: "Fast CUDA Kernels Guarantee Fast Serving" vs. "Host-CPU GIL & Slow Network Walls"
- **The Hype:** *"Swap in FlashAttention + RadixAttention + Disaggregation and throughput automatically scales."*
- **The Verified Reality:** Two non-GPU walls kill real deployments:
  1. Disaggregating prefill/decode over 10G Ethernet takes **3,221 ms** to move a 16K KV cache—**10× slower than recomputing prefill** (`lab06`). It only wins over 400G RDMA (**80.5 ms**).
  2. In `sglang#21061`, a single-core Python GIL router capped throughput at **150 req/s** (**62.5%** GPU starvation) while vLLM's multi-core path hit **363.8 req/s**.
- **Platform Implication:** Mandate **400G+ RDMA** for disaggregated pools and build the serving control plane / request router in a **non-GIL native runtime** (Rust/C++/Go).

## Contradiction 5: "256K–1M Context Windows" vs. "Coherence Decay & $p^T$ Collapse"
- **The Hype:** *"Just pass the entire codebase, full logs, and every past tool trace into the 256K context window."*
- **The Verified Reality:** Long-running agents lose coherence as raw clutter fills the window (Anthropic Mar 2026), and over 20 unverified steps at `p=0.90`, success collapses to **12.2%** (`lab07`). State compaction + step-level verification lifts success to **88.0%** and cuts tokens per successful task by **40.9×**.
- **Platform Implication:** Treat context windows as **scarce, actively compacted L1 cache**, never as an append-only log store.

## Contradiction 6: "Aligned Model Weights" vs. "Real Production & Open-Weight Security"
- **The Hype:** *"Our model passed 99% of refusal benchmarks, so it is safe to deploy and release."*
- **The Verified Reality:** Hosted apps face indirect RAG injection, encoding bypasses, and tool escalation (**37.5%** base bypass → **1.8%** only after Garak + NeMo Guardrails + tool sandboxing, `lab08`). For open weights, standard refusal drops to **3.6%** survival after 50 fine-tuning steps; even meta-learned TAR (ICLR 2025) pays a **10.6%** benign retain-accuracy tax and still faces 2026 adaptive bypasses (`TamperBench`, `arXiv:2605.26526`).
- **Platform Implication:** Enforce **defense-in-depth outside the weights** for every hosted app and treat open-weight release safety as an unsolvable-by-weights-alone governance boundary.
