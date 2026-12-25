# Matching Multi-GPU Splits to Physical Link Speeds Stops 2.62x Cross-Server Stalls

- **Pinned Source:** `research/deep-surveys/multi-dimensional-parallelism-and-communication.md`
- **Pinned Source SHA-256:** `cde78e982f71e404dd5ca5846fdea1a65efb936ed3925dabe47ac9f3917f682f`
- **Verification Lab:** `labs/lab03_multi_dimensional_parallelism_and_communication.py`
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Putting Blocking Layer Splits Across 10x Slower Server Cables Stalls Multi-GPU Clusters

Why does adding more GPUs to train a large AI model often leave expensive chips waiting on network cables instead of doing math?

Training a 70-billion-parameter model in mixed precision with the AdamW optimizer requires roughly **16 bytes per parameter** in static memory state. That totals **1,043.1 GiB** before storing any dynamic activations, which cannot fit inside one 80 GB GPU.

Splitting the model across many GPUs solves the memory limit, yet every split forces GPUs to send numbers to each other. Network cables between separate server boxes are roughly **10x slower** than the internal wires connecting GPUs inside one server box. Putting frequent, blocking data exchanges across slow inter-server cables stalls the entire cluster.

---

## Seven Everyday Cluster Terms Map Five Parallelism Axes to Two Physical Link Tiers

| Everyday Phrase | Technical Name | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Copy model, split data | Data Parallelism (DP) | Keeps a full weight copy on every GPU, splits batches, and averages gradients via AllReduce ($2P$ bytes/rank). |
| Split stored training state | Fully Sharded Data Parallelism (FSDP / ZeRO) | Shards weights, gradients, and optimizer states across GPUs; gathers weights right before use and scatters gradients after. |
| Split math inside each layer | Tensor Parallelism (TP) | Splits weight matrices inside one layer across GPUs; requires two blocking AllReduces per layer in forward and backward passes. |
| Split layers into stages | Pipeline Parallelism (PP) | Places consecutive layers on different GPUs; sends only small layer outputs between stages but creates idle startup/drain gaps. |
| Split experts across GPUs | Expert Parallelism (EP) | Places different Mixture-of-Experts sub-networks on different GPUs and routes tokens via AllToAll exchanges. |
| Fast inside-server GPU link | Intra-node NVLink | High-speed direct link between GPUs inside one server (~900 GB/s bidirectional per H100). |
| Slower server-to-server link | Inter-node InfiniBand / RoCE | Network fabric connecting separate GPU servers (~50 to 100 GB/s per GPU—about 10x slower than NVLink). |

---

## Five Whys Trace Cluster Stalls to the 10x Interconnect Bandwidth Cliff

1. **Why can a single 80 GB GPU not train a 70-billion-parameter model alone?**
   Static training state takes 16 bytes per parameter. That covers 2B weights, 2B gradients, 4B master weights, and 8B AdamW moments.
2. **Why does copying the model across 64 GPUs with Data Parallelism fail?**
   Plain Data Parallelism replicates all 1,043.1 GiB of static state on every GPU. Every single chip still runs out of memory.
3. **Why does splitting every layer with Tensor Parallelism across servers crush training speed?**
   Tensor Parallelism runs two blocking AllReduce syncs per layer in forward and backward passes. Crossing 50–100 GB/s server links turns math into network waits.
4. **Why do Pipeline Parallelism and large clusters still lose speed despite small transfers?**
   Pipeline stages sit idle during startup and drain bubbles. At 1,000+ GPUs, one slow or failed chip halts every synchronous barrier.
5. **Why is multi-GPU placement dictated by hardware wiring rather than software preference?**
   It hits the fundamental limit of `waiting_or_movement`. The 10x gap between NVLink and inter-node networks forces blocking collectives to stall on slow cables.

---

## Sharded State, Local NVLink Splits, and Deep Microbatches Keep Multi-Node Fleets Busy

### Four Topology Rules Align Parallelism Axes With Physical Bandwidth

- **Shard Static State (FSDP / ZeRO-3):** Sharding weights, gradients, and optimizer state across 64 GPUs slashes per-GPU memory. In `labs/lab03_multi_dimensional_parallelism_and_communication.py`, static state drops from **1,043.1 GiB** to **16.3 GiB** per GPU. That fits easily inside an 80 GiB H100 GPU.
- **Match Collectives to Link Speed (5D Topology):** Keep Tensor Parallelism inside one server node on ~900 GB/s NVLink. Place Pipeline Parallelism, Expert Parallelism, and FSDP across servers with compute overlap. In `labs/lab03_multi_dimensional_parallelism_and_communication.py`, one layer takes **7.17 ms** of math. Eight-way TP takes **2.09 ms** over NVLink, but **18.79 ms** over InfiniBand—a **2.62x** stall ratio.
- **Amortize Pipeline Bubbles:** In naive 1F1B with $N_{\text{PP}}$ stages and $M$ microbatches, the bubble is $(N_{\text{PP}} - 1) / (M + N_{\text{PP}} - 1)$. In `labs/lab03_multi_dimensional_parallelism_and_communication.py` for 8 stages, raising microbatches from **8** to **64** drops the bubble from **46.7%** to **9.9%**.
- **Overlap Cross-Node Traffic:** DeepSeek-V3 reaches **180,000 H800 GPU-hours per trillion tokens** (3.7 days on **2,048 H800s**). It achieves this by overlapping cross-node AllToAll and pipeline transfers with 8-bit (FP8) compute. NVIDIA NeMo AutoModel unifies PyTorch DTensor and FSDP2 with custom kernels to avoid separate training forks.

### Each Parallelism Axis Trades Per-GPU Memory Against Communication or Bubble Cost

| Parallelism Axis | Verified Gain | Concrete Cost or Failure Mode |
| :--- | :--- | :--- |
| FSDP / ZeRO-3 (64 GPUs) | Cuts 70B static state from 1,043.1 GiB to 16.3 GiB/GPU (lab03) | Adds AllGather and ReduceScatter traffic that must be overlapped with compute. |
| Tensor Parallelism (8-way) | Splits intra-layer compute; only 2.09 ms comm on NVLink (lab03) | Jumps to 18.79 ms (2.62x stall ratio) if placed across inter-node InfiniBand links. |
| Pipeline Parallelism (8 stages) | Tiny point-to-point boundary transfers; 9.9% bubble at 64 microbatches | Wastes 46.7% of GPU time at 8 microbatches; requires large global batches. |
| 1,000+ GPU Fleet Reality | Enables frontier cluster runs (e.g., 2,048 H800s) | Stragglers, thermal throttling, silent data corruption, and restarts halt synchronous barriers. |

---

## Matched Cross-Node Bandwidth Without Stalls Would Falsify the Interconnect-Cliff Model

Run 8-way Tensor Parallelism across separate server nodes where inter-node bandwidth equals NVLink (~900 GB/s). Keep hardware failures at zero and set $M \gg N_{\text{PP}}$ microbatches.

Under those conditions, cross-node Tensor Parallelism and deep Pipeline Parallelism should show tiny communication stalls and bubble overhead. If cross-node Tensor Parallelism still stalls heavily despite matched bandwidth, the interconnect-cliff explanation is incomplete.

---

## Pinned Source Hashes and Offline Topology Models Gate Every Cluster Claim

- **Pinned Source Path:** `research/deep-surveys/multi-dimensional-parallelism-and-communication.md`
- **Pinned Source SHA-256:** `cde78e982f71e404dd5ca5846fdea1a65efb936ed3925dabe47ac9f3917f682f`
- **Deterministic Lab Anchor:** `labs/lab03_multi_dimensional_parallelism_and_communication.py`
- **Governance Status:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. These gates remain false until human Meaning Review and external held-out cluster telemetry confirm every operational assumption.
