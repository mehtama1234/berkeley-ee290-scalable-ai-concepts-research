# Deep Survey 02: MoE, Multi-Head Latent KV & Sparse Long-Context Architectures

- **Theme Slug:** `moe-latent-kv-and-sparse-long-context`
- **Fundamental Limit:** `boundary_constraint`
- **Pinned Local Sources:**
  - `raw-material/auto-ingested/lecture4.txt` (UC Berkeley EE 290/194 Fall 2026, L4: *Architectures to Break Bottlenecks — MoE, Latent KV, and Sparse (or Hybrid) Long-Context*, 54 pages)
  - `raw-material/auto-ingested/lecture6.txt` (L6: *Attention and MoE Kernels*, 23 pages)
  - `raw-material/frontier-sources/02-deepseek-v3-mla-moe-fp8.md` (DeepSeek-V3 Technical Report, arXiv:2412.19437)
  - `raw-material/frontier-sources/05-nemotron-nemo-rl-posttraining.md` (NVIDIA Nemotron 3 Nano 30B-A3B Hybrid Mamba-Transformer MoE)

---

## 1. First-Principles Derivation: Two Hard Capacity Walls
Standard dense Transformers hit two distinct architectural boundaries as model capacity and context length scale (`lecture4.txt`):
1. **The Dense Parameter-Compute Coupling Wall:** In a dense feed-forward network (FFN), doubling model knowledge capacity doubles FLOPs per token ($2N$ per forward token). You cannot grow parameter memory without linearly increasing per-token compute.
2. **The KV-Cache Capacity Wall:** In Multi-Head Attention (MHA), each token across $n_l$ layers, $n_h$ heads, head dimension $d_h$, and 2 bytes (BF16) stores $2 \cdot 2 \cdot n_l \cdot n_h \cdot d_h$ bytes for Keys and Values. At long contexts ($L = 128\text{K}$–$256\text{K}$) and high batch concurrency, the KV cache exceeds GPU HBM capacity, forcing batch-size collapse and low utilization.

## 2. Architectural Mechanisms That Decouple Capacity from Cost
- **Sparse Mixture-of-Experts (MoE):** Replaces a single dense FFN with $E$ expert FFNs and a router activating only top-$k$ experts per token ($k \ll E$). Total parameter capacity scales with $E$ while active FLOPs scale only with $k$. DeepSeek-V3 (`02-deepseek-v3-mla-moe-fp8.md`) pairs fine-grained MoE with **auxiliary-loss-free load balancing** (adjusting per-expert bias terms rather than adding a competing penalty to the training loss) to prevent routing collapse without degrading language-modeling quality.
- **Multi-Head Latent Attention (MLA):** Compresses each token's Key and Value representations into a single low-rank latent vector $c_t^{KV} \in \mathbb{R}^{d_c}$ ($d_c \ll n_h d_h$), caching only $c_t^{KV}$ per token and absorbing up-projection matrices into attention weights during inference. This shrinks KV-cache memory by an order of magnitude compared to MHA while preserving multi-head expressivity.
- **Hybrid State-Space + Attention (Mamba-Transformer):** Replaces most full-attention layers with constant-state recurrent/Mamba layers and retains only a sparse subset of attention layers (e.g., NVIDIA Nemotron 3 Nano 30B-A3B activating ~3B parameters/token with up to 256K context, `05-nemotron-nemo-rl-posttraining.md`).

## 3. Three-Lens Frontier Triangulation
- **Academia:** Formal analyses of dense attention confirm an irreducible $O(L)$ KV state growth for exact arbitrary recall, whereas fixed-size recurrent states compress history into $O(1)$ memory at the cost of exact associative recall over long spans—motivating hybrid architectures and low-rank KV compression.
- **Industrial Lab:** DeepSeek-V3 combines MLA + DeepSeekMoE + FP8 + Multi-Token Prediction (MTP) to train 14.8T tokens in **2.664M H800 GPU hours** (180K GPU-hours per trillion tokens). Nemotron 3 Nano combines Mamba-Transformer hybrid layers with 30B-A3B MoE to serve 256K-token agentic workflows at up to 9x higher throughput than dense/heavier omni baselines at matched interactivity.
- **Industry Production Reality:** Sparse MoE slashes per-token FLOPs, **not** GPU HBM weight capacity—all $E$ experts must still reside in VRAM. At low batch sizes (interactive single-user serving), loading sparse expert weights from HBM per token remains bandwidth-bound, and imbalanced expert routing creates tail stragglers across GPUs.
- **Gap Diagnosis:** Many teams assume "3B active parameters" means "3B-model hosting cost." In reality, MoE trades active FLOPs for memory footprint and all-to-all routing complexity, paying off only when serving batches are large enough to amortize weight loads or when KV compression (MLA/hybrid) unlocks much higher concurrency.

## 4. Disproof & Verification Criteria
- **Falsification Test:** If serving concurrency is locked at batch size 1 on a single memory-constrained GPU where all 30B–671B expert weights must still fit in VRAM (or spill to host RAM), MoE provides minimal latency gain over a dense model of equal memory footprint and can suffer worse tail latency from expert imbalance.
- **Verification Lab Anchor:** `labs/lab02_moe_latent_kv_and_sparse_long_context.py` compares exact KV-cache memory growth across MHA, GQA, MLA, and Hybrid Mamba-Transformer up to 256K tokens, and models MoE active FLOPs vs. total VRAM footprint and routing-imbalance straggler slowdown.
