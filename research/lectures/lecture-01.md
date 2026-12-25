# Why Building Large Software Systems Requires Designing Every Stage Together

## Why a Trained Model Alone Is Not a Usable System

Most beginners think building a large language system ends once training finishes.
In UC Berkeley's Fall 2026 course taught by Professors Anant Sahai and Jiantao Jiao, the opening lesson rejects that view.
A trained set of learned numbers is only one piece of a larger machine.
To serve real people, a team must deliver three connected results.

First comes a base model built from broad reading data and a text-splitting map.
Second comes a tuned model shaped to follow instructions, use external tools, and refuse harmful requests.
Third comes a live serving system with speed controls, safety checks, and ongoing health monitoring.
Most user value and most engineering pain live in that third layer.
Yet that final system cannot succeed if earlier stages made careless design choices.

## How Small Early Choices Create Expensive Late Failures

Errors in large language systems rarely stay trapped inside one step.
Instead, early shortcuts compound as work moves forward across seven stages, numbered zero through six.

1. Stage zero defines the exact target, user task, quality tests, and dollar limits before spending machine time.
2. Stage one picks the structural blueprint of layers, memory layout, and active parameter count.
3. Stage two runs broad self-supervised learning over cleaned, deduplicated text to create the base model.
4. Stage three shapes behavior using structured instruction examples, preference rankings, and interactive environments.
5. Stage four tunes live serving speed, request grouping, and number compression to stay within response-time limits.
6. Stage five wraps the model in retrieval, external tools, output format checks, and safety filters for real users.
7. Stage six runs controlled experiments to produce verified evidence that sharpens the next full build cycle.

A poor structural blueprint in stage one can make stage two unstable or make stage four painfully expensive.
Weak base learning in stage two leaves no room for stage three to repair missing skills.
Sloppy behavior tuning in stage three produces answers that impress in demos yet break inside real applications.
Slow serving in stage four drives users away even when the underlying answers are strong.

Every stage must produce a concrete, versioned output that you can inspect and measure.
If a team cannot name and verify the output of a stage, that stage is not finished.

## Why Two Mental Maps Keep Engineering Teams Aligned

To avoid getting lost, the course teaches two coordinate systems that work together.
The first map tracks time across stages zero through six, from defining goals to shipping products and running research.
The second map tracks five vertical software and hardware layers from top to bottom.

At the top sit workloads such as data cleaning, learning, testing, serving, and safety checks.
Below them sit training frameworks and live serving engines.
Below those sit distributed compute schedulers that coordinate jobs across many machines.
Next comes cluster orchestration software that allocates machines and containers.
At the bottom sits the physical hardware of processors, fast network cables, and storage drives.

When a live system turns slow, costly, or unreliable, engineers use these two maps to pinpoint the exact failing layer.
Then they apply the smallest targeted fix at that layer rather than guessing blindly.

## Why Quality Thinking and Speed Thinking Must Operate Together

Large-scale engineering fails whenever a team holds only one perspective.
The model view focuses on answer quality, loss curves, curated data mixes, and careful task testing.
If a team holds only the model view, they build smart weights that blow past memory, speed, and dollar limits.

The systems view starts from strict delivery limits such as wait times, memory ceilings, and operating cost.
If a team holds only the systems view, they build a fast machine that fails to learn useful behavior.
Good discussions always pair both sides with hard numbers.
A systems discussion without timing, memory, dollar, or failure numbers is just guesswork.
A modeling discussion without clear task tests and data alignment is equally empty.

## Why Training Engines and Serving Engines Obey Different Rules

Even when training and live serving run the exact same learned numbers, they solve opposite physical problems.
Training engines aim to push massive batches of text through the hardware at maximum total speed.
They must keep backward math numerically stable while syncing updates across many processors.

Serving engines instead face live user requests arriving at unpredictable moments.
They must answer quickly while juggling many concurrent conversations at once.
Here, storing each active conversation's growing memory history becomes the main space limit.
Serving engines rely on continuous request grouping, smart scheduling, timeouts, and retry rules to protect user experience.
Anyone who has only trained models will be surprised by serving physics, and vice versa.

## Why Fleet Management Changes How Hardware Feels

In this Berkeley course, NVIDIA sponsors eight servers, each holding eight H100 processors, totaling sixty-four chips.
Eight student groups of four each receive one dedicated eight-chip server for the entire semester.
Having a private server removes waiting lines, which is a rare luxury.

At industrial fleet scale, such as NVIDIA's multi-region infrastructure, no single team owns a machine.
Thousands of processors and petabytes of storage serve global workloads at once.
Dedicated scheduling teams balance fairness, chip occupancy, power draw, and failure recovery across the entire fleet.
An idle chip held by one job is a chip stolen from another team's urgent work.

## Five-Step Causal Chain From Isolated Training to Coupled Systems

1. Why do teams fail when they treat a large language project as a single training run?
Because real users only experience the final live service, where slow responses, high cost, or broken tool formatting ruin strong weights.

2. Why cannot teams simply fix speed, cost, or behavior problems after training finishes?
Because early blueprint and data choices lock in memory size, math volume, and base skill ceilings for every later stage.

3. Why do those early choices lock in later limits across the whole software stack?
Because training frameworks, serving engines, network links, and memory chips all operate on the exact shapes chosen in stage one.

4. Why does optimizing one stage in isolation routinely break a different stage?
Because each stage trades off three competing goals: mathematical correctness, processing speed per dollar, and operational reliability.

5. Why can no clever software patch erase those trade-offs once a hard limit is crossed?
Because the system hits a `boundary_constraint`: physical memory ceilings, response-time budgets, and dollar limits bind all seven stages at once.

**Fundamental Limit Reached:** `boundary_constraint`

## How to Disprove This Explanation

Take a base model blueprint designed purely for stage-two loss without checking stage-four memory or response-time budgets.
Deploy it under strict live response-time limits and fixed server cost without changing its blueprint or compressing its weights.
If that isolated blueprint consistently beats a co-designed blueprint on both answer quality and cost per served user, this explanation fails.
Similarly, if teams routinely hit high quality on unmeasured skills without tracking them from stage zero, the measurement rule fails.

## Everyday Words Mapped to Formal Engineering Names

| Everyday Phrase Used Above | Formal Engineering Name | Plain Meaning in This Lecture |
| --- | --- | --- |
| Learned numbers | Model weights / parameters | The stored values adjusted during learning that shape outputs |
| Text-splitting map | Tokenizer | The fixed table turning raw text into numbered pieces |
| Broad self-supervised learning | Pre-training (Stage 2) | Learning general patterns from large cleaned text collections |
| Behavior shaping | Post-training (Stage 3: SFT, RLVR) | Turning general skill into instruction following, tool use, and safety |
| Live serving engine | Inference engine (TRT-LLM, vLLM, SGLang) | Software tuned for fast, concurrent live user answers |
| Growing conversation memory | KV cache | Stored past conversation state needed during live replies |
| Response-time and cost limits | Service Level Objectives (SLOs) | Hard numerical targets for speed, cost, and uptime |
| Multi-region hardware fleet | NVIDIA MARS | Global multi-cluster infrastructure managed for occupancy and power |
| Controlled isolation test | Ablation | Changing one part at a time to prove what caused a gain |

## Evidence and Governance Boundary

- **Pinned Source:** `raw-material/auto-ingested/lecture1.txt` (UC Berkeley Fall 2026, Lecture 1, 55 pages)
- **Pinned Source SHA-256:** `f4fa01690553d493a41f27ace5c363b0758ab11aa338094758f689c5519df80e`
- **inspection_scope:** `complete_source_read`
- **claims_allowed:** `false`
- **review_status:** `draft_awaiting_meaning_review`
- **production_authorized:** `false`
- **Evidence Boundary:** All course structure, grading weights (50% research project, 35% assignments, 10% explainer video, 5% attendance), hardware counts (8 nodes of 8 H100s), and lifecycle stages come strictly from the inspected slide text. No external benchmarks or unverified performance claims were added.
