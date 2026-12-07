# Deep Survey: Mixture-of-Experts Serving Tax, Compute-Communication Overlap & Sub-4-Bit / Sparse KV Caches

> **Theme 7 (Wave 2 · Plane 4)** · **Fundamental Limit:** `waiting_or_movement`
> **Primary Pinned Sources:**
> - `raw-material/extracted/demystifying-the-mixture-of-experts-serving-tax.txt` (`sha256: bcc3cf1a36cb`)
> - `raw-material/extracted/craft-fine-grained-cost-aware-expert-replication-for-efficient-m.txt` (`sha256: 73f6a9d83d54`)
> - `raw-material/extracted/tokenweave-efficient-compute-communication-overlap-for-distribut.txt` (`sha256: 45356a3cd6d8`)
> - `raw-material/extracted/kitty-accurate-and-efficient-2-bit-kv-cache-quantization-with-dy.txt` (`sha256: 84e6e15d0874`)
> - `raw-material/extracted/skipkv-selective-skipping-of-kv-generation-and-storage-for-effic.txt` (`sha256: c78af8de1435`)
> - `raw-material/extracted/blasst-dynamic-blocked-attention-sparsity-via-softmax-thresholdi.txt` (`sha256: b1af664303df`)
> - `raw-material/frontier-sources/deepseek-v3-sglang-vllm-wide-ep-and-mtp.md`

---

## 1. The First-Principles Bottleneck: Sparse FLOPs Do Not Mean Cheap Movement

Frontier LLMs increasingly combine **Mixture-of-Experts (MoE)** layers (huge total parameters, small active FLOPs per token) with **long-context chain-of-thought reasoning** (massive KV caches). Both hit the same physical wall — **data movement and communication stalls**:
1. **The 2–3× MoE Serving Tax:** `Demystifying the Mixture of Experts Serving Tax` proves that MoE models perform **2–3× worse than FLOP-equivalent dense models** because routing skew starves cold experts while overloading hot experts, splits GEMMs into tiny low-utilization matrices, and incurs heavy all-to-all communication.
2. **Low-Batch Tensor-Parallel Communication Tax:** `TokenWeave` notes that tensor-parallel communication introduces **~20% overhead even over NVLink**, and prior overlap methods stay disabled by default in vLLM/SGLang/TensorRT-LLM because low-latency iterations process too few tokens to hide coarse communication chunks.
3. **Linear KV-Cache Bandwidth Wall:** Long reasoning chains grow the KV cache linearly per step; naive 2-bit KV quantization collapses reasoning accuracy, and unstable token-wise eviction degrades chain-of-thought quality.

## 2. Primary MLSys 2026 Mechanisms

### 2.1 MoE Serving Tax & Cost-Aware Replication (`demystifying-...txt`, `craft-...txt`)
- **`Demystifying the MoE Serving Tax`** (Patel, Lee, Iwasaki, Krishnamurthy): Decomposes the 2–3× MoE tax across architecture, inference phase (prefill vs decode), and parallelism strategy (TP vs EP), showing exactly where memory bandwidth, kernel launch fragmentation, and all-to-all sync dominate.
- **`CRAFT`** (Zhao, Cai, Song, Vijaykumar et al.): Performs **fine-grained cost-aware expert replication**, replicating only the hottest experts where load-balancing speedup outweighs replication memory and transfer cost.

### 2.2 TokenWeave: Fine-Grained Compute-Communication Overlap (`tokenweave-...txt`)
Gond, Kwatra, Ramjee design **TokenWeave** to make compute-communication overlap practical even at low-latency serving batch sizes, hiding NVLink all-reduce latency inside fine-grained token-level compute pipelines so overlap can actually be enabled in production serving.

### 2.3 Sub-4-Bit & Sparse KV Systems (`kitty-...txt`, `skipkv-...txt`, `blasst-...txt`)
- **`Kitty`** (Xia, Wu, Li, Song et al.): Achieves near-2-bit KV cache memory with near-zero reasoning accuracy drop via **Dynamic Channel-wise Precision Boost** — ranking Key-cache channels by sensitivity and promoting only a small sensitive fraction to 4-bit while co-designing GPU memory layouts for mixed 2-bit/4-bit reads.
- **`SkipKV`** (Tian, Azizi, Pedram, Kundu et al.): Shows that naive token-wise KV eviction fails on CoT reasoning due to unstable attention scores, and instead **selectively skips KV generation and storage** cleanly during verbose reasoning.
- **`BLASST`** (Yuan, Shinn, Han, Mao et al.): Drop-in **Dynamic Blocked Attention Sparsity** that skips low-contribution attention blocks using a single fixed scalar softmax threshold with zero retraining.

## 3. 3-Lens Synthesis & Operational Boundaries
- **Academia:** Quantifies the 2–3× MoE serving tax and proves that channel-sensitive mixed-precision KV (`Kitty`), selective KV skipping (`SkipKV`), and thresholded block sparsity (`BLASST`) break the linear KV wall without retraining.
- **Industrial Labs:** SGLang's Wide-EP DeepSeek-V3 deployment (96×H100) reaches **52.3K input and 22.3K output tok/s per node (~5× naive TP)** by combining DeepEP, DeepGEMM, EPLB, DP Attention, and Two-Batch Overlap.
- **Industry Production Reality:** MoE serving only beats dense models in cost-per-token at sufficient concurrency to amortize expert weight loads and all-to-all traffic; at tiny batch sizes or under unmitigated routing skew, dense models still win on latency and simplicity.
