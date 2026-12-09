# berkeley-ee290-scalable-ai-concepts-research — Why does adding more machines sometimes make training slower instead of faster?

# Deep Survey 03: 5D Parallelism (DP/FSDP/TP/PP/EP) & Interconnect Economics

- **Theme Slug:** `multi-dimensional-parallelism-and-communication`
- **Fundamental Limit:** `waiting_or_movement`
- **Pinned Local Sources:**
  - `raw-material/auto-ingested/lecture5.txt` (UC Berkeley EE 290/194 Fall 2026, L5: *Parallelism Strategies — Scaling Transformers Across Many GPUs, Nodes, and Clusters*, 117 pages)
  - `raw-material/auto-ingested/lecture7.txt` (L7: *NeMo AutoModel Guest Lecture*, 76 pages)
  - `raw-material/auto-ingested/lecture11.txt` (L11: *Building AI/HPC Systems for Pre-Training*, 50 pages)
  - `raw-material/frontier-sources/02-deepseek-v3-mla-moe-fp8.md` (DeepSeek-V3 cluster throughput: 180K H800 GPU-hours/T tokens on 2,048 H800s)

---

## 1. First-Principles Derivation: Memory Anatomy & Collective Cost Models
Training a model with $P$ parameters in mixed precision with AdamW requires roughly **16 bytes per parameter** in static model state (2B BF16 weights + 2B gradients + 4B FP32 master weights + 8B Adam first/second moments), plus dynamic activation memory that grows with batch size, sequence length, and hidden width (`lecture5.txt`). Once static state + activations exceed a single GPU's HBM (e.g., 80 GB on H100), work must be split across five complementary parallelism axes:
1. **Data Parallelism (DP):** Replicates weights; splits batch; requires AllReduce of gradients ($2P$ bytes per rank in ring AllReduce).
2. **FSDP / ZeRO:** Shards optimizer states, gradients, and weights across $N_{\text{FSDP}}$ GPUs; trades memory for AllGather (before forward/backward) and ReduceScatter (after backward).
3. **Tensor Parallelism (TP):** Splits weight matrices within each layer across $N_{\text{TP}}$ GPUs; requires two blocking AllReduces per Transformer layer in both forward and backward passes, demanding ultra-high intra-node NVLink bandwidth.
4. **Pipeline Parallelism (PP):** Splits layers across $N_{\text{PP}}$ stages; communicates only boundary activations (small point-to-point volume), but incurs a **pipeline bubble fraction** of $(N_{\text{PP}} - 1) / (M + N_{\text{PP}} - 1)$ for $M$ microbatches in naive 1F1B schedules.
5. **Expert Parallelism (EP):** Places distinct MoE experts on different GPUs; requires AllToAll token dispatch and combine collectives whose latency is dictated by the most loaded expert.

## 2. Interconnect Hierarchy Governs Placement
Modern GPU clusters have a steep bandwidth cliff between **intra-node NVLink** (~900 GB/s bidirectional per H100) and **inter-node InfiniBand/RoCE** (~50–100 GB/s per GPU—roughly an order of magnitude slower). Placing high-frequency blocking collectives (TP) across inter-node links stalls compute immediately. Good 5D topologies map **TP inside the node**, **PP/EP/FSDP across nodes** with aggressive compute-communication overlap (`lecture5.txt`, `lecture11.txt`).

## 3. Three-Lens Frontier Triangulation
- **Academia:** First-order collective communication models (alpha-beta latency + bandwidth) accurately predict which parallelism combinations are communication-bound vs. compute-overlapable for a given global batch size and interconnect topology.
- **Industrial Lab:** DeepSeek-V3 achieves **180K H800 GPU-hours per trillion tokens** (3.7 days on **2,048 H800 GPUs**) by overlapping cross-node AllToAll and pipeline communication with FP8 compute kernels (`02-deepseek-v3-mla-moe-fp8.md`). NVIDIA's **NeMo AutoModel** (`lecture7.txt`) unifies PyTorch DTensor/FSDP2 parallelism with custom kernel acceleration so teams avoid maintaining separate bespoke training forks.
- **Industry Production Reality:** At 1,000+ GPU scale (`lecture11.txt`), real goodput is eroded not only by theoretical collective volume, but by **straggler GPUs**, thermal throttling, silent data corruption, network congestion, and frequent failure-recovery checkpoint restarts—where a single slow GPU halts every synchronous AllReduce barrier.
- **Gap Diagnosis:** Textbook parallelism diagrams assume homogeneous, fault-free links and zero stragglers; in production AI/HPC fleets, tail latency and mean-time-between-failures (MTBF) dominate effective training throughput as cluster size grows.

## 4. Disproof & Verification Criteria
- **Falsification Test:** If inter-node network bandwidth matched intra-node NVLink bandwidth and microbatch count $M \gg N_{\text{PP}}$ with zero hardware failures, then TP across nodes and deep PP would show negligible communication or bubble overhead.
- **Zero-GPU Lab Anchor:** `labs/lab03_multi_dimensional_parallelism_and_communication.py` models per-GPU training memory under DP vs. FSDP/ZeRO-3, compares intra-node NVLink vs. inter-node InfiniBand TP communication stall ratios, and quantifies 1F1B pipeline bubble overhead as microbatch count $M$ varies.

---

# Why does adding more machines sometimes make training slower instead of faster?

> **Status:** `draft_awaiting_meaning_review` · `claims_allowed: false` · **Everyday words:** bridge, handshakes, waiting, pipeline, slowest

## Layer 1 — Everyday Puzzle & Plain Answer
**Puzzle:** Why can splitting one big job across more machines actually stall the whole cluster?

Splitting a model across machines frees memory, but every split creates new handshakes across the bridge between them. If heavy handshakes cross a narrow bridge or a pipeline leaves workers waiting on the slowest machine, total speed drops. Adding machines pays off only when heavy handshakes stay on fast local links and batches stay large enough to keep everyone busy.

## 5-Rung Why-Ladder (Fundamental Limit: `waiting_or_movement`)
1. **What changed:** 5D parallelism (DP, FSDP/ZeRO, TP, PP, EP) maps each sharding axis onto matching hardware interconnects—keeping Tensor Parallelism inside fast NVLink nodes while running FSDP, Pipeline, and Expert Parallelism across slower InfiniBand links with overlapped communication.
2. **Why it helps:** Sharding optimizer states and weights cuts per-GPU static memory from 16 bytes/param to fit 80 GiB HBM, while confining blocking per-layer AllReduces to 900 GB/s NVLink prevents 10x slower inter-node links from stalling every layer.
3. **Why that matters:** Directly addresses the waiting_or_movement bottleneck across multi-tier cluster interconnects and synchronous pipeline/straggler barriers.
4. **Simple picture:** Two kitchen teams passing ingredients through a narrow service window every five seconds instead of finishing whole dishes on their own counter before passing a tray.
5. **What would disprove it:** If inter-node InfiniBand bandwidth equaled intra-node NVLink bandwidth and hardware had zero stragglers or failures, placing Tensor Parallelism across nodes would show no communication cliff.

## Layer 2 — Familiar Example, Break Point & Transfer Check
- **Familiar situation:** A construction crew splitting blueprints across two buildings connected by a single-lane footbridge: if workers must sync after every brick, the bridge jams; if each building builds a whole wall first, the bridge stays clear.
- **Where the analogy breaks:** In real GPU fleets, communication can be overlapped asynchronously with matrix compute using separate DMA engines, and a single degraded GPU or silent hardware fault can halt thousands of synchronous ranks at once.
- **Boundary / counterexample:** At 1,000+ GPU scale, mean-time-between-failures (MTBF), straggler GPUs, and checkpoint recovery dominate real goodput beyond first-order bandwidth formulas.
- **Transfer puzzle:** A 64-person software team splits a single tightly coupled file into 64 pieces and requires everyone to merge and wait for all 64 approvals after every 5 lines of code. *Why does throughput collapse as headcount grows, and how should the work be partitioned between tightly coupled local pairs and loosely coupled teams?*
  - *Strong answer:* Identifies that global synchronous merges after tiny edits create a communication/straggler barrier; recommends tight local pairing (intra-node TP) with larger independent milestones across teams (PP/DP with large M).
  - *Common misconception:* Assumes doubling the number of engineers working on the same tightly coupled loop will double code output.

## Layer 3 — Technical Names & Provenance
- **Technical names:** **FSDP / ZeRO-3** (sharding model state across GPUs and gathering weights on demand), **Tensor Parallelism (TP) AllReduce** (frequent per-layer handshakes that require a wide local NVLink bridge), **1F1B Pipeline Bubble** (startup and cooldown waiting time proportional to (PP-1)/(M+PP-1))
- **Source:** `research/deep-surveys/multi-dimensional-parallelism-and-communication.md` (SHA-256: `cde78e982f71e404…`)
- **What proof does not establish:** First-order alpha-beta communication models do not capture tail congestion, silent data corruption, or cluster restart downtime seen in real multi-thousand-GPU pre-training runs.
