# Lecture 8: Keeping Multi-Million-Dollar Training Runs Stable and Predictable

## Why Predicting the Next Word Piece Scales to Trillions of Examples

Pre-training teaches a model one direct task: given every earlier word piece in a passage, assign high probability to the next word piece.
Because every piece in raw text acts as its own label, teams need zero human annotation.
One forward pass with a backward-only mask computes every next-piece prediction in a sequence simultaneously.

Progress is tracked by average negative log-probability loss and its exponential, perplexity.
Perplexity equals the effective number of equally likely next choices.
A uniform guess across a 128,000-entry vocabulary has loss near 11.8 and perplexity 128,000, while loss 2.0 equals perplexity 7.4.

Loss per word piece only compares models sharing the exact same text splitter and evaluation set.
Raising Llama 3's vocabulary from 32,000 to 128,000 lifted English characters per piece from 3.17 to 3.94.
That larger vocabulary shrank total word pieces by about 20%.
Converting loss into bits per byte removes splitter differences, turning loss 2.0 at 3.94 bytes per piece into 0.73 bits per byte.

Frontier pre-training compute has grown roughly 5 times per year since 2020.
Llama 3 405B consumed 30.8 million H100 chip-hours, costing roughly 60 to 90 million dollars at 2 to 3 dollars per chip-hour.
At that price, any wasted day or late bug burns millions of dollars.

## Why Precision Choices, Batch Sizes, and Schedules Decide Whether Training Converges

Each training step computes predictions, measures loss, calculates gradients, clips oversized gradients, updates weights, and advances the learning-rate schedule.
Batch size in word pieces equals data-parallel replicas times microbatch size times accumulation steps.
Larger batches use hardware better, yet past the critical batch size extra pieces buy almost no extra learning progress.
Because that critical threshold rises as loss drops, Llama 3 405B ramped from 4 million to 8 million to 16 million pieces per step.

Packing joins multiple documents separated by end-of-document markers until every sequence is full, spending zero compute on blank padding.
Learning-rate schedules warm up slowly while weights are uncalibrated, then either decay smoothly over a fixed horizon or hold steady before a final cooldown.
Holding steady before cooldown lets teams decide when to stop, and lets them start cooldown early if late instability strikes.

Low-precision arithmetic doubles matrix-multiply speed on modern chips: an H100 reaches 989 trillion operations per second in 16-bit and 1,979 trillion in 8-bit.
However, small updates vanish when stored in coarse formats.
Near 1.0, adjacent 16-bit values sit 0.008 apart, while typical updates shift weights by 0.0001 to 0.001.
If updates run in 16-bit, most round straight to zero.

Mixed precision therefore multiplies in 16-bit, 8-bit, or 4-bit while keeping master weights, optimizer moments, normalization, and gradient sums in 32-bit.
Nemotron 3 Ultra trained on 20 trillion pieces using 4-bit blocks of 16 values.
It kept the last 15% of layers, attention projections, and embeddings in higher precision.
Smaller scaling blocks isolate extreme outlier values so one large number does not crush the precision of an entire tensor.

## How Compute Math Turns Hardware Specs Into Calendar Days

Dense pre-training requires roughly 6 multiply-add operations per parameter per word piece: 2 forward and 4 backward.
Consider Llama 3 405B on 15.6 trillion pieces across 16,384 H100 chips running at 400 trillion operations per second per chip.
Pure compute takes about 67 days and 26 million chip-hours.
That accounts for roughly 85% of the reported 30.8 million chip-hours.
The remaining 15% is lost to goodput drops — restarts, checkpoint writes, evaluations, and slower long-context stages.

Daily pre-training operations track throughput, total pieces per day, goodput, failure frequency, validation loss against small-run predictions, and manual interventions.
When daily progress drops, teams separate slow execution speed from lost uptime before changing code, data, or cluster layout.

## Why Hardware Stops, Numerical Spikes, and Silent Bugs Require Different Defenses

Large runs fail in three distinct ways.
Hard stops from chip, memory, or network faults appear immediately and usually recover automatically from the latest checkpoint.
Loss divergences show up in loss and gradient norms within hours and require rolling back and changing the recipe or precision.
Silent bugs include broken masks, shifted labels, wrong data mixes, and repeated data after resume.
Because they look normal in training loss and surface only in evaluations, silent bugs cost the most.

Hard failures are routine at cluster scale.
Over 54 days, Llama 3 405B hit 419 unexpected stops — one every 3.1 hours.
Hardware caused 78% of those stops, including 148 faulty chips and 72 memory failures.
Automated recovery kept goodput above 90%, leaving only 3 incidents needing heavy human intervention.
Optimal checkpoint spacing balances write pause $\delta$ against mean time between failures $\tau$ via $\Delta^* \approx \sqrt{2\delta\tau}$.
With failures every 3 hours and a 1-minute pause, checkpointing every 19 minutes minimizes overhead at roughly 10%.

Before loss spikes appear, unclipped gradient norms usually jump or drift upward.
OLMo 2 removed most spikes with fixed-scale initialization, sublayer normalization, query-key normalization, and zero weight decay on embeddings.
It also lowered Adam's epsilon to $10^{-8}$, added output logit penalties, and filtered documents with 32 or more repeated phrases.
Marin 32B suffered repeated spikes until adding query-key normalization, even though an 8-billion run had looked clean without it.
Nemotron 3 Ultra diverged at 8 trillion pieces after moving output-layer gradient sums to 16-bit, which rounded away tiny multi-piece prediction gradients; restoring 32-bit fixed it.
At 16 trillion pieces, an unexplained divergence forced a rollback to 15 trillion pieces and an early cooldown.

## Why Teams Spend Most Development Compute on Small Runs Before Launch

Because full runs take months, teams decide almost everything using small test runs first.
Olmo 3 spent 82% of its total chip-hours on development runs rather than the final model.
Llama 3 built a size ladder from 40 million to 16 billion parameters to predict its 405-billion run's optimal split and final accuracy.

Width-transfer scaling rules adjust per-layer learning rates and initializations so settings tuned on a 40-million model transfer directly to billion-scale widths.
Short decay tests over candidate data mixes reveal domain gains within tens of billions of pieces instead of full runs.
Pre-registering the expected final loss from the size ladder gives teams an objective alarm whenever the real run drifts off trend.

## Five Whys Down to the Physical Limit of Delayed Feedback

1. Why do multi-week pre-training runs waste millions of dollars when a recipe, precision, or data bug slips through?
Because fixing a late divergence or silent masking error forces rolling back trillions of word pieces or restarting the run.

2. Why can teams not simply tune every learning rate, data mix, and stability guard directly on the full model?
Because one full run takes weeks across thousands of chips, making direct trial and error too slow and too costly.

3. Why do some instabilities appear only after trillions of word pieces or only at larger model sizes?
Because small numerical rounding errors, unbounded attention scores, and weight-norm drift accumulate gradually over millions of steps before crossing a blow-up threshold.

4. Why are silent data and masking bugs even more damaging than hardware crashes that halt the cluster every three hours?
Because hardware crashes trigger immediate automatic checkpoint restarts, while silent bugs produce smooth training loss curves and only reveal themselves in delayed domain evaluations.

5. Why do size ladders, unclipped gradient monitors, per-domain held-out sets, and optimal checkpoint spacing govern modern pre-training?
Because slow error detection and long recovery loops dominate the cost of every mistake, hitting the fundamental limit of `feedback_or_delay`.

**Fundamental Limit:** `feedback_or_delay`

## Everyday Words Mapped to Formal Engineering Names

| Everyday Phrase Used Above | Formal Engineering Name |
| :--- | :--- |
| Short word piece | Token |
| Effective number of equally likely next choices | Perplexity (PPL) |
| Splitter-independent compression loss | Bits per byte (BPB) |
| Joining documents without blank filler | Sequence packing |
| Holding learning rate steady before final cooldown | Warmup-Stable-Decay (WSD) schedule |
| Fraction of wall-clock time spent training | Goodput |
| Average hours between cluster stops | Mean Time Between Failures (MTBF) |
| Normalizing queries and keys before dot products | QK-Norm |
| Small penalty keeping output normalizers bounded | z-loss |
| Width-transfer scaling rules for learning rates | Maximal Update Parametrization (µP) |
| Short decay test on candidate data | Microanneal |

## A Concrete Test That Could Disprove This Explanation

Run a 32-billion-parameter pre-training job with output-layer gradient reductions switched from 32-bit to 16-bit and without query-key normalization or repetition filtering.
Monitor unclipped gradient norms and multi-piece prediction losses at every step.
If neither gradient norms nor auxiliary losses rise ahead of main-loss divergence, this stability explanation is disproved.
The same holds if 16-bit gradient reductions match 32-bit loss through 8 trillion word pieces.
Likewise, if doubling checkpoint pause time does not shift the minimum-overhead checkpoint spacing according to $\sqrt{2\delta\tau}$, the checkpointing model fails.

## Source Record and Review Boundary

- **Pinned Source:** `raw-material/auto-ingested/lecture8.txt`
- **Pinned Source SHA-256:** `47fb10cbe19f308f5c7d4624e111cc49d5fabfb1c197a161a7b92ecee2fe610c`
- **inspection_scope:** `complete_source_read`
- **claims_allowed:** `false`
- **review_status:** `draft_awaiting_meaning_review`
- **production_authorized:** `false`
