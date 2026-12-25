# Lecture 6: Keeping Temporary Comparison Tables Off Slow Main Memory

## Why Comparing Every Word Piece Against Every Other Word Piece Overwhelms Chip Memory

A language model reads text as a sequence of short word pieces.
To connect context across a passage, each position compares itself against every earlier position.
That comparison builds a square grid of match scores whose size grows with the square of sequence length.

At 32,768 word pieces, one score grid in 16-bit numbers takes 2 gigabytes for a single attention head.
With 64 heads, one layer alone needs 128 gigabytes just to store its score grid.
A standard chip cannot hold that grid inside its tiny, fast on-chip workspace.

Standard implementations therefore write the full score grid out to large, slower main chip memory.
Next, they read that whole grid back to turn raw scores into normalized weights.
Then they write the weight grid out again and read it back a third time to mix values.
The math in normalization is tiny compared to the bytes moved back and forth.
The chip spends most of its clock waiting on slow memory transfers rather than multiplying numbers.

## How Keeping Three Running Numbers Per Row Eliminates the Giant Table

A single row of output is a weighted average of value vectors across all positions.
You can compute that exact average in small blocks without ever saving the full table.
However, averaging two block outputs directly gives the wrong answer when blocks carry different total weights.

The lecture proves this with a small numerical check.
Block A has weights 1 and 1 on values 0 and 2, giving total weight 2 and local average 1.
Block B has weight 6 on value 4, giving total weight 6 and local average 4.
The true combined average is $(2 \times 1 + 6 \times 4) / 8 = 3.25$, not the unweighted average $2.5$.

Online normalization solves this by keeping a tiny running summary for each query row inside fast on-chip memory.
That summary holds only two scalar numbers and one output vector: the highest score seen, the rescaled total weight, and the rescaled weighted sum.
When a new block arrives with a larger maximum score, the chip rescales the old totals downward before adding the new block.
Because those three items stay tiny regardless of sequence length, the full score and weight tables never touch slow memory.

Saved activation memory drops from quadratic in sequence length to linear in sequence length.
Total multiply-add work stays identical, and final outputs match up to tiny floating-point rounding differences.
During the backward learning pass, the chip saves only inputs, outputs, and one summary number per row.
It reloads small blocks and recomputes scores on the fly, trading extra cheap math for huge memory savings.

## How Later Chip Program Designs Remove Idle Gaps Between Math Steps

Even after removing the giant memory writes, early block kernels left chip math units partly idle.
The second generation split query rows across more independent worker groups and reduced non-multiply work.
The third generation overlapped asynchronous memory copies, matrix multiplies, and score normalization on Hopper hardware.
It also introduced an 8-bit calculation path that trades small rounding error for higher math throughput.

## Why Splitting One Long Sequence Across Many Chips Hits a Network Limit

When a single sequence exceeds one chip's memory, engineers split its word pieces across multiple chips.
Local per-position layers run independently on each chip.
Attention still needs keys and values held on other chips.

One method keeps each chip's queries in place and passes key-value chunks around a ring of chips.
Four chips complete one local round plus three neighbor exchanges, merging each partial result with the same running summary math.
With long local chunks, each chip computes on the current chunk while the network fetches the next one.

That overlap faces a hard scaling limit at fixed total sequence length.
Doubling the number of chips cuts local math per round by four, because attention math scales with the square of chunk length.
Doubling the number of chips only cuts the network payload per round by half.
Eventually, transfers take longer than math and chips stall waiting on the network.

Causal masking creates a second imbalance when early positions only look backward.
In an 8-position example split into four contiguous chunks, the four chips do 3, 7, 11, and 15 units of work.
Pairing early and late positions on each chip balances the workload evenly to 9, 9, 9, and 9 without changing global positions.

A second exchange strategy trades sequence splits for head splits through an all-to-all swap across chips.
Each chip runs full-sequence attention on its assigned heads, then swaps back to restore sequence ownership.
This method breaks down when a model has fewer key-value heads than chips.
During text generation, keeping past keys and values split across chips adds memory capacity and bandwidth.
However, every generated piece then requires broadcasting the query and merging partial summaries.

## Why Sparse Expert Layers Waste Hardware Unless Math and Routing Fit Together

Modern sparse models send each word piece to only a small set of chosen subnetworks called experts.
Making experts narrower while picking twice as many keeps math roughly fixed, yet doubles expanded temporary buffers.
Adding more total experts while keeping the chosen count fixed shrinks the average items per expert.
Small per-expert batches leave fixed-size hardware math blocks partly empty and slow.

The SonicMoE case study attacks these costs in four concrete steps.
First, it fuses input gathering directly into the matrix-multiply memory loads.
Second, it drops large temporary expert buffers after forward use and recomputes the elementwise activation during backward, while never recomputing matrix multiplies.
Third, it overlaps finishing work and memory stores for one block with the matrix multiply of another block.
Fourth, it optionally rounds each expert's assigned item count up or down to a whole block multiple using router scores.
In a 4-item block example, rounding 5 assignments down to 4 removes 3 wasted padded rows by dropping 1 assignment.
Unlike fusion and recomputation, count rounding changes which experts process which inputs, so teams must test whether model quality holds.

## Five Whys Down to the Physical Limit of Waiting and Moving Data

1. Why do standard attention and sparse expert layers run far below a chip's peak arithmetic speed?
Because they repeatedly write and reread huge intermediate grids and padded expert buffers in slow main chip memory.

2. Why do standard implementations write those intermediate grids to slow main memory at all?
Because score tables grow with the square of sequence length and quickly exceed the tiny fast memory sitting next to the math units.

3. Why does moving data to and from main memory slow down the whole calculation so severely?
Because elementwise steps such as score normalization, activation functions, and buffer gathering perform very few arithmetic operations per byte moved.

4. Why cannot adding more chips indefinitely hide data movement during long-sequence attention?
Because splitting a fixed sequence across twice as many chips shrinks local quadratic math fourfold while shrinking linear network transfers only twofold.

5. Why do all three designs — online block attention, balanced sequence exchange, and fused expert kernels — converge on the same bottleneck?
Because chip arithmetic outpaces both main-memory bandwidth and inter-chip network links, hitting the fundamental limit of `waiting_or_movement`.

**Fundamental Limit:** `waiting_or_movement`

## Everyday Words Mapped to Formal Engineering Names

| Everyday Phrase Used Above | Formal Engineering Name |
| :--- | :--- |
| Short word piece | Token |
| Tiny fast on-chip workspace | On-chip SRAM / shared memory |
| Large slower main chip memory | High-Bandwidth Memory (HBM) |
| Keeping three running numbers per row | Online softmax / FlashAttention |
| Splitting one long sequence across chips | Context Parallelism (CP) |
| Passing key-value chunks around a circle | Ring Attention |
| Trading sequence splits for head splits | DeepSpeed-Ulysses (AllToAll) |
| Models that pick a few subnetworks per input | Mixture of Experts (MoE) |
| Running several experts' grid multiplies in one launch | Grouped GEMM |
| Recomputing the activation function during backward | SwiGLU recomputation (SonicMoE) |
| Rounding expert item counts to block multiples | Token rounding |

## A Concrete Test That Could Disprove This Explanation

Run standard materialized attention and block-streaming attention at sequence length 32,768 on hardware whose main-memory bandwidth scales up tenfold while math speed stays fixed.
If standard attention matches block-streaming runtime once main-memory waiting disappears, then `waiting_or_movement` is confirmed as the cause.
Conversely, if block-streaming attention still wins when main memory is as fast as on-chip memory, then this memory-traffic explanation is wrong.
For SonicMoE count rounding, compare unchanged top-k routing against rounded routing on identical training data.
If quality drops enough to require more training steps than the speedup saves, count rounding fails.

## Source Record and Review Boundary

- **Pinned Source:** `raw-material/auto-ingested/lecture6.txt`
- **Pinned Source SHA-256:** `005c5c255d82d33721bbb57feadc4f884ed5949ec1e346efca9a752a293f7de0`
- **inspection_scope:** `complete_source_read`
- **claims_allowed:** `false`
- **review_status:** `draft_awaiting_meaning_review`
- **production_authorized:** `false`
