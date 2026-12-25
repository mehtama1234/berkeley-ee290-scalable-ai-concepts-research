# Lecture 7: Measuring Real Bottlenecks Before Optimizing Large Sparse Training

## Why Speeding Up Large Models Starts With Measurement Instead of Guessing

Training frameworks face a recurring tension between easy model setup and high hardware speed.
The guest lecture by Huiying Li, Zhiyu Li, and Alexandros Koumparoulis presents a PyTorch training framework built to bridge both goals without converting saved checkpoint files.
It offers an out-of-the-box path that wraps thousands of public models, plus a custom path that replaces slow layers with tuned kernels and multi-axis parallelism.

To show how real speedups happen, the speakers optimize a downsized DeepSeek-V4 proxy model.
That proxy has 16.5 billion total weights and 3.0 billion active weights across 27 layers.
They explicitly measure step time and throughput while holding model correctness fixed.
Their first rule is that visual intuition from a timeline screen is never enough.

Two main profiling tools gather ground-truth evidence.
The PyTorch profiler connects host Python calls with chip kernels and tracks tensor shapes and memory, at higher runtime overhead.
Nsight Systems captures end-to-end timelines showing host threads, chip work, network collectives, and idle stalls with lower overhead.

Exporting Nsight traces into a queryable SQLite database turns visual guesswork into exact counts.
One trace query replaces squinting at five windows with exact counts.
For example, it can report 1,770 idle gaps averaging 23.8 microseconds with 81% caused by the host.
Every speed claim requires a cheap verification check and a noise floor built from unchanged replicate runs.
If a claimed gain sits inside the spread of identical runs, it is noise rather than a real win.

## Why Faster Chip Programs Sometimes Fail to Speed Up Real Training

The lecture establishes a strict experiment loop: hold the workload, hardware, metric, and acceptance rule fixed, change one target, and keep only repeatable gains.
A case study on root-mean-square normalization inside the 16.5-billion model reveals a critical pitfall.

At 8,192 word pieces, a tuned Triton kernel ran in 23.8 microseconds, reaching 84% of the main-memory bandwidth ceiling.
The shipped 32-bit version took 147.3 microseconds, reaching only 14% of that ceiling.
Yet total wall-clock time for the Triton kernel was 83.5 microseconds, slower than standard compiled PyTorch at 28.8 microseconds.

Host dispatch overhead dominated whenever the workload stayed below 32,768 word pieces.
Improving kernel math alone cannot shorten wall-clock time when launching the kernel takes longer than running it.
The correct order is to eliminate launch overhead first, then shrink memory traffic.

## Why Sparse Attention and Isolated Changes Multiply Training Speed

DeepSeek-V4 extends sparsity from expert feed-forward layers into attention itself.
At 1 million word pieces, DeepSeek-V4-Pro uses 27% of the math and 10% of the saved history memory of DeepSeek-V3.2.
It achieves this by compressing past keys and values 4-fold or 128-fold.
In the 16.5-billion proxy, 16-bit weights, 16-bit gradients, and 32-bit optimizer states total 132 gigabytes globally.
Splitting those states across 8 chips uses 16.5 gigabytes per chip, leaving about 63.5 gigabytes of an 80-gigabyte chip for activations.

Running the stock model on 8 H100 chips at sequence length 2,048 started at 28.734 seconds per step.
That baseline reached only 3.85% compute utilization and 18.25 thousand word pieces per second.
Switching to native 8-way expert parallelism cut step time by 31.3% to 19.748 seconds.
Adding grouped expert math and a custom communication library alone actually ran 0.5% slower at microbatch size 1.
Replacing eager attention with sparse TileLang kernels cut step time another 26.9% to 14.520 seconds.

Compiling the hyper-connection mixer cut kernel launches from 74 down to 34.
That fusion dropped step time 5.5% to 13.721 seconds and saved 3.33 gigabytes of memory.
Moving gradient reduction and two 32-bit projections to 16-bit shaved step time to 13.341 seconds and peak memory to 38.83 gigabytes.
Finally, doubling the local microbatch from 1 to 2 raised throughput 32.5% to 9.005 seconds per step.
That final step reached 12.268% compute utilization and 58.22 thousand word pieces per second.
Each step proved that attributing gains requires measuring one isolated change at a time.

## How Multi-Node Expert Routing Avoids Sending Duplicate Copies Across Slow Cables

When experts live across multiple 8-chip machines, routing each word piece naively sends duplicate copies across slow inter-machine network links.
Instead, hierarchical dispatch deduplicates payloads twice before sending.
If one word piece selects three experts sitting on two chips inside a remote machine, only one copy crosses the inter-machine network rail.
A relay chip in the remote machine then uses fast intra-machine links to copy that vector to the target chips.
Each receiving chip expands and sorts rows into expert-major layout so one grouped matrix multiply runs all local experts together.

The return path reverses that hierarchy.
Each chip sums outputs for local experts sharing the same word piece.
Next, the relay chip adds partial sums across the remote machine, and one reduced sum crosses the network back home.

Inside a 64-chip fast-interconnect domain, Mixture of Kittens fuses pull dispatch, expert multiplies, and push return into one persistent kernel.
Dedicated communication processors move items while compute processors run ready expert blocks, sharing a bounded memory ring governed by chip counters.
On DeepSeek-V4-Flash across 64 GB200 chips, this fused path cut step time from 9.1640 seconds to 8.0644 seconds in 16-bit (+13.6%).
Running the same fused path in 8-bit cut step time further to 7.4245 seconds (+23.4%).

## Why Splitting Giant Models Across Stages Needs Careful Bookkeeping and Runtime Hygiene

Models exceeding 700 billion parameters, such as DeepSeek-V4-Pro at 1.573 trillion or Kimi K3 at 2.78 trillion, require splitting layers into sequential pipeline stages.
Automatic pipeline splitting must place embeddings on the first stage, output heads on the last stage, and rotary tables on every stage.
Converting numbered layer lists into explicit keyed dictionaries preserves original layer indices across stages so saved checkpoints still load cleanly.
Each stage's forward method must also be patched to accept intermediate tensors and return one plain tensor instead of a complex output object.

Even at 2.78 trillion parameters on 256 GB200 chips, host runtime pauses matter.
In Kimi K3, running Python garbage collection once every 10 steps raised throughput by 8.4% and shrank step-time spread from 1.7% to 0.1%.
Compiling pipeline stages concurrently cut first-step startup from 607 seconds to 71 seconds.
Every speed change still had to pass three correctness checks: layer-by-layer numerical match, identical training loss curves, and downstream benchmark checks.

## Five Whys Down to the Physical Limit of Waiting and Moving Data

1. Why did the stock 16.5-billion sparse model achieve only 3.85% compute utilization on 8 high-end chips?
Because unoptimized kernels, small loops over experts, frequent host launches, and tiny microbatches left the chip math units sitting idle most of the step.

2. Why did a faster normalization kernel running at 84% of memory bandwidth still lose in wall-clock time at 8,192 word pieces?
Because launching the kernel from the host took roughly 60 microseconds of overhead on top of 23.8 microseconds of actual chip work.

3. Why do sparse expert models slow down sharply when scaled across multiple machines?
Because routing each input to remote experts requires all-to-all communication over inter-machine network links that are much slower than intra-machine links.

4. Why do deduplicated relays, fused megakernels, and compiled fusion cut step times without changing the model math?
Because they eliminate redundant memory writes, duplicate network copies, and repeated launch gaps between short operations.

5. Why do kernel fusion, dispatch deduplication, and runtime garbage-collection control all target the same root cause?
Because arithmetic units finish work far faster than host dispatch, main memory, and network cables can feed them, hitting the fundamental limit of `waiting_or_movement`.

**Fundamental Limit:** `waiting_or_movement`

## Everyday Words Mapped to Formal Engineering Names

| Everyday Phrase Used Above | Formal Engineering Name |
| :--- | :--- |
| Out-of-the-box model wrapper | OOTB Path in NeMo AutoModel |
| End-to-end timeline recorder | NVIDIA Nsight Systems (`nsys`) |
| Host launch waiting overhead | CUDA kernel dispatch / launch overhead |
| Fraction of peak chip math achieved | Model FLOPs Utilization (MFU) |
| Splitting experts across chips | Expert Parallelism (EP) |
| Splitting model layers into sequential stages | Pipeline Parallelism (PP) / AutoPipeline |
| Splitting non-expert weights across chips | Fully Sharded Data Parallelism (FSDP2) |
| Splitting long sequences across chips | Context Parallelism (CP) |
| Compressing past attention history | Compressed Sparse Attention (CSA / HCA) |
| Fused dispatch, expert math, and combine kernel | Mixture of Kittens (MoK) |
| Direct chip-to-chip network write bypassing host | GPUDirect RDMA / NVSHMEM / NCCL GIN |

## A Concrete Test That Could Disprove This Explanation

Profile the 16.5-billion proxy model on 8 chips with all launches captured inside one static execution graph.
Also test sequence lengths above 32,768 word pieces.
If the custom Triton normalization kernel beats standard PyTorch in wall-clock time once launch dispatch is removed or amortized, the dispatch-floor explanation holds.
If wall-clock time remains worse even when host launch gaps measure zero in Nsight SQLite traces, then this explanation is false.
Similarly, if disabling inter-node deduplication on a 4-node run does not increase step time, network movement was not the active bottleneck.

## Source Record and Review Boundary

- **Pinned Source:** `raw-material/auto-ingested/lecture7.txt`
- **Pinned Source SHA-256:** `5083aa07466df5ce2e190658c2aa85b2a32242884be62ef566b9275bab7fe67d`
- **inspection_scope:** `complete_source_read`
- **claims_allowed:** `false`
- **review_status:** `draft_awaiting_meaning_review`
- **production_authorized:** `false`
