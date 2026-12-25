# Six Common Claims That Break Against Measured Limits

> A sound platform depends as much on what it rejects as on what it builds. Below are the six sharpest contradictions across our 13 pinned papers, 17 Berkeley lecture decks, and 8 offline verification labs.
> **Governance Notice:** `claims_allowed: false` | `production_authorized: false`. All draft rules await human Meaning Review before external claims or production sign-off.

---

## Fewer Active Weights Do Not Shrink Chip Memory Needs

- **Common Claim:** *"A 30B-A3B or 671B-A37B sparse expert (`MoE`) model only activates 3B–37B weights, so hosting costs match a tiny dense model."*
- **Measured Reality:** Every expert weight must still stay loaded in chip memory (`VRAM`, **55.9 GiB** for 30B-A3B in `BF16`, `lab02`). At batch size 1, loading sparse weights from main memory (`HBM`) remains bandwidth-bound, and uneven expert routing adds **2.31×** straggler delay.
- **Platform Rule:** Deploy sparse expert models only on high-concurrency tiers or with compressed context (`MLA` or hybrid layers). High batching shares the fixed weight memory cost.

## Training-Only Sizing Wastes Compute Over a Model's Serving Lifetime

- **Common Claim:** *"Follow the classic 20 text units per parameter rule (`Chinchilla`, $D = 20N$) to get the most from your training cluster."*
- **Measured Reality:** That rule assumes zero serving compute. When serving **20T** units or running repeated `pass@k` sampling, a 3.3× smaller model trained on 22× more data per weight wins. It cuts total lifetime compute by **2.16×** (`lab04`, Sardana et al., $T^2$ Scaling Laws Apr 2026).
- **Platform Rule:** Work backward from forecasted serving volume and test-time sampling depth when setting training budgets. Never rely on training-only math curves.

## Reasoning Post-Training Stalls on Slow Generation Rather Than Loss Math

- **Common Claim:** *"Choosing a new reinforcement learning loss (`PPO` vs. `GRPO` vs. `DPO`) is the main lever for reasoning models."*
- **Measured Reality:** Post-training now exceeds **10%** of pre-training compute (DeepSeek-V3.2). In synchronous runs, **99.2%** of step time goes to generating replies. Accelerators sit **80.2%** idle waiting on the longest 16K-unit straggler (`lab05`, `lecture14.txt`).
- **Platform Rule:** Build verifiable-reward training (`RLVR`) on top of a split serving engine with asynchronous queues, length caps, and mid-difficulty (`p ≈ 0.45`) prompt filtering.

## Fast Chip Code Cannot Hide Slow Networks or Single-Core Routers

- **Common Claim:** *"Drop in fast attention code (`FlashAttention`), prefix trees (`RadixAttention`), and split serving pools, and throughput scales automatically."*
- **Measured Reality:** Two non-accelerator walls break live deployments. Splitting prompt reading (`prefill`) and reply generation (`decode`) over 10G Ethernet takes **3,221 ms** to copy a 16K cache (`lab06`). That is 10× slower than recomputing, so splits need 400G direct memory links (`RDMA`, **80.5 ms**). In `sglang#21061`, a single-core Python lock (`GIL`) capped speed at **150 req/s** (**62.5%** chip starvation). Meanwhile, vLLM's multi-core path hit **363.8 req/s**.
- **Platform Rule:** Require **400G+ direct memory networking (`RDMA`)** for split serving pools. Build the serving control plane and request router in a multi-core native runtime (`Rust`, `C++`, or `Go`).

## Larger Context Windows Still Fail Without Compaction and Step Checks

- **Common Claim:** *"Paste the entire codebase, full logs, and every past tool trace straight into a 256K–1M context window."*
- **Measured Reality:** Long-running agents lose coherence as raw clutter fills the window (Anthropic Mar 2026). Over 20 unchecked steps at `p=0.90` per-step accuracy, completion collapses to **12.2%** (`lab07`). State compaction plus step-level checks lifts completion to **88.0%** and cuts units per successful task by **40.9×**.
- **Platform Rule:** Treat the context window as scarce, actively compacted working memory. Never use it as an append-only log store.

## High Refusal Scores Do Not Secure Live Apps or Downloaded Weights

- **Common Claim:** *"Our model passed 99% of refusal tests, so it is safe to deploy and release openly."*
- **Measured Reality:** Hosted apps face indirect retrieval (`RAG`) injection, encoding bypasses, and tool escalation. Base refusal leaves **37.5%** average bypass, dropping to **1.8%** only after `Garak`, `NeMo Guardrails`, and tool sandboxes (`lab08`). On open weights, standard refusal drops to **3.6%** survival after 50 fine-tuning steps. Meta-learned tamper resistance (`TAR`, ICLR 2025) pays a **10.6%** benign accuracy tax and still faces 2026 adaptive bypasses (`TamperBench`, `arXiv:2605.26526`).
- **Platform Rule:** Enforce layered runtime defenses outside the weights for every hosted app. Treat open-weight release safety as a governance boundary that weight training alone cannot close.
