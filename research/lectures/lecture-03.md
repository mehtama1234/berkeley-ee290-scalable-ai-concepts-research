# Why Measuring Real Chip Activity Beats Guessing About Speed Limits

## Why Paper Estimates Alone Miss Half the Real Story

Counting math steps and moved bytes tells you what physical ceiling an operation should hit.
Yet real programs frequently run far below both the math ceiling and the memory-transfer ceiling at the same time.
When both numbers look empty, the physical speed limits did not suddenly shrink.
Instead, the chip itself is sitting partly idle between bursts of work.

Lecture 3 closes the engineering loop from prediction to proof.
Every investigation follows four strict steps: measure, form a hypothesis, apply one targeted change, and measure again.
If you cannot state a testable hypothesis explaining why a step is slow, you are not done diagnosing.

## How a Chip Chops Work Into Layers of Parallel Workers

To see why a chip sits idle, look at how work gets launched onto its 132 processing blocks.
A launched job forms a full grid made of many independent work chunks.
Each work chunk owns a slice of consecutive data elements, and the final chunk uses a safety mask for uneven sizes.
Inside each work chunk, individual workers run in lockstep teams of 32 that share one instruction stream.

If some workers in a 32-worker team take a different branch than others, the team must run both paths and mask lanes off.
Contiguous slices avoid that waste because every worker follows the same path.

Why does a processing block need many 32-worker teams loaded at once?
Fetching data from main chip memory takes hundreds of clock cycles.
Rather than sitting still during that wait, the processing block parks the waiting team and immediately runs another ready team.
The share of team slots filled on a processing block is called occupancy.

Occupancy fails in two opposite ways.
First, tiny workloads launch too few work chunks, leaving most of the 132 processing blocks completely empty.
Second, oversized work chunks hog local registers or scratchpad memory, so only one or two teams fit per block.
Without spare teams ready to run, every memory fetch creates dead idle time, and both speed ceilings look empty.
Tuning chunk size and team count adjusts occupancy, never mathematical accuracy.

## Why Combining Adjacent Steps Shrinks Memory Traffic Without Changing Math

Standard eager code runs one small step at a time.
Each step reads inputs from main memory, computes a tiny formula, and writes intermediate results back to main memory.
Consider a gated activation that transforms input `a` into intermediate `u`, then multiplies `u` by `b` to get `y`.
Running those two steps separately writes `u` out to main memory and immediately reads `u` right back.

Combining both steps into one fused program keeps `u` inside fast on-chip registers and deletes both memory trips.
The math count stays identical, while the byte denominator shrinks sharply.
Similarly, combining a residual addition into the step that produced its input removes a full extra read and write.
In vocabulary probability loss over 128,256 words, keeping probabilities on-chip instead of writing them out cuts both memory traffic and peak space.
For small helper steps, combining operations is the primary speed lever.

## How Real Measurements Separate Math Limits From Memory Limits

Good profiling collects two views together.
End-to-end metrics such as step time or words per second tell you whether the whole run improved.
Per-operation metrics such as duration, achieved math speed, achieved memory speed, and launch gaps tell you why.

Divide an operation's math count by its measured time to get achieved math speed.
Divide its moved bytes by its measured time to get achieved memory speed.
Three worked examples from the slides show how identical code shifts ceilings when input shapes change.

First, consider a large training matrix layer processing 8,192 text pieces at width 4,096 and hidden size 16,384 in 16-bit format.
It performs roughly 1.10 trillion math steps and moves about 470 megabytes.
At 1.20 milliseconds, it hits 917 trillion operations per second (93% of math peak).
Meanwhile, memory traffic reaches only 0.39 terabytes per second (12% of memory peak).
It is clearly math-bound, so speeding it up requires a faster matrix layout or lower number precision.

Second, consider a standalone residual addition on the same 8,192 text pieces at width 4,096.
It moves 201 megabytes for just 33.6 million adds.
At 70 microseconds, it hits 2.87 terabytes per second (86% of memory peak) and only 0.48 trillion operations per second.
It is clearly memory-bound, so the only real fix is combining it into a neighboring step.

Third, run that exact same matrix layer during single-word live reply generation, with batch size one.
Now it moves 134 megabytes of weights for just 134 million math steps, finishing in 50 microseconds.
It hits 2.7 terabytes per second (around 80% of memory peak) and only 2.7 trillion operations per second.
The exact same layer moved from the math ceiling to the memory ceiling simply because the batch shape shrank.

## Why Overall Chip Utilization Is a Symptom Rather Than a Diagnosis

Engineers often summarize training speed with one number: model compute utilization.
It divides conventional dense-layer math per step by step duration, chip count, and peak chip math speed.

Take a 7-billion-weight dense model running 65,536 text pieces per step across eight H100 chips in 0.70 seconds.
Using the `6 * P * N` heuristic gives 2.75 quadrillion math steps, yielding roughly 50% overall utilization.
Notice that a single training matrix multiply can sit at 93% of peak while overall utilization reads 50%.
The missing half hides in small helper steps, optimizer updates, chip-to-chip transfers, and idle gaps between launches.
In a real NVIDIA trace of fine-tuning Llama 2 7B, dense matrix steps took roughly 50% of chip time, while unfused elementwise glue took 16%.
Therefore, overall utilization is a symptom metric that signals wasted time, never a diagnosis of which wall broke.

## Why Training, Prompt Reading, and Word Generation Run on Different Clocks

Turning math counts into wall-clock training time follows one clean formula: total math divided by chip count, utilization, and peak chip speed.
You shorten training by adding chips, raising utilization, or changing the algorithm to need fewer math steps per text piece.

Live serving splits into two completely different clocks that should never share one utilization score.
Reading the user's prompt processes many words together at once, behaving close to a math-bound training pass.
Generating reply words runs one word per active conversation at a time, streaming weights and saved history under the memory ceiling.
Grouping more active users together raises weight reuse during generation, lowering dollar cost per word, but increases wait time per user.

## Five-Step Causal Chain From Empty Ceilings to Latency Hiding

1. Why do real chip traces often miss both the peak math ceiling and the peak memory ceiling at once?
Because processing blocks sit idle waiting on slow memory fetches, tiny launch gaps, or stalled dependencies instead of running ready work.

2. Why does a single slow memory fetch stall an entire processing block?
Because fetching from off-die memory takes hundreds of cycles, and the block has no spare ready worker teams to swap in.

3. Why do small helper steps create so many extra memory fetches and launch gaps in eager code?
Because each standalone operation reads full arrays from main memory and writes temporary results right back between launches.

4. Why cannot one overall utilization percentage tell you whether to combine steps, widen batches, or rewrite a matrix kernel?
Because overall utilization averages busy matrix math together with idle gaps, memory-bound glue, and network waits into a single blended number.

5. Why do occupancy, operation fusion, and batch shaping all target the same physical root cause?
Because of `waiting_or_movement`: every wasted trip to off-die memory and every unhidden fetch delay leaves compute silicon starving for data.

**Fundamental Limit Reached:** `waiting_or_movement`

## How to Disprove This Explanation

Take an unfused two-step gated activation running on an H100 chip where main memory bandwidth is near peak.
Combine both steps into a single fused program so the intermediate array never leaves on-chip registers.
If total runtime stays unchanged despite cutting main memory bytes moved by roughly half, this explanation fails.
Likewise, if shrinking a tiny single-word matrix workload increases occupancy while runtime worsens on an underfilled chip, the occupancy rule fails.

## Everyday Words Mapped to Formal Engineering Names

| Everyday Phrase Used Above | Formal Engineering Name | Plain Meaning in This Lecture |
| --- | --- | --- |
| Work chunk / program | Thread block (`tl.program_id`) | Independent slice of elements assigned to one processing block |
| Lockstep team of 32 workers | Warp (`num_warps`) | Group of 32 threads executing one shared instruction stream |
| Share of filled team slots | Occupancy | Fraction of a block's warp slots available to hide memory waits |
| Combining adjacent steps | Operation fusion | Keeping intermediate values on-chip to delete HBM round-trips |
| Overall compute utilization | Model FLOPs Utilization (MFU) | Symptom ratio of conventional model FLOPs/s to total hardware peak |
| Timeline trace tool | Nsight Systems (`nsys`) | Captures system timeline to locate idle gaps and dominant kernels |
| Per-step hardware counter tool | Nsight Compute (`ncu`) | Measures single-kernel achieved FLOPs/s, bandwidth, and occupancy |
| Prompt reading time | Time-to-first-token (TTFT) | Latency to process the input prompt (often compute-bound) |
| Word generation pace | Time-per-output-token (TPOT) | Per-word decode delay (often memory-bandwidth-bound) |

## Evidence and Governance Boundary

- **Pinned Source:** `raw-material/auto-ingested/lecture3.txt` (UC Berkeley Fall 2026, Lecture 3, 48 pages)
- **Pinned Source SHA-256:** `e1f200bd33192ffe5187d5ac1bcd9d313a597bcc6506ae9c71b86ea85f0ec3ef`
- **inspection_scope:** `complete_source_read`
- **claims_allowed:** `false`
- **review_status:** `draft_awaiting_meaning_review`
- **production_authorized:** `false`
- **Evidence Boundary:** All H100 numbers (132 SMs, 989 TFLOP/s, 3.35 TB/s, AI* ~ 295), worked examples (917 TFLOP/s GEMM, 2.87 TB/s residual add, 2.7 TB/s decode GEMM, 50% MFU on 7B model), and NVIDIA Llama 2 7B SFT trace shares (~50% GEMM, ~16% unfused elementwise) come strictly from the inspected slide text.
