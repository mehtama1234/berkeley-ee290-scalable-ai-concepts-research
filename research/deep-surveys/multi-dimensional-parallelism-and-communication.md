# Five-Axis Cluster Splitting Keeps Frequent Layer Syncs Inside Fast Box Wires

- **Theme Slug:** `multi-dimensional-parallelism-and-communication`
- **Fundamental Limit:** `waiting_or_movement`
- **Pinned Local Sources:**
  - `raw-material/auto-ingested/lecture5.txt` (UC Berkeley EE 290/194 Fall 2026, L5: *Parallelism Strategies — Scaling Attention Models Across Many GPUs, Nodes, and Clusters*, 117 pages)
  - `raw-material/auto-ingested/lecture7.txt` (L7: *NeMo AutoModel Guest Lecture*, 76 pages)
  - `raw-material/auto-ingested/lecture11.txt` (L11: *Building AI/HPC Systems for Pre-Training*, 50 pages)
  - `raw-material/frontier-sources/02-deepseek-v3-mla-moe-fp8.md` (DeepSeek-V3 cluster throughput: 180K H800 GPU-hours/T word pieces on 2,048 H800s)
- **review_status:** `draft_awaiting_meaning_review`
- **claims_allowed:** `false`

**Why does a 70-billion-weight model overflow an 80 GB chip by 13x, and why does placing layer-width syncs across cross-box cables stall training immediately?**

## 1. First-Principles Derivation: Memory Anatomy & Collective Cost Models
Training a model with $P$ parameters in mixed precision with AdamW requires roughly **16 bytes per parameter** in static model state (2B BF16 weights + 2B gradients + 4B FP32 master weights + 8B Adam first/second moments), plus dynamic activation memory that grows with batch size, sequence length, and hidden width (`lecture5.txt`). Once static state + activations exceed a single GPU's off-chip main memory (e.g., 80 GB on H100), work must be split across five complementary parallelism axes:
1. **Data Parallelism (DP):** Replicates weights; splits batch; requires AllReduce of gradients ($2P$ bytes per rank in ring AllReduce).
2. **FSDP / ZeRO:** Shards optimizer states, gradients, and weights across $N_{\text{FSDP}}$ GPUs; trades memory for AllGather (before forward/backward) and ReduceScatter (after backward).
3. **Layer-Width Splitting (TP):** Splits weight matrices within each layer across $N_{\text{TP}}$ GPUs; requires two blocking AllReduces per attention layer in both forward and backward passes, demanding ultra-high intra-node NVLink bandwidth.
4. **Pipeline Parallelism (PP):** Splits layers across $N_{\text{PP}}$ stages; communicates only boundary activations (small point-to-point volume), but incurs a **pipeline bubble fraction** of $(N_{\text{PP}} - 1) / (M + N_{\text{PP}} - 1)$ for $M$ microbatches in naive 1F1B schedules.
5. **Expert Parallelism (EP):** Places distinct sparse specialists on different GPUs; requires AllToAll word dispatch and combine collectives whose latency is dictated by the most loaded specialist.

## 2. Interconnect Hierarchy Governs Placement
Modern GPU clusters have a steep bandwidth cliff between **intra-node NVLink** (~900 GB/s bidirectional per H100) and **inter-node InfiniBand/RoCE** (~50–100 GB/s per GPU—roughly an order of magnitude slower). Placing high-frequency blocking collectives (TP) across inter-node links stalls compute immediately. Good 5D topologies map **TP inside the node**, **PP/EP/FSDP across nodes** with aggressive compute-communication overlap (`lecture5.txt`, `lecture11.txt`).

## 3. Three-Lens Frontier Triangulation
- **Academia:** First-order collective communication models (alpha-beta latency + bandwidth) accurately predict which parallelism combinations are communication-bound vs. compute-overlapable for a given global batch size and interconnect topology.
- **Industrial Lab:** DeepSeek-V3 achieves **180K H800 GPU-hours per trillion word pieces** (3.7 days on **2,048 H800 GPUs**) by overlapping cross-node AllToAll and pipeline communication with FP8 compute routines (`02-deepseek-v3-mla-moe-fp8.md`). NVIDIA's **NeMo AutoModel** (`lecture7.txt`) unifies PyTorch DTensor/FSDP2 parallelism with custom chip acceleration so teams avoid maintaining separate bespoke training forks.
- **Industry Production Reality:** At 1,000+ GPU scale (`lecture11.txt`), real goodput is eroded not only by theoretical collective volume, but by **straggler GPUs**, thermal throttling, silent data corruption, network congestion, and frequent failure-recovery checkpoint restarts—where a single slow GPU halts every synchronous AllReduce barrier.
- **Gap Diagnosis:** Textbook parallelism diagrams assume homogeneous, fault-free links and zero stragglers; in production AI/HPC fleets, tail latency and mean-time-between-failures (MTBF) dominate effective training throughput as cluster size grows.

## 4. Disproof & Verification Criteria
- **Falsification Test:** If inter-node network bandwidth matched intra-node NVLink bandwidth and microbatch count $M \gg N_{\text{PP}}$ with zero hardware failures, then TP across nodes and deep PP would show negligible communication or bubble overhead.
- **Verification Lab Anchor:** `labs/lab03_multi_dimensional_parallelism_and_communication.py` models per-GPU training memory under DP vs. FSDP/ZeRO-3, compares intra-node NVLink vs. inter-node InfiniBand TP communication stall ratios, and quantifies 1F1B pipeline bubble overhead as microbatch count $M$ varies.
