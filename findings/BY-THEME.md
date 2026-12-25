# Measured Findings Grouped by Course Topic

> This summary gathers verified numbers from 17 Berkeley EE 290/194 PDFs (`raw-material/auto-ingested/`) and 8 frontier dossiers (`raw-material/frontier-sources/`). It also integrates 13 pinned works (`papers/catalog.json`) and 8 deterministic offline labs (`data/exports/lab-verification-results.json`).
> **Governance Notice:** `claims_allowed: false` | `production_authorized: false`. All findings remain drafts awaiting human Meaning Review before external claims or production deployment.

---

## Keeping Math Units Fed Through Fast On-Chip Memory

- **Topic Identifier:** `roofline-io-and-kernel-tiling`
- **Math Speed vs. Memory Speed:** An H100 chip in 16-bit brain-float (`BF16`) hits its balance point (`ridge point`) at **295.2 operations per byte**. That equals `989 TFLOP/s` divided by `3.35 TB/s`. A `4096×4096` matrix multiply (`GEMM`) at batch size `M=1` uses only **0.3%** of peak math speed (`memory_bound`). Raising batch size to `M=1024` reaches **100.0%** (`compute_bound`) (`lab01`).
- **On-Chip Scratchpad Blocking:** At length $L=32{,}768$ in `BF16`, one attention head's score table takes **2.0 GiB** (`lecture6.txt`, Page 3). Breaking scores into small blocks inside fast on-chip memory (`SRAM` tiling, FlashAttention) with online normalization cuts slow main-memory (`HBM`) traffic by **28.6×** (`lab01`).
- **Sparse Expert Memory Overlap and Rounding:** Overlapping memory loads with math and rounding group sizes (`SonicMoE`, ICLR 2026) cuts saved activation memory by **45%**. It raises Hopper throughput **1.86×** over ScatterMoE (**213B** text units/day on 64 H100s vs. **225B** on 96 H100s). On Blackwell, it beats DeepGEMM by **25%** forward and **15%** backward. Rounding also removes **43.3%** of Grouped GEMM padding waste (**1.77×** tile-math drop in `lab01`, **1.16×** measured Hopper speedup under high sparsity).

## Shrinking Stored Context and Active Weights for Long Inputs

- **Topic Identifier:** `moe-latent-kv-and-sparse-long-context`
- **Saved-Context Memory Wall:** At 128K text units (`60 layers, 64 heads, d=128, BF16`), standard full attention (`MHA`) needs **240.0 GiB** per request. Zero requests fit inside a 40 GiB memory budget. Grouped-query attention (`GQA-8`) needs **30.0 GiB**, while low-rank latent compression (`MLA`) drops to **8.44 GiB** (**28.4×** smaller, 4 concurrent requests). A recurrent-attention hybrid (`Mamba-Transformer`) drops further to **3.05 GiB** (13 concurrent requests) (`lab02`).
- **Active Math vs. Total Stored Weights:** A 30B-A3B sparse expert model (`MoE`, Nemotron 3 Nano class) cuts active math **10.0×**. Yet all weights still occupy **55.9 GiB** of `BF16` chip memory (`VRAM`). Uneven routing across experts adds a **2.31×** straggler slowdown (`lab02`).
- **Bias-Nudged Balancing and Hybrid Speed:** DeepSeek-V3 balances expert load by nudging routing biases instead of adding penalty losses that harm text quality. Nemotron 3 Nano Omni reaches **256K** context length with up to **9×** higher throughput than Qwen3-Omni at matched response speed.

## Splitting Training Work Across Many Chips Without Network Stalls

- **Topic Identifier:** `multi-dimensional-parallelism-and-communication`
- **Sharding Static Training State:** A 70B mixed-precision `AdamW` training run needs **1,043.1 GiB** of static memory. That state cannot fit on 80 GiB chips under plain data copies (`DP`). Spreading that state across 64 chips (`FSDP` / `ZeRO-3`) cuts per-chip static memory to **16.3 GiB** (`lab03`).
- **Local Link vs. Cross-Server Network Cliff:** Splitting layers across 8 chips (`TP=8`) over fast intra-server links (`NVLink`) takes **2.09 ms** per layer. Because math takes **7.17 ms**, transfer hides behind math. Crossing inter-server InfiniBand (`IB`) jumps transfer time to **18.79 ms**, stalling math by **2.62×** (`lab03`).
- **Pipeline Bubbles and Cluster Goodput:** An 8-stage pipeline (`PP=8`) wastes **46.7%** in idle bubbles (`1F1B`) at `M=8` microbatches. Raising microbatches to `M=64` cuts bubbles to **9.9%** (`lab03`). DeepSeek-V3 trains **1T** text units in **180K H800 chip-hours** (3.7 days on 2,048 H800s). Its full official run totals **2.788M chip-hours** (about **\$5.576M**).

## Choosing Model Size, Clean Data, and Matrix Updates for Lifetime Cost

- **Topic Identifier:** `pretraining-data-scaling-and-matrix-optimizers`
- **Lifetime-Optimal Overtraining:** Consider target loss `2.05` and **20T** lifetime serving units. Counting serving cost shifts the best model from **10.0B** (`69.9` units/parameter) to **3.0B** trained to **1,560.2** units/parameter. That shift saves **2.16×** total lifetime compute (`lab04`). Overtraining keeps improving up to **10,000** units/parameter (Sardana et al.) and wins under repeated test-time sampling ($T^2$ Scaling Laws, Apr 2026).
- **Fading Value of Repeated Data:** Repeating **1T** unique text units across 8 passes (`epochs`) yields only **6.59T** effective unique units (**0.82** marginal efficiency) (`lab04`). Multi-stage cleaning across **4–40T** unique units (`lecture9.txt`) therefore outperforms raw repetition.
- **Matrix-Shaped and Variance-Reduced Updates:** Equalizing update directions across weight matrices (`Muon` / `MARS-M`) lowers ill-conditioned 2D loss from **0.1492** (scalar gradient descent) to **0.0083** (`lab04`). Keeping the same optimizer family during full fine-tuning also reduces forgetting (`arXiv:2605.06654`).

## Turning Delayed Reasoning Checks Into High-Speed Generation Pipelines

- **Topic Identifier:** `posttraining-rlvr-and-reasoning-inference`
- **Rising Post-Training Cost:** Post-training compute rose from **~0.2%** of pre-training in DeepSeek-V3 to **>10%** in DeepSeek-V3.2 (`02-deepseek-v3-mla-moe-fp8.md`). Nemotron 3 Nano Omni's `NeMo RL` plus `NeMo Gym` pipeline lifts OSWorld GUI task accuracy from **11.1** to **47.4**.
- **Straggler Idle Tax in Reasoning Runs:** Reasoning lengths follow a heavy tail (mean **3,172.5**, max **16,000** units). Synchronous verifiable-reward training (`RLVR`) leaves accelerators **80.2%** idle. Reply generation consumes **99.2%** of step wall-clock time. Capping lengths and refilling work asynchronously at 4K units delivers a **3.91×** step speedup (`lab05`).
- **Zero-Signal Group Waste:** With group size `G=8` (`GRPO`), overly hard prompts (`p=0.05` pass rate) waste **66.3%** of groups on zero-variance batches. Mid-difficulty prompts (`p=0.45`) cut that waste to **1.0%** (`lab05`).

## Separating Prompt Reading From Reply Generation During Live Serving

- **Topic Identifier:** `disaggregated-inference-and-kv-serving`
- **Split Prompt and Reply Pools:** NVIDIA Dynamo 1.0 splits prompt reading (`prefill`) from word generation (`decode`). Over 400G direct memory links (`RDMA`), copying a **4.03 GB** 16K context cache takes **80.5 ms**. That transfer finishes well under the **320 ms** prompt-reading stall. Splitting cuts 99th-percentile (`p99`) per-word wait (`ITL`) by **18.8×** (**338 ms → 18 ms**), whereas 10G Ethernet (**3,221 ms**) breaks the split (`lab06`).
- **Host-CPU Control Plane Saturation:** In March 2026 high-concurrency tests (`sglang#21061`), vLLM reached **363.76 req/s** at **251%** host CPU load. SGLang stalled at **150.00 req/s** because its single-core Python lock (`GIL`) pegged at **127%** host CPU. That bottleneck starved **62.5%** of a 400 req/s accelerator pool (`lab06`).

## Compacting Working Memory and Checking Every Step in Long Agent Runs

- **Topic Identifier:** `context-engineering-and-harness-design`
- **Open-Loop Collapse vs. Checked Steps:** Over 20 unchecked steps at `p=0.90` per-step success, end-to-end completion drops to **12.2%**. Adding a step-level checker (`verifier`) with local retries lifts completion to **88.0%**, a **7.24×** gain (`lab07`).
- **Working-State Compaction Savings:** Compacting working memory across 20 steps cuts raw prompt volume **6.5×** (**325,000 → 50,000** units). Combined with step checks, it cuts total units spent per *successful* completion by **40.9×** (`lab07`).

## Layering Runtime Defenses Around Hosted Apps and Open Weights

- **Topic Identifier:** `deployment-guardrails-and-open-weight-safety`
- **Layered Hosted Defenses:** Hosted apps face four main attacks: direct override, encoding tricks, indirect retrieval injection, and tool escalation. Layering runtime policy checks (`NeMo Guardrails`), offensive probing (`Garak`), and tool sandboxes cuts bypass rates **20.6×** (**37.5% → 1.8%**) (`lab08`).
- **Open-Weight Tamper Limits:** Standard preference refusal (`RLHF`) drops to **3.6%** survival after 50 fine-tuning steps. Tamper-resistant training (`TAR`, tested against 26 adversaries in ICLR 2025) holds **64.1%** survival at 200 steps at a **10.6%** benign accuracy cost. Yet 2026 studies (`TamperBench`, `arXiv:2605.26526`) show adaptive non-fine-tuning bypasses still succeed.
