# Empirical Findings Rollup — By Theme & Subtheme

> Synthesizes verified numbers from `raw-material/auto-ingested/` (17 Berkeley EE 290/194 PDFs), `raw-material/frontier-sources/` (8 primary dossiers), `papers/catalog.json` (13 primary works), and `data/exports/lab-verification-results.json` (8 deterministic Zero-GPU labs).

---

## Theme 1: Roofline, FlashAttention & SonicMoE Kernel Tiling (`roofline-io-and-kernel-tiling`)
- **Subtheme 1.1 — Roofline & Arithmetic Intensity:** H100 BF16 ridge point sits at **295.2 FLOP/byte** (`989 TFLOP/s` ÷ `3.35 TB/s`). A `4096×4096` BF16 GEMM at `M=1` achieves **0.3%** of peak FLOP/s (`memory_bound`), whereas `M=1024` hits **100.0%** (`compute_bound`) (`lab01`).
- **Subtheme 1.2 — SRAM Tiling (FlashAttention):** At $L=32{,}768$ in BF16, a single head's attention score matrix takes **2.0 GiB** (`lecture6.txt` Page 3). SRAM tiling + online softmax cuts HBM traffic by **28.6×** (`lab01`).
- **Subtheme 1.3 — MoE Kernel IO & Tile Rounding (SonicMoE, ICLR 2026):** Overlapping HBM IO with compute and rounding routed token counts cuts activation memory by **45%**, raises Hopper throughput **1.86×** over ScatterMoE (**213B tok/day on 64 H100s** vs. **225B on 96 H100s**), beats DeepGEMM **25% fwd / 15% bwd** on Blackwell, and eliminates **43.3%** Grouped GEMM padding waste (**1.77×** tile-compute reduction in `lab01`, **1.16×** empirical Hopper kernel speedup under high sparsity).

## Theme 2: MoE, Latent KV (MLA) & Sparse Long-Context (`moe-latent-kv-and-sparse-long-context`)
- **Subtheme 2.1 — KV-Cache Capacity Wall:** At 128K context (`60 layers, 64 heads, d=128, BF16`), MHA requires **240.0 GiB/request** (0 requests fit in a 40 GiB KV budget), GQA-8 requires **30.0 GiB**, MLA compresses to **8.44 GiB** (**28.4×** reduction, 4 concurrent requests), and Hybrid Mamba-Transformer drops to **3.05 GiB** (13 concurrent requests) (`lab02`).
- **Subtheme 2.2 — Sparse Active FLOPs vs. Total VRAM:** A 30B-A3B MoE (Nemotron 3 Nano class) cuts active FLOPs **10.0×** while still occupying **55.9 GiB** of BF16 VRAM; skewed expert routing produces **2.31×** straggler slowdown (`lab02`).
- **Subtheme 2.3 — Auxiliary-Loss-Free Balancing & Hybrid Throughput:** DeepSeek-V3 avoids quality loss from auxiliary balancing penalties via bias nudging; Nemotron 3 Nano Omni reaches **256K context** with up to **9×** higher throughput than Qwen3-Omni at matched interactivity.

## Theme 3: 5D Parallelism & Interconnect Economics (`multi-dimensional-parallelism-and-communication`)
- **Subtheme 3.1 — Static Training Memory Sharding:** A 70B mixed-precision AdamW model requires **1,043.1 GiB** static state (impossible on 80 GiB GPUs under pure DP); 64-way FSDP/ZeRO-3 cuts per-GPU state to **16.3 GiB** (`lab03`).
- **Subtheme 3.2 — NVLink vs. InfiniBand Cliff:** Running `TP=8` inside an NVLink node takes **2.09 ms** per layer vs. **7.17 ms** compute (overlapable), whereas crossing inter-node InfiniBand jumps to **18.79 ms** (**2.62×** compute stall) (`lab03`).
- **Subtheme 3.3 — Pipeline Bubbles & Cluster Goodput:** For `PP=8`, scaling microbatches from `M=8` to `M=64` cuts 1F1B bubble overhead from **46.7%** to **9.9%** (`lab03`). DeepSeek-V3 achieves **180K H800 GPU-hours per 1T tokens** (3.7 days on 2,048 H800s; **2.788M GPU-hours / ~$5.576M** total official run).

## Theme 4: Pre-Training Data, Scaling Laws & Matrix Optimizers (`pretraining-data-scaling-and-matrix-optimizers`)
- **Subtheme 4.1 — Lifecycle-Optimal Overtraining ($T^2$ & Sardana):** For target loss 2.05 and 20T lifetime serving tokens, accounting for inference shifts the optimum from a **10.0B** model (`69.9 tok/param`) to a **3.0B** model overtrained to **1,560.2 tok/param**—saving **2.16×** total lifecycle compute (`lab04`). Empirically, overtraining continues improving up to **10,000 tok/param** (Sardana et al.) and dominates under repeated test-time sampling ($T^2$ Scaling Laws, Apr 2026).
- **Subtheme 4.2 — Repetition Decay:** Repeating 1T unique tokens for 8 epochs yields only **6.59T** effective unique tokens (**0.82** marginal efficiency) (`lab04`), underscoring why multi-stage curation over 4–40T tokens (`lecture9.txt`) beats raw epoch repetition.
- **Subtheme 4.3 — Matrix & Variance-Reduced Optimizers:** Equalized matrix-direction steps (Muon / MARS-M) slash ill-conditioned 2D loss from **0.1492** (scalar GD) to **0.0083** (`lab04`), and keeping the same optimizer family in full fine-tuning reduces forgetting (`arXiv:2605.06654`).

## Theme 5: Post-Training Data, RLVR & Reasoning RL as Inference (`posttraining-rlvr-and-reasoning-inference`)
- **Subtheme 5.1 — Post-Training Compute Surge:** Post-training share grew from **~0.2%** of pre-training in DeepSeek-V3 to **>10%** in DeepSeek-V3.2 (`02-deepseek-v3-mla-moe-fp8.md`); Nemotron 3 Nano Omni's NeMo RL + NeMo Gym pipeline lifts OSWorld GUI accuracy from **11.1 to 47.4**.
- **Subtheme 5.2 — Rollout Straggler Idle Tax:** Under heavy-tailed reasoning lengths (mean **3,172.5**, max **16,000** tokens), synchronous RLVR leaves GPUs **80.2% idle**, with inference rollouts consuming **99.2%** of step wall-clock time; capping/async refill at 4K yields a **3.91×** step speedup (`lab05`).
- **Subtheme 5.3 — Zero-Advantage GRPO Collapse:** At `G=8`, overly hard prompts (`p=0.05`) produce **66.3%** zero-variance wasted groups vs. **1.0%** at `p=0.45` (`lab05`).

## Theme 6: Disaggregated Serving & KV Scheduling (`disaggregated-inference-and-kv-serving`)
- **Subtheme 6.1 — Prefill-Decode Disaggregation (NVIDIA Dynamo 1.0):** Splitting prefill from decode over 400G RDMA (**80.5 ms** transfer for a **4.03 GB** 16K KV cache < **320 ms** prefill) slashes p99 decode ITL by **18.8×** (**338 ms → 18 ms**), whereas 10G Ethernet (**3,221 ms**) breaks disaggregation (`lab06`).
- **Subtheme 6.2 — Host-CPU Control Plane Saturation:** In March 2026 high-concurrency benchmarks (`sglang#21061`), vLLM hit **363.76 req/s** (**251%** host CPU) while SGLang hit **150.00 req/s** capped at **127%** single-core host CPU (Python GIL), leaving **62.5%** of a 400 req/s GPU pool starved (`lab06`).

## Theme 7: Context Engineering & Verification Harnesses (`context-engineering-and-harness-design`)
- **Subtheme 7.1 — Open-Loop Exponential Collapse vs. Verified Loops:** Over 20 steps at `p=0.90`, open-loop success collapses to **12.2%**, whereas a step-level verifier with local retries lifts end-to-end success to **88.0%** (**7.24×** gain) (`lab07`).
- **Subtheme 7.2 — State Compaction Economics:** Compacting context state across 20 steps cuts raw prompt tokens **6.5×** (**325,000 → 50,000**) and cuts total tokens per *successful* completion by **40.9×** (`lab07`).

## Theme 8: Deployment Guardrails & Open-Weight Safety (`deployment-guardrails-and-open-weight-safety`)
- **Subtheme 8.1 — Layered Hosted Defense (Garak + NeMo Guardrails):** Across 4 attack vectors (direct jailbreak, encoding bypass, indirect RAG, tool escalation), layering runtime guardrails + tool sandboxes cuts residual bypass **20.6×** (**37.5% → 1.8%**) (`lab08`).
- **Subtheme 8.2 — Open-Weight Tamper Resistance (TAR vs. 2026 Bypasses):** Standard RLHF refusal drops to **3.6%** survival after 50 fine-tuning steps; TAR holds **64.1%** at 200 steps (tested against 26 adversaries in ICLR 2025) at an empirical **10.6%** benign retain-accuracy cost—and 2026 follow-ups (`TamperBench`, `arXiv:2605.26526`) show adaptive non-FT bypasses remain possible.
