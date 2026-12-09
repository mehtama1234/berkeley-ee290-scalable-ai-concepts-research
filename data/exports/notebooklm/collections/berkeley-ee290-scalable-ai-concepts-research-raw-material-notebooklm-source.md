# berkeley-ee290-scalable-ai-concepts-research — Collection: raw-material

> Auto-compiled by Signal-Desk Backfill Engine (`2026-12-07`) | Files: 25

## Source: `raw-material/auto-ingested/explainer-20video-20assignment.txt`

SOURCE_URL: https://scalable-ai.eecs.berkeley.edu/F2026/assets/Explainer%20Video%20Assignment.pdf

=== PAGE 1/1 ===
1
SCALABLE AI / FALL 2026
Explainer Video Assignment
Individual assignment
Each student records one individual explainer video on a course topic. Imagine explaining your topic to a
classmate who missed the lecture and wants to understand it in depth. Explain the concept clearly and
simply, as naturally as you would explain it to a friend.
Add your name next to your chosen topic in the topic sign-up sheet. The descriptions are examples; you
may take a different direction as long as you go deeper than the lecture slides.
Full marks require both depth beyond the lecture through your own exploration and explanation without
a script. Understand the topic well enough to explain it in your own words.
Format expectations
Record yourself using a whiteboard or blackboard rather than slides. Aim for about 10 minutes as
an approximate target. We prefer an unedited video; editing is not required. Focus on your explanation
rather than production quality.
Assessment rubric
The assignment is worth 10% of your overall course grade; the rubric totals 100% of the
assignment grade. Satisfactory completion of every course component, including this assignment, is
required to pass the course.
Criterion Weight Expectations
Technical accuracy and
understanding 40% Explain the topic correctly, including the reasoning behind the key ideas.
Depth beyond lecture 30%
Extend the lecture material through independent reading or
analysis. Explain what you learned rather than simply
repeating the slides.
Clarity of explanation 20%
Organize the explanation logically, define unfamiliar terms,
and use examples or diagrams to make the ideas
understandable to classmates.
Delivery 10%
Make eye contact with the camera while speaking, write
clearly and large enough for the whiteboard or blackboard to
be legible, and explain in your own words without reading
from a script.
Video editing and production quality are not graded.
Due dates
Lectures on or before October 14, 2026: November 14, 2026.
Later lectures: one calendar month after the lecture date.

## Source: `raw-material/auto-ingested/hypothesis-20statement.txt`

SOURCE_URL: https://scalable-ai.eecs.berkeley.edu/F2026/assets/Hypothesis%20Statement.pdf

=== PAGE 1/1 ===
SCALABLE AI / FALL 2026
Hypothesis Statement v1
Due Tuesday, September 23; a paragraph or two per group
The hypothesis statement is the first project milestone. Proposal v2, due October 7, is where the full plan
and budget get worked out, and staff will help shape scope in between. Two things are required.
1. Pick a project topic. Describe the topic in a few sentences. Draw on the research directions
note, mix ideas across it, or propose something else entirely. State the question you want to answer as a
hypothesis, including the effect you expect and what evidence would change your mind.
2. Plan one experiment you can start soon. Describe one concrete experiment your group could
begin in the next week or two with the compute you have. Give the baseline, the one thing you will
change, the measurement that will tell you whether the hypothesis is holding up, and a rough estimate of
the compute the run needs. Aim for a small pilot that produces a real measurement early.
1

## Source: `raw-material/auto-ingested/lecture1.txt`

SOURCE_URL: https://scalable-ai.eecs.berkeley.edu/F2026/assets/lecture_slides/lecture1.pdf

=== PAGE 1/55 ===
Scalable AI: Bridging Theory,
Understanding, and Practice
Fall 2026
UC Berkeley

=== PAGE 2/55 ===
Lecture 1: Course Overview and the Modern AI Stack
Large-Scale AI as an End-to-End Engineering Discipline
Scalable AI: Bridging Theory, Understanding, and Practice 2/48

=== PAGE 3/55 ===
Who Will You Be Building With This
Semester?
Large-Scale AI as an End-to-End Engineering Discipline

=== PAGE 4/55 ===
Course Instructors
Prof. Anant Sahai
Prof. Jiantao Jiao
Scalable AI: Bridging Theory, Understanding, and Practice 3/48

=== PAGE 5/55 ===
GSIs
Mayank Mishra
 Nathan Henry
 Hanchen Li
Scalable AI: Bridging Theory, Understanding, and Practice 4/48

=== PAGE 6/55 ===
NVIDIA infrastructure and technology
Venkat Srinivasan
Scalable AI: Bridging Theory, Understanding, and Practice 5/48

=== PAGE 7/55 ===
Compute Sponsor
Thank you, NVIDIA.
NVIDIA is the compute sponsor for Scalable AI: Bridging Theory, Understanding, and Practice.
Their support provides the GPU infrastructure that makes the course labs and projects possible.
Scalable AI: Bridging Theory, Understanding, and Practice 6/48

=== PAGE 8/55 ===
Course website — bookmark this
https://scalable-ai.eecs.berkeley.edu/
Treat this as the source of truth. Keep it bookmarked and
check it regularly.
What you’ll use it for
Slides, readings, and lecture-by-lecture schedule
Assignments, checkoff logistics, and deadlines
Links to tooling, compute access docs, and starter repos
Announcements and “source of truth” updates
Scalable AI: Bridging Theory, Understanding, and Practice 7/48

=== PAGE 9/55 ===
Enrollment & waitlist questionnaire (action required)
Action required
Fill this out to enroll; enrollment
decisions will be finalized by September
4.
Be concrete: name courses, projects,
and what you actually did
Include both AI/ML and systems
background (as applicable)
We are not looking for adjectives; we are
looking for evidence
Submit here
https://docs.google.com/forms/d/e/
1FAIpQLScdFfdLmIYCjjF_
bF2xiFr1F75rCPMEyXJTqsG15Sh5IqqW-A/
viewform
Scalable AI: Bridging Theory, Understanding, and Practice 8/48

=== PAGE 10/55 ===
How we use the questionnaire
Why we’re doing this
We have limited seating and limited compute capacity. We use the questionnaire to make enrollment decisions and
to build a cohort that can succeed in a fast, hands-on systems course.
What we evaluate (technical readiness)
AI/ML foundations:
math/probability/optimization + ML/DL/LLMs +
evaluation
Systems foundations: OS, architecture, distributed
systems, networking, data systems
Performance skills: parallel/GPU programming,
compilers, profiling/perf engineering
Engineering skills: Python (NumPy/PyTorch),
C/C++, Git + collaborative workflows
How decisions get made
We prioritize students whose background
matches the course’s technical demands.
We also aim for balanced coverage
across model + systems skills so project
groups can execute end-to-end.
You don’t have conflicting obligations
and can dedicate your time to the course
Answering well = specific evidence: course numbers/titles, repos, benchmarks, profiling results, systems you’ve shipped.
Scalable AI: Bridging Theory, Understanding, and Practice 9/48

=== PAGE 11/55 ===
Scalable AI: Bridging Theory,
Understanding, and Practice
Large-Scale AI as an End-to-End Engineering Discipline

=== PAGE 12/55 ===
Lecture 1: The questions we’ll keep coming back to
Central thesis
If you remember one thing from today: in 2026, “a training run” is not a system. Large-scale AI is end-to-end
engineering, and quality, cost, and reliability need co-design across stages. (so do latency, safety, tooling, and
monitoring).
What are we actually building?
A base model (pre-trained weights + tokenizer +
eval discipline).
A post-trained model (behavior:
instruction-following, alignment, specialization).
A usable system (serving + safety + tools +
monitoring + product constraints).
How do we build and ship it?
A lifecycle (Stages 0–6) that turns constraints
into artifacts.
A stack of software and hardware layers that runs
the system.
Two maps (lifecycle and stack) that we’ll reuse constantly in the course. If you’re sick of these diagrams by Week 3, that’s a
good sign.
Scalable AI: Bridging Theory, Understanding, and Practice 10/48

=== PAGE 13/55 ===
Roadmap for today
Part A — The mental model
Why “large-scale AI” is a full-stack engineering
problem
The two maps we’ll use: Lifec

## Source: `raw-material/auto-ingested/lecture10.txt`

SOURCE_URL: https://scalable-ai.eecs.berkeley.edu/F2026/assets/lecture_slides/lecture10.pdf

=== PAGE 1/55 ===
Scalable AI: Bridging Theory,
Understanding, and Practice
Fall 2026
UC Berkeley

=== PAGE 2/55 ===
Lecture 10: Modern Optimizers and Architectures
Muon at scale, stable optimizers, evaluating optimizer claims, and memory-aware architecture
Fall 2026
Scalable AI: Bridging Theory, Understanding, and Practice Fall 2026 2/50

=== PAGE 3/55 ===
Two changes we study later today
Muon at scale
updating a weight matrix split across GPUs
AdamW
W0 W1 W2 W3
each GPU updates its own shard, no communication
Muon
W0 W1 W2 W3
gather the full W
Newton–Schulz, about 5 GEMM rounds
then split the result back into shards
Architecture and memory traffic
where parameters are stored
GPU HBM, 80–192 GB
attention and
dense layers MoE experts
host DRAM, about 2 TB per node
n-gram tables
(Engram)token ids address
rows copied before
the layer runs
Scalable AI: Bridging Theory, Understanding, and Practice Fall 2026 3/50

=== PAGE 4/55 ===
Roadmap for today
1. From AdamW to Muon What each update computes, how Newton–Schulz is tuned, and
what it costs on one GPU
2. Muon at scale Sharded weights, owners, kernels, and Shampoo-style
amortization
3. Controlling scale Bounding weights, attention logits, and activations, and
optimizers that fix the weight norm (MuonH, AdamH)
4. Evaluating optimizers How to read a speedup claim, and a change that holds up
(MuonH at 1.2B)
5. Architecture and memory traffic N-gram memory in host DRAM, wider residual streams
Scalable AI: Bridging Theory, Understanding, and Practice Fall 2026 4/50

=== PAGE 5/55 ===
1. From AdamW to Muon
What each update computes and how Newton–Schulz is tuned

=== PAGE 6/55 ===
An AdamW step is elementwise and bandwidth-bound
θ←θ−η
( ˆm√
ˆv +ϵ
+λθ
)
Each parameter is updated from its own gradient,
momentum, and variance. No entry looks at any other
entry.
Per parameter AdamW
Bytes read and written ≈ 28
FLOPs ≈ 15
Arithmetic intensity ≈ 0.5 FLOP/byte
H100 ridge point ≈ 300 FLOP/byte
FP32 master weights, m, v; BF16 gradient. The ridge point is peak
FLOPs over HBM bandwidth (lecture 2).
rank 0 updates its slice
rank 1 updates its slice
rank 2 updates its slice
rank 3 updates its slice
ZeRO / FSDP shards of W
Because the update is elementwise, any way of
slicing the parameters works. ZeRO and FSDP
(lecture 5) give each rank a slice and the
optimizer step needs no communication of its
own.
A 1B-parameter AdamW step moves ≈28GB,
which takes a few milliseconds of HBM time.
Scalable AI: Bridging Theory, Understanding, and Practice Fall 2026 5/50

=== PAGE 7/55 ===
Muon replaces each update matrix with its nearest orthogonal matrix
For a weight matrix W∈ RA×B with gradient G:
M←µM + G
O = NS(M)≈ UV ⊤ where M = UΣV ⊤
W← W−η
(
0.2
√
max(A, B) O +λW
)
Muon keeps the directions U, V of the momentum and
sets every singular value to 1. Adam rescales each
coordinate separately. Muon rescales the matrix along its
singular directions.
The factor 0.2
√
max(A, B) gives the update the same
RMS as a typical AdamW update, so AdamW’s learning
rate and weight decay can be reused.
Only hidden 2D weight matrices use Muon. Embeddings,
the output head, norms, and biases stay on AdamW.
0
0.5
1
index
singular value
momentum M
index
NS(M)
NS
Illustration. Gradients of weight matrices are dominated by a few
directions. Orthogonalizing gives the rare directions the same
step size as the common ones.
Jordan et al., Muon (2024); Liu et al., Muon is Scalable for LLM Training (arXiv:2502.16982) §2.2.
Scalable AI: Bridging Theory, Understanding, and Practice Fall 2026 6/50

=== PAGE 8/55 ===
Newton–Schulz orthogonalizes using only matrix multiplies
0
1
start after step 1 after step 5
0 0.5 1 1.26 1.5
0
1
2 stays near 1
blows
up
σ in
p(σ)
The top row is the spectrum from the previous slide flattening toward
1. The bottom plot is one step of the polynomial. Inputs above 1.26
grow without bound, so X is divided by its norm first.
If X = UΣV ⊤, then XX ⊤X = UΣ3V ⊤. Multiplying
by XX ⊤ raises every singular value to a higher power
and leaves U and V unchanged. One step
X← aX + b (XX ⊤)X + c (XX ⊤)2X
therefore applies p(σ) = aσ + bσ3 + cσ5 to every
singular value at once, without an SVD. Dividing by
the norm first puts every σ in [0,1].
A = XX ⊤ B = bA + cA2 X← aX + BX
Each step is three BF16 GEMMs, the operation
GPUs are built for. For an m× n matrix (m≤ n)
this costs O(m2n) FLOPs per step, where AdamW
costs O(mn).
Spectra co

## Source: `raw-material/auto-ingested/lecture11.txt`

SOURCE_URL: https://scalable-ai.eecs.berkeley.edu/F2026/assets/lecture_slides/lecture11.pdf

=== PAGE 1/50 ===
Scalable AI: Building AI/HPC 
systems for pre-training
Fall 2026
UC Berkeley
Matt Nightingale - linkedin.com/in/matt-night/
Sean Smith - linkedin.com/in/seanwssmith/

=== PAGE 2/50 ===
Lecture 11: Building AI/HPC Systems for Pre-Training
Building and maintaining a GPU fleet for frontier-scale pre-training

=== PAGE 3/50 ===
Learning Goals
By the end of this lecture you should be able to: 
1/ Explain the architectural drivers and parallelism requirements that necessitate 
GPU clusters for pre-training.
2/ Describe the key components of pre-training clusters: Compute, Network, 
Storage, Observability
3/ Understand the basic methodology for cluster bring up and validation including 
NCCL & Workload Benchmarking
4/ Interpret various infra and workload level metrics including MTBI, Goodput, 
OFU, and HFU

=== PAGE 4/50 ===
Roadmap for today
Part A: The Framing: What do we mean by a cluster, why do we need a cluster?
Part B: Cluster Bring Up and Testing
Part C: Measuring Success as a cluster operator

=== PAGE 5/50 ===
Part A: 
The Framing: Why do we need a cluster? What is a cluster?

=== PAGE 6/50 ===
Limitations of a single node 
● Two main limitations - memory and flops. 
● Memory
○ As models scale in size, we implement model parallelism techniques such as PP, TP. 
○ These techniques allow us to increase the size of models beyond a single gpu (80GB) but 
what happens when we hit the single node memory footprint of 640GB (8x H100) or 1152GB 
(4 x GB300)?
● Flops
○ A single H100 can do 1,979 TFlops (dense, FP8). How do we parallelize the pre-training of a 
huge (multi-trillion) parameter dataset?
○ As we increase the size of the dataset we implement Data Parallel (DP) techniques. 
○ DP scales linearly i.e. each additional GPU allows us to process incrementally more Flops 
(with some performance degradation due to network overhead)
○ We can measure scaling efficiency with the following formula:
Why we need a cluster…

=== PAGE 7/50 ===
Scale out vs Scale Up
H100 Tray Topology
8 x GPUs / tray
Single Tray (H100)
H100
0
H100
1
H100
2
H100
3
H100
4
H100
5
H100
6
H100
7
NVSwitch NVSwitch NVSwitch NVSwitch
Tray 0
Tray 1
Tray 2
Scale out
Scale up
Tray N
…

=== PAGE 8/50 ===
Weak Scaling
In High Performance Computing (HPC) weak scaling refers to when adding more 
compute & more data scales linearly i.e. Data Parallel. This can be measured by 
Gustafson's Law:
S(N) = Scaled speedup using N processors.
N = Number of processors or processing nodes.
p = Fraction of the execution time that is parallelizable (measured on a single processor).
Assuming network is low overhead - we can scale infinitely*!
Why we need a cluster…

=== PAGE 9/50 ===
Strong Scaling
In HPC - strong scaling is when we add more compute but the problem size 
stays fixed i.e. model parallelism. This can be measured by Amdahl's law:
● P: The proportion of the program that can be parallelized (e.g. .8).
● (1-P): The serial portion that cannot be parallelized (e.g., .2 ).
● N: The number of processors being used.
Strong scaling is often limited by network bandwidth.
Why we need a cluster…

=== PAGE 10/50 ===
Strong scaling matters…
● HBM memory is 3,350 GB/s (67x faster)
● NVLink is 900 GB/s (18x faster)
● Infiniband 400 GB/s (1x baseline)
We want to stay here as much as possible for model parallelism
H100 Tray Topology
8 x GPUs / tray
Why we need a cluster…
Single Tray (H100)
H100
0
H100
1
H100
2
H100
3
H100
4
H100
5
H100
6
H100
7
NVSwitch NVSwitch NVSwitch NVSwitch
tray to rack level 
domain allows 
NVLink 
connections to 
increase 8 -> 72 
gpus

=== PAGE 11/50 ===
Components of a HPC Cluster
Cluster Orchestrator
(Kubernetes, VM/Bare Metal)
Scheduler
(Slurm, Volcano, Kai)
Compute
(GPU nodes)
Networking
(IB, RoCE, NVlink)
Storage
(NVME, Lustre, Object)
What is a cluster…

=== PAGE 12/50 ===
Network Layout
● Within a tray, fast communication between every GPU
○ Typically NVLink (for Blackwell + GPUs)
● Within a rack, fast communication between every compute tray
○ Typically NVLink through NVLink switches
● Determining how to group groups of racks
○ Scale out topology or scalable units
○ An NVLink domain may be used when supported by the rack 
scale architecture
● East West networking (Infiniband, RoCE, EFA)
○ Fast communication between groups of racks
○ Fast communication to Lustre through separate storage fabric
● North South networking (TCP)
○ Traffic to ex

## Source: `raw-material/auto-ingested/lecture13.txt`

SOURCE_URL: https://scalable-ai.eecs.berkeley.edu/F2026/assets/lecture_slides/lecture13.pdf

=== PAGE 1/54 ===
Scalable AI: Bridging Theory,
Understanding, and Practice
Fall 2026
UC Berkeley

=== PAGE 2/54 ===
Lecture 13. Introduction to Post-Training
Structured data, chat templates, tool use, preference tuning, RL with verifiable rewards, and
evaluation
Fall 2026
Scalable AI: Bridging Theory, Understanding, and Practice Fall 2026 2/48

=== PAGE 3/54 ===
Post-training turns a base model into an assistant
Pre-training
on web text,
code, and books
Base model Continues any document. It knows a lot, but has no idea of roles, turns, or tools.
Supervised fine-tuning
imitates demonstrations
Preference tuning
learns from comparisons
RLVR
learns from tasks
with a checker
chat turns, tool calls,
schemas, a default style
helpfulness, tone,
safety, and refusals
correct answers in
math and code, multi-
step agent tasks
Post-training
Instruct or
reasoning
model
Answers in turns, calls
tools, follows schemas,
and refuses when it
should.
Each stage uses a different kind of data and adds different behaviors.
Scalable AI: Bridging Theory, Understanding, and Practice Fall 2026 3/48

=== PAGE 4/54 ===
Roadmap for today
1. Post-training as structured data How messages and tools become tokens, which tokens get
gradient, and how the server reads them back
2. Tool use and structured outputs Schemas, constrained decoding, untrusted tool results, and
traces
3. The lifecycle What each stage trains on, and why SFT comes before RL
4. SFT and preference tuning Demonstrations, comparisons, reward models, DPO
5. RL with verifiable rewards Checkers as rewards, GRPO, DeepSeek-R1-Zero, and
environments
6. Evaluation The many things a model is tested on, and why scores are hard
to compare
Scalable AI: Bridging Theory, Understanding, and Practice Fall 2026 4/48

=== PAGE 5/54 ===
1. Post-Training as Structured Data
Everything the model sees is a token sequence

=== PAGE 6/54 ===
Pre-training data is a stream of text, and post-training data has fields
Pre-training example Post-training example
...the return window for most items is 30
days from delivery. To start a return, sign in
and open Your Orders. Can I return a gift?
Yes, gifts can be returned for store credit ...
One long sequence. The model predicts every token.
system You are a support agent for an online store.
user Refund order A-1930.
assistant order_lookup("A-1930")
tool {"status": "delivered"}
assistant It was delivered 3 days ago, so it can be
refunded.
tools order_lookup, issue_refund
label a preferred and a rejected reply, or a check that
the refund went through
Everything the model sees is a token sequence. Post-training data has turns, roles, and tools, and all of it has to
be written into token sequences that the model can learn from.
Scalable AI: Bridging Theory, Understanding, and Practice Fall 2026 5/48

=== PAGE 7/54 ===
Each capability is written into tokens in its own way
Multi-turn chat
roles and turns
user: Hi assistant: Hello, how can I help? user: Refund A-1930. assistant: ...
Tool use
schemas, calls, results
# Tools Refund A-1930. <tool_call>{...}</tool_call> {"status": ...} It can be refunded.
Reasoning
thinking, then the answer
r’s in strawberry? <think> s-t-r-a-w-b-e-r-r-y ...</think> There are 3.
Structured output
a JSON schema
schema: order_id, refund Refund A-1930. {"order_id": "A-1930", "refund": true}
Preferences
chosen and rejected
Can I return a gift? Yes, for store credit within 30 days. ✓
Can I return a gift? It depends on many policies. ✗
Agent tasks
many steps, then an outcome
task call result call result ... call result checker: tests pass
context written by the model thinking tool or schema definitions
Scalable AI: Bridging Theory, Understanding, and Practice Fall 2026 6/48

=== PAGE 8/54 ===
A chat template turns a structured record into one token sequence
system
You are a support agent.
user
Refund order A-1930.
chat
template
<|im_start|>system
You are a support agent.<|im_end|>
<|im_start|>user
Refund order A-1930.<|im_end|>
<|im_start|>assistant
The template ships with the tokenizer. The training loss mask, the serving parser, and evaluation prompts all rely
on these tokens. Serving the same weights with a different template lowers output quality.
Scalable AI: Bridging Theory, Understanding, and Practice Fall 2026 7/48

=== PAGE 9/54 ===
Tool definitions are pasted into the system prompt as text
What the developer sends
messages
{"role": "system",
"conte

## Source: `raw-material/auto-ingested/lecture14.txt`

SOURCE_URL: https://scalable-ai.eecs.berkeley.edu/F2026/assets/lecture_slides/lecture14.pdf

=== PAGE 1/49 ===
Scalable AI: Bridging Theory,
Understanding, and Practice
Fall 2026
UC Berkeley

=== PAGE 2/49 ===
Lecture 14. Reasoning Models
How reasoning RL is run today, why it is an inference problem, and what it changes in the model
Fall 2026
Scalable AI: Bridging Theory, Understanding, and Practice Fall 2026 2/45

=== PAGE 3/49 ===
AlphaGo’s Move 37 was one of its own policy network rated 1 in 10,000
Game 2 against Lee Sedol, 2016, after move 37 (circled).
AlphaGo’s policy network, trained on human games, gave
this move about a 1 in 10,000 chance. Search with a
value network chose it anyway, and commentators who
first called it a mistake later saw it shape the game.
Question to think about
Can RL on a language model come up with genuinely
new ideas?
Silver et al., AlphaGo (Nature 2016); C. Metz, Wired, March 2016. Board: Wesalius, Wikimedia Commons, CC BY-SA 4.0 (modified to show the position after move 37).
Scalable AI: Bridging Theory, Understanding, and Practice Fall 2026 3/45

=== PAGE 4/49 ===
Roadmap for today
1. Reasoning models How the recipe changed from R1 to 2026
2. The policy gradient and its fixes What each part of the GRPO objective is for
3. RL at scale is an inference problem Long tails, stale samples, and two engines that disagree
4. What RL does to a language model Sharpening or discovery, and what else changes
Scalable AI: Bridging Theory, Understanding, and Practice Fall 2026 4/45

=== PAGE 5/49 ===
1. Reasoning Models
How the recipe changed from R1 to 2026

=== PAGE 6/49 ===
How RL for language models got here
2017 2018 2019 2020 2021 2022 2023 2024 2025 2026
PPO
RL from
human
preferences
InstructGPT
DPO
GRPO
o1
DeepSeek-R1
agent RL
merged
specialists
a reward model learned
from human comparisons
short answers
a checker on the final answer
long chains of thought
environments with tools
many steps of tool use
Schulman et al. (arXiv 1707.06347); Ziegler et al. (arXiv 1909.08593); Ouyang et al. (arXiv 2203.02155); Rafailov et al. (arXiv 2305.18290); DeepSeekMath (arXiv 2402.03300); DeepSeek-R1 (arXiv
2501.12948); Kimi K2 (arXiv 2507.20534); DeepSeek-V4 (arXiv 2606.19348).
Scalable AI: Bridging Theory, Understanding, and Practice Fall 2026 5/45

=== PAGE 7/49 ===
Recent frontier recipes train RL specialists and distill them into one model
2025 cold-start SFT reasoning RL rejection sampling and SFT general RL one model
DeepSeek-R1
2026 SFT
math RL
code RL
agent RL
general RL
...
on-policy distillation
from all specialists one model
per domain and per effort level
DeepSeek-V4, Kimi K3, GLM-5.2
DeepSeek-R1 ran its stages one after another, so a
later RL stage could erode skills from an earlier one.
DeepSeek-V3.2 combined its RL into one mixed stage
to avoid this forgetting.
The 2026 recipes run a separate RL job for each
domain and effort level, often by different teams at
once, and then distill all of them into the released
model.
DeepSeek-R1 (arXiv 2501.12948); DeepSeek-V3.2 (arXiv 2512.02556); DeepSeek-V4 (arXiv 2606.19348) §5.1; Kimi K3 (arXiv 2607.24653) §4.1; GLM-5.2 blog (2026).
Scalable AI: Bridging Theory, Understanding, and Practice Fall 2026 6/45

=== PAGE 8/49 ===
R1-Zero learned to check its own work from the reward alone
0 2000 4000 6000 8000 10000
Steps
0
2000
4000
6000
8000
10000
12000
14000The Frequency of Reflection Words
0 2000 4000 6000 8000 10000
Steps
0
200
400
600
800
1000
1200
1400The Frequency of Word 'Wait'
Reflective words in DeepSeek-R1-Zero’s responses during RL (left), and the word “wait” alone (right).
R1-Zero was trained with RL only, and nobody showed
it examples of checking its work. After about 8,000
steps it began to write “wait”, recheck, and fix its own
mistakes, while its answers got longer and more
accurate. DeepSeek described this as an “aha
moment”.
This looks like the kind of result Move 37 was. We will
first look at the update that produced it, and at the
end of the lecture ask whether RL taught the model to
check its work or made a behavior it already had more
common.
DeepSeek-R1 (arXiv 2501.12948 v2) Fig. 9.
Scalable AI: Bridging Theory, Understanding, and Practice Fall 2026 7/45

=== PAGE 9/49 ===
2. The Policy Gradient and Its Fixes
What each part of the GRPO objective is for

=== PAGE 10/49 ===
The policy gradient gives every token in a response the same credit
correct, R = 1 Let x = ... wait ... so 12
wrong, R = 0 Let x = ... so ... is 9
no gradient at 

## Source: `raw-material/auto-ingested/lecture2.txt`

SOURCE_URL: https://scalable-ai.eecs.berkeley.edu/F2026/assets/lecture_slides/lecture2.pdf

=== PAGE 1/86 ===
Scalable AI: Bridging Theory,
Understanding, and Practice
Fall 2026
UC Berkeley

=== PAGE 2/86 ===
Lecture 2: All About Performance
Hardware ceilings, roofline thinking, and transformer bottlenecks
Scalable AI: Bridging Theory, Understanding, and Practice 2/75

=== PAGE 3/86 ===
Learning goals (what you should be able to do)
By the end of this lecture you should be able to:
1 Know the machine: name the parts of an AI system (GPU, node, interconnect) and of a GPU (SM,
Tensor Core, HBM), and know the memory hierarchy between them.
2 Count compute: estimate FLOPs for matrix multiplies and transformer submodules.
3 Count data movement: build an explicit model of bytes moved to/from HBM and recognize when
it is only a lower bound.
4 Use arithmetic intensity: compute AI = FLOPs/bytes, interpret it, and distinguish actual AI from
an optimistic bound.
5 Understand the input shapes: understand how input-shape changes affect compute vs. bandwidth
bottlenecks for transformers.
6 Use roofline reasoning: predict when an operator can be compute-bound vs. when it must be
bandwidth-bound.
7 Decompose a transformer layer: map {params, FLOPs, bytes} to attention vs MLP vs “glue ops”.
Meta-skill
We are building a repeatable workflow: (symptom)→ (resource bottleneck)→ (intervention).
Scalable AI: Bridging Theory, Understanding, and Practice 3/75

=== PAGE 4/86 ===
Roadmap for today
Part A: Performance primitives
What “performance” means (latency / throughput / cost)
The two limiting resources: compute vs memory bandwidth
Interlude: anatomy of the hardware, a zoom tour (GPU→ die→ SM→ node)
How to do back-of-the-envelope accounting: FLOPs and bytes
Arithmetic intensity (AI) as the key summary statistic
Part B: Roofline thinking
The roofline model: compute roof vs memory roof
The “knee” (AI⋆) and the decision rule
How shapes and batching move an operator across regimes
Scalable AI: Bridging Theory, Understanding, and Practice 4/75

=== PAGE 5/86 ===
Roadmap for today
Part C: Transformers as an engineering system
Decompose a decoder block into: attention, MLP, and glue
Use {FLOPs, bytes, AI} to predict which parts are compute- vs BW-limited
Understand how the input shapes change when things are compute- vs BW-limited
Understand why long context changes bottlenecks (training vs inference)
Identify the three headline bottlenecks and the knobs that move them
Part D: Profiling mindset
What to measure (end-to-end + operator breakdown)
How to interpret results with roofline reasoning
MFU and wall-clock/token economics: connecting theory to reality
Scalable AI: Bridging Theory, Understanding, and Practice 5/75

=== PAGE 6/86 ===
Part A: Performance = Compute +
Data Movement
Hardware ceilings, roofline thinking, and transformer bottlenecks

=== PAGE 7/86 ===
What do we mean by “performance”?
In systems work, performance is always tied to a user-visible metric.
Common metrics
Training: step time (ms/step), tokens/sec, samples/sec, cost per training token
Inference: latency (ms), throughput (tokens/sec), time-to-first-token, time-per-output-token, cost
per generated token
Key idea
No matter which metric you care about, the dominant question is usually:
Are we limited by math throughput (compute)
or by moving bytes (memory bandwidth / communication)?
Scalable AI: Bridging Theory, Understanding, and Practice 6/75

=== PAGE 8/86 ===
Two Preliminary Hardware Ceilings
A modern accelerator has two headline peak capabilities (there are others, but let’s focus on these for
now):
1 Peak compute throughput (how fast we can do math)
Cpeak [FLOPs/s]
2 Peak memory bandwidth (how fast we can move data to/from HBM)
BWHBM [bytes/s]
Why these dominate
If a kernel must (a) do some fixed amount of math and (b) move some fixed amount of data, then no
optimization can beat the physical ceilings of compute and bandwidth.
Scalable AI: Bridging Theory, Understanding, and Practice 7/75

=== PAGE 9/86 ===
A universal lower bound on runtime
Consider an operator (kernel) that performs:
total compute = FLOPsop
total data movement (to/from HBM) = bytesop
Two unavoidable time lower bounds:
Tmath ≥ FLOPsop Cpeak , Tmem ≥ bytesop BWHBM
Therefore the runtime is bounded by:
Top ≥ max
( FLOPsop
Cpeak
, bytesop
BWHBM
)
Interpretation
If you know (i) how many FLOPs you must do and (ii) how many bytes you must move, you can already
predict the limiting resource.
Scalable AI: Bridg

## Source: `raw-material/auto-ingested/lecture3.txt`

SOURCE_URL: https://scalable-ai.eecs.berkeley.edu/F2026/assets/lecture_slides/lecture3.pdf

=== PAGE 1/48 ===
Scalable AI: Bridging Theory,
Understanding, and Practice
Fall 2026
UC Berkeley

=== PAGE 2/48 ===
Lecture 3: Performance Strikes Back
Profiling, MFU, and bottlenecks
Scalable AI: Bridging Theory, Understanding, and Practice 2/43

=== PAGE 3/48 ===
Learning goals (what you should be able to do)
By the end of this lecture you should be able to:
1 Name the launch hierarchy: grid, block (Triton program), warp, thread—and say what occupancy
is for.
2 Explain fusion: why glue ops are bandwidth-bound, and how one kernel changes the byte count.
3 Measure the right things: end-to-end metrics and an operator/kernel breakdown.
4 Diagnose a bottleneck: turn achieved FLOPs/s and bytes/s into compute / bandwidth / overhead
/ comm.
5 Compute and interpret MFU: a symptom metric, not a diagnosis.
6 Name the active bottleneck (MLP, decode KV, or L2) and convert FLOPs + utilization into
wall-clock.
Meta-skill
Lecture 2 taught (count)→ (predict). Today we close the loop: (measure)→ (hypothesis)→
(intervention)→ (re-measure).
Scalable AI: Bridging Theory, Understanding, and Practice 3/43

=== PAGE 4/48 ===
Roadmap for today
How a kernel actually runs
Grid, block, warp, thread — and warp scheduling / occupancy
Operation fusion as a change in HBM bytes
Assignment 1 kernel (a) as the concrete picture (not the homework)
Profiling mindset
What to measure; how to read a timeline
Worked examples: large GEMM, residual add, decode
From diagnosis to action
MFU, the three headline bottlenecks, token economics
Scalable AI: Bridging Theory, Understanding, and Practice 4/43

=== PAGE 5/48 ===
Last time (Lecture 2): the model we
will measure against
Profiling, MFU, and bottlenecks

=== PAGE 6/48 ===
Last time: the two roofs and the decision rule
An operator that does FLOPsop math and moves bytesop cannot beat
Top ≥ max
(
FLOPsop
Cpeak
, bytesop
BWHBM
)
.
Arithmetic intensity and the knee:
AI = FLOPs bytes , AI⋆ = Cpeak BWHBM .
Decision rule (keep this in your head today)
Actual AI< AI⋆ → bandwidth-bound.
Actual AI> AI⋆ → compute-bound is possible.
If the byte count is only a lower bound, the computed AI is only an optimistic upper bound.
Scalable AI: Bridging Theory, Understanding, and Practice 5/43

=== PAGE 7/48 ===
Last time: notation, H100 numbers, transformer split
Shapes we reuse today
B, L batch, sequence length
Btok = B· L token-batch
D, F width, MLP hidden
N, H, NKV heads, head dim, KV heads
b bytes/element (BF16: b = 2)
H100 SXM (dense BF16)
Cpeak ≈ 989 TFLOP/s, BWHBM ≈ 3.35 TB/s, AI⋆ ≈ 295
FLOPs/byte.
Where time goes in a decoder block
Attention projections and MLP: large GEMMs; AI rises with
Btok via weight reuse.
Quadratic attention:O(L2D) math; naive S, P traffic is
O(BNL2).
Glue (norm, residual, softmax, elementwise): low AI, usually
bandwidth-bound unless fused.
Today’s job
Lecture 2 predicted the bottleneck. Today we measure it, name it, and
pick the matching lever.
Scalable AI: Bridging Theory, Understanding, and Practice 6/43

=== PAGE 8/48 ===
How a kernel actually runs
Profiling, MFU, and bottlenecks

=== PAGE 9/48 ===
Lecture 2 showed the hardware. Today we need the launch.
Last time: a GPU is SMs + Tensor Cores + an HBM roof. That does not yet tell you how work is chopped up
when you launch a kernel.
The programming-model vocabulary
grid ⊃ blocks ⊃ warps ⊃ threads
Triton calls a block a program. Assignment 1’s tl.program_id is “which block am I?”
Why this is in a profiling lecture
“Both far from peak” is usually occupancy, launch overhead, or missing fusion—not a wrong Cpeak. You cannot
diagnose those with FLOPs and bytes alone.
Scalable AI: Bridging Theory, Understanding, and Practice 7/43

=== PAGE 10/48 ===
The launch hierarchy (one picture)
one GPU · H100: 132 SMs · work arrives as a grid of blocks
SM SM SM···
block block ···
warp = 32warp warp
What gets scheduled where
The grid is all the blocks you launched. Blocks are independent.
An SM runs one or more blocks at a time (as many as registers / shared memory allow).
Inside a block, work moves in warps of 32 threads, in lockstep.
Scalable AI: Bridging Theory, Understanding, and Practice 8/43

=== PAGE 11/48 ===
A block is Triton’s program
When you write
pid = tl.program_id(0), offs = pid * BLOCK + tl.arange(0, BLOCK),
you are saying: this block owns BLOCK consecutive elements.
The launch
If the tensor has N elements and each program covers BLOCK of them:
#blocks =
⌈
