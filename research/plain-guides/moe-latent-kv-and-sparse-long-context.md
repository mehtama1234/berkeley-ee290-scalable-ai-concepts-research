# Sparse Experts, Latent KV Compression, and Hybrid Layers Break Dense Memory Walls

- **Pinned Source:** `research/deep-surveys/moe-latent-kv-and-sparse-long-context.md`
- **Pinned Source SHA-256:** `2feb0cfb74be0ad74915f0196c230aa7de717a45da82c1dba14fb66e583df97e`
- **Verification Lab:** `labs/lab02_moe_latent_kv_and_sparse_long_context.py`
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Dense Layers Double Per-Token Math While Uncompressed History Fills GPU Memory

Why do standard language models run out of GPU memory on long conversations? Why does storing more knowledge slow down every single word?

A standard dense Transformer faces two hard walls. First, every output word piece (token) multiplies through every weight in its feed-forward layers. Doubling stored model weights doubles math per token.

Second, standard attention saves two lookup vectors (Keys and Values) for every past token in every layer. At 128,000 to 256,000 tokens, this saved history fills GPU main memory (HBM). That memory wall forces the server to handle fewer users at once.

---

## Seven Everyday Architecture Terms Separate Active Math From Stored Memory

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

## Five Whys Trace Concurrency Collapse to Physical VRAM and Linear State Growth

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

## Sparse MoE Cuts Active Math 10x While MLA and Hybrid Layers Fit Up to 13 Concurrent 128K Users

### Three Structural Mechanisms Decouple Knowledge Capacity From Per-Token Cost

- **Sparse Mixture-of-Experts (MoE):** Replaces one dense FFN with $E$ smaller experts and activates only $k$ per token. Total stored parameters grow with $E$, while active math scales only with $k$. In `labs/lab02_moe_latent_kv_and_sparse_long_context.py`, a 30B-total, 3B-active MoE cuts active math by **10.0x**. DeepSeek-V3 prevents expert collapse by adjusting per-expert bias terms instead of adding a competing training loss penalty.
- **Multi-Head Latent Attention (MLA):** Compresses Keys and Values into one low-rank vector $c_t^{KV}$ ($d_c \ll n_h d_h$). It stores only that vector and absorbs up-projection weights during serving. In `labs/lab02_moe_latent_kv_and_sparse_long_context.py` at 128K tokens, standard MHA needs **240.0 GiB**. Grouped-Query Attention (GQA-8) needs **30.0 GiB**. MLA drops this to **8.44 GiB**—a **28.4x** reduction over MHA. DeepSeek-V3 combines MLA, DeepSeekMoE, 8-bit floating point (FP8), and Multi-Token Prediction (MTP). It trains 14.8 trillion tokens in **2.664M H800 GPU hours** (**180K GPU-hours per trillion tokens**).
- **Hybrid Mamba-Transformer Layers:** Replaces most full-attention layers with constant-memory recurrent (Mamba) layers and keeps a few attention layers. In `labs/lab02_moe_latent_kv_and_sparse_long_context.py`, hybrid 128K KV cache drops to **3.05 GiB**. Inside a 40 GiB KV budget, concurrent 128K users rise from **0** (MHA) to **4** (MLA) to **13** (Hybrid). NVIDIA Nemotron 3 Nano (30B total, ~3B active) handles 256K-token agent workflows. It serves at up to **9x** higher throughput than dense or heavier baselines at matched interactivity.

### Every Compression Gain Trades Against VRAM Footprints, Routing Skew, or Recall Precision

| Architecture Mechanism | Verified Gain | Concrete Cost or Production Reality |
| :--- | :--- | :--- |
| Sparse MoE (e.g., 30B-A3B) | 10.0x lower active math per token (lab02) | All 55.9 GiB of weights must still fit in VRAM; uneven routing causes 2.31x straggler slowdown (lab02). |
| Multi-Head Latent Attention (MLA) | 28.4x smaller 128K KV cache vs MHA (8.44 GiB vs 240.0 GiB); 4 concurrent users in 40 GiB | Adds low-rank compression and matrix-absorption complexity to attention kernels. |
| Hybrid Mamba-Transformer | 3.05 GiB 128K KV cache; 13 concurrent users in 40 GiB; up to 9x throughput at 256K | Constant-size recurrent states compress history and sacrifice exact arbitrary recall over very long spans. |

---

## Batch-1 Serving on Memory-Constrained GPUs Falsifies Unconditional MoE Speedups

Deploy a 30B-to-671B MoE model at **batch size 1** on a memory-constrained GPU. All expert weights must still fit in VRAM or spill to host RAM.

Measure token latency against a dense model of equal total memory footprint. Without large batches to amortize weight loads, MoE should show minimal latency gain. Expert routing imbalance can even worsen tail latency.

---

## Pinned Source Hashes and Offline Memory Models Gate Every Architecture Claim

- **Pinned Source Path:** `research/deep-surveys/moe-latent-kv-and-sparse-long-context.md`
- **Pinned Source SHA-256:** `2feb0cfb74be0ad74915f0196c230aa7de717a45da82c1dba14fb66e583df97e`
- **Deterministic Lab Anchor:** `labs/lab02_moe_latent_kv_and_sparse_long_context.py`
- **Governance Status:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. These gates remain false until human Meaning Review and external held-out serving verification are complete.
