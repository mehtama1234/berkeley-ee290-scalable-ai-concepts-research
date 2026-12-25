# Why Moving Data Limits Modern Chips More Often Than Doing Math

## Why Every Speed Question Comes Down to Two Physical Ceilings

When engineers say an artificial intelligence system feels slow, they always mean a user-visible clock.
During learning, that clock is time per update step or cost per processed text piece.
During live replies, that clock is wait time before the first word appears and delay between each generated word.

Under the hood, a single compute chip faces two hard physical speed limits.
The first limit is peak math speed: how many arithmetic operations the chip can finish each second.
The second limit is memory transfer speed: how many bytes of data can travel between main chip memory and the math units each second.

Every operation needs a fixed count of math steps and a fixed count of moved bytes.
Therefore, an operation can never finish faster than its math time or its memory-transfer time, whichever is larger.
No software trick can break those two physical ceilings.

## What Lives Inside a Modern Compute Chip and Server Box

To see why data movement dominates, inspect an NVIDIA H100 chip from the outside in.
Its main compute silicon spans 814 square millimeters, holds 80 billion transistors, and draws up to 700 watts.
Surrounded by five active stacks of high-speed memory totaling 80 gigabytes, it transfers data at 3.35 terabytes per second.
Its dense 16-bit matrix math engines reach roughly 989 trillion operations per second.

Inside that silicon sit 132 active processing blocks.
Each block holds tiny, ultra-fast scratchpads: 256 kilobytes of registers and 256 kilobytes of local fast memory.
All 132 blocks share a central 50-megabyte middle cache before reaching the off-die 80-gigabyte main memory.
Four specialized matrix engines per block (528 total) deliver almost all peak math speed by multiplying tiny 16-by-16 grids.
Regular scalar cores handle simple one-by-one math at about 67 trillion operations per second, fifteen times slower.

Zoom out to an eight-chip server box, and a third wall appears.
Each chip reads its own memory at 3.35 terabytes per second.
Talking to another chip inside the same server drops roughly seven times to 450 gigabytes per second each way.
Talking across network cables to another server drops roughly nine times again to 50 gigabytes per second per link.

## How Work per Moved Byte Predicts Which Ceiling Strikes First

Engineers summarize any step using one ratio: total math operations divided by total bytes moved from main memory.
Call this ratio math-per-byte.
Dividing a chip's peak math speed by its peak memory speed gives the exact balance point of the hardware.

On an H100 doing 16-bit matrix math, 989 trillion divided by 3.35 trillion equals roughly 295 math steps per byte.
That number is the hardware's critical turning point.
If an operation does fewer than 295 math steps per moved byte, the math units sit idle waiting for data.
It is trapped under the memory-transfer ceiling.
Only when an operation exceeds 295 math steps per byte can it possibly reach the math ceiling.

Watch one crucial accounting rule.
When estimating bytes on paper, engineers usually count only reading inputs, reading weights, and writing outputs once.
That simple count is a lower bound, because real programs often re-read spilled data.
Because the denominator is a lower bound, the paper ratio is an optimistic upper bound.
If even that optimistic ratio sits below 295, the step is guaranteed to be memory-bound.
If it sits above 295, reaching the math ceiling is only possible, not guaranteed.

## Why Matrix Multiplication Reuses Data While Small Helper Steps Starve

Most learned layers in a language model multiply a grid of text representations by a grid of learned weights.
Multiplying an `m`-by-`r` grid by an `r`-by-`n` grid takes roughly `2 * m * n * r` math steps.
Training adds backward updates, costing roughly three times the forward math, or about `6 * P * N` total steps.
Here `P` is the dense learned weight count and `N` is the count of training text pieces.

Whether a matrix multiply hits the math ceiling depends directly on how many text pieces run together.
When the batch of text pieces is tiny, reading the giant weight table dominates memory traffic.
In 16-bit format (2 bytes per number), math-per-byte equals roughly the count of text pieces processed together.
During one-at-a-time live reply generation, that count is near one, far below 295.
The chip streams massive weight tables just to do tiny math, starving the matrix engines.

When thousands of text pieces run together during training or prompt reading, each weight byte gets reused thousands of times.
Math-per-byte climbs past 295 until it levels off at a width-limited ceiling, letting the matrix engines run full speed.

By contrast, small helper steps between matrix layers never reuse data well.
Adding two equal-sized grids together reads two grids and writes one grid for just one add per number.
In 16-bit format, that yields only one-sixth of a math step per byte, roughly 1,800 times below 295.
Normalization layers stream the full grid through memory multiple times to compute averages and rescale values.
Probability normalization over a sequence scales math and memory traffic together, keeping its ratio flat and low.
Unless combined into neighboring steps, these helper steps stay permanently trapped under the memory ceiling.

## Why Long Text Sequences Trigger Two Different Scaling Walls

Inside each model layer, self-comparison lets every text position look at every earlier position.
Comparing all pairs of positions takes math proportional to sequence length squared times model width.
Naive code writes the giant square score table and probability table out to main memory and reads them back.
When sequence length grows large, that extra traffic locks naive comparison at a low, flat math-per-byte ratio.

Tiled comparison kernels keep tiny score blocks inside fast on-chip scratchpads and compute running statistics on the fly.
They never write the giant square tables to main memory, cutting memory traffic sharply and raising math-per-byte.
Yet tiling does not erase the squared math count itself.
Once sequence length passes six to eight times model width, squared math overtakes linear layers.
At width 7,000, that crossover hits around 42,000 to 56,000 positions.
Even with causal half-triangle kernels, that crossover simply doubles to twelve to sixteen times model width.

Meanwhile, during live reply generation, the model saves past keys and values for every layer to avoid recomputing them.
Each generated word must stream that entire growing history from main memory.
Reducing the count of shared key-value groups shrinks that memory traffic directly without shrinking query math.

## Five-Step Causal Chain From Slow Runs to Data Movement Limits

1. Why do powerful chips often achieve only a small fraction of their advertised math speed?
Because many steps finish math much faster than main memory can feed fresh numbers into the compute die.

2. Why cannot main memory keep up with the math units on every step?
Because an H100 performs roughly 295 math steps in the time needed to move just one byte from main memory.

3. Why do some layers beat that 295-to-1 gap while other layers fall far short?
Because large batched matrix multiplies reuse each loaded byte hundreds of times, whereas single-word replies and helper steps touch each byte once.

4. Why does increasing sequence length fail to help naive self-comparison reuse memory?
Because naive code writes full square intermediate tables back to main memory, growing traffic as fast as math grows.

5. Why does every single-chip speed bottleneck ultimately trace back to physical transport?
Because of `waiting_or_movement`: electrical wires between off-die memory stacks and on-die math engines carry far fewer bytes per second than transistors can compute.

**Fundamental Limit Reached:** `waiting_or_movement`

## How to Disprove This Explanation

Take a standalone element-addition step in 16-bit precision whose paper math-per-byte is one-sixth.
Run it on an H100 chip and measure its actual runtime.
If speeding up scalar math circuits while holding main memory bandwidth fixed at 3.35 terabytes per second makes that step noticeably faster, this explanation fails.
Similarly, if single-word matrix multiplication speeds up without raising batch size or memory bandwidth, the data-movement model fails.

## Everyday Words Mapped to Formal Engineering Names

| Everyday Phrase Used Above | Formal Engineering Name | Plain Meaning in This Lecture |
| --- | --- | --- |
| Main chip memory | HBM3 (High-Bandwidth Memory) | Off-die stacked memory holding 80 GB at 3.35 TB/s on H100 |
| Processing block | Streaming Multiprocessor (SM) | One of 132 compute units on the GH100 silicon die |
| Specialized matrix engine | Tensor Core | Hardware unit multiplying small tiles at 989 TFLOP/s dense BF16 |
| Math-per-byte ratio | Arithmetic Intensity (AI) | Total FLOPs divided by bytes transferred to and from HBM |
| Critical turning point | Roofline knee (`AI*`) | Ratio of peak compute to peak bandwidth (~295 FLOPs/byte on H100) |
| Helper steps | Glue ops (LayerNorm, residual add, softmax) | Low-reuse steps trapped under the memory-transfer ceiling |
| Tiled comparison kernel | FlashAttention | Algorithm keeping score blocks on-chip to skip writing square tables |
| Shared key-value groups | GQA / MQA | Sharing fewer key-value heads across query heads to shrink memory traffic |
| Model width and hidden size | `D` and `F` | Feature counts controlling linear-layer parameters and math |

## Evidence and Governance Boundary

- **Pinned Source:** `raw-material/auto-ingested/lecture2.txt` (UC Berkeley Fall 2026, Lecture 2, 86 pages)
- **Pinned Source SHA-256:** `7da949be86b1e36a56628120a710b0ee1c35b13f20884c1c84a79326bcb71a39`
- **inspection_scope:** `complete_source_read`
- **claims_allowed:** `false`
- **review_status:** `draft_awaiting_meaning_review`
- **production_authorized:** `false`
- **Evidence Boundary:** All H100 specifications (814 mm2, 80B transistors, 700 W, 132 SMs, 528 Tensor Cores, 989 TFLOP/s dense BF16, 67 TFLOP/s FP32, 3.35 TB/s HBM, 450 GB/s/dir NVSwitch, 50 GB/s NDR InfiniBand), FLOP formulas, byte bounds, and crossover ratios come strictly from the inspected slide text.
