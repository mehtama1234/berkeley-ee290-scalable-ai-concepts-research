# Step-Level Verification and Log Trimming Cut 20-Step Agent Solve Cost by 40.9x

- **Pinned Source:** `research/deep-surveys/context-engineering-and-harness-design.md`
- **Pinned Source SHA-256:** `d874ea5fff95e7cfe736346d542291f781910c56b87833aff543077033e94d92`
- **Verification Lab:** `labs/lab07_context_engineering_and_harness_design.py`
- **Plane:** Plane 5A — Checked Tool Loops & Log Trimming
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Unchecked 20-Step Agent Runs Multiply Small Errors Into 87.8% Failure

Why does an AI agent that gets 9 out of 10 steps right still fail almost 9 out of 10 times on a 20-step job?

When an AI agent runs 20 actions in a row without checking its work, every single step must succeed for the final result to hold. One silent mistake on step 3 poisons steps 4 through 20. Multiplying 90% reliability twenty times drops end-to-end success to **12.2%**.

Dumping every raw error log, tool output, and failed attempt into the model's input prompt makes the problem worse. Key instructions get buried inside growing text while every turn pays to re-read hundreds of thousands of noisy word pieces.

## Six Everyday Control Concepts Separate Context Curation From Verification Harnesses

| Everyday Words | Technical Term | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Unchecked multi-step run | Open-loop trajectory | Running $T$ agent steps sequentially without intermediate checks; survival decays as $p^T$. |
| Step-checked control loop | Verification harness | Software rails around the model: sandboxes, schema/type/test checks, bounded retries, and state checkpoints. |
| Choosing what the model sees | Context engineering | Curating the minimal high-signal prompt on each call: rules, retrieved facts, compacted state, and scoped tools. |
| Shrinking old history | Context compaction | Replacing raw tool dumps and stale retries with a short structured summary of current state. |
| Signal buried in noise | Context coherence decay | Loss of instruction adherence when raw logs and failed attempts dilute relevant rules in a long prompt. |
| Local error fix | Bounded step retry | Re-running only the failed step up to $r$ times after a deterministic verifier catches the error. |

## Five Whys Trace Exponential Agent Failure to Delayed Feedback

1. **Why do long automated agent workflows fail even when the underlying model is strong on single turns?**
   Because without step-level checks, independent step errors multiply exponentially: $P_{\text{open-loop}}(T) = p^T$, so $0.90^{20} \approx 12.2\%$.
2. **Why does an early mistake keep ruining every remaining step?**
   Because later steps read the broken output from step $t$ as true state and build on top of it.
3. **Why does passing a larger context window (128K to 1M word pieces) not fix this failure?**
   Because appending raw logs, stack traces, and failed tries dilutes key rules and drives prefill token cost up every turn.
4. **Why does wrapping the same model weights in a verification harness change completion rates so sharply?**
   Because a deterministic checker with recall $v$ catches errors right after step $t$. Up to $r$ local retries then lift per-step survival toward $1 - (1 - p)^r$.
5. **Why is this a fundamental constraint? (Fundamental Limit: `feedback_or_delay`)**
   Delaying error detection until the end of a $T$-step chain turns small single-step error rates into exponential failure. Closing the feedback loop at every step converts exponential collapse into bounded local retry cost.

## Verified Harnesses Lift 20-Step Success 7.24x While Compaction Cuts Prompt Tokens 6.5x

Pinned research in `research/deep-surveys/context-engineering-and-harness-design.md` (Anthropic Mar 2026, LangChain Feb 2026, Martin Fowler Apr 2026) pairs with `labs/lab07_context_engineering_and_harness_design.py`. Together they separate two control layers:

- **Context engineering (curated working set):** Send only active rules, grounded snippets, compacted state summaries, and narrow tool schemas. Cache stable prefixes to keep prompt-reading latency low.
- **Harness engineering (outer deterministic loop):** Run sandboxes, type/schema/unit-test checks, state checkpoints, and traces after every step. Task-specific harnesses beat generic wrappers using the exact same weights.
- **Reliability math (`lab07`):** Over **20 steps** at **90%** single-step reliability, an open-loop agent succeeds only **12.2%** of the time. A step verifier (catch recall **0.95**) with up to 3 attempts raises success to **88.0%**, a **7.24x** gain.
- **Token and cost math (`lab07`):** Appending 1,500 raw word pieces per turn to a 2,000-token start burns **325,000** prompt tokens over 20 steps. Compacting state to 2,500 tokens per turn burns **50,000** prompt tokens (**6.5x** fewer). Including retries (~1.15x) and success rates, prompt tokens per *successful* task drop by **40.9x**.

| Agent Architecture | 20-Step Success (`lab07`) | 20-Step Prompt Tokens (`lab07`) | Cost per Success (`lab07`) | Key Tradeoff |
| :--- | :--- | :--- | :--- | :--- |
| Open-loop + raw log append | **12.2%** | **325,000** tokens | Baseline (highest waste) | Cheapest single turn, but fails 87.8% of 20-step runs. |
| Verified harness + compacted state | **88.0%** (**7.24x** gain) | **50,000** tokens (**6.5x** cut) | **40.9x** lower token cost | Adds verifier latency and engineering effort per task type. |
| Generic wrapper + 1M raw dump | Low (silent early errors) | Grows every turn | High wasted prefill | Easy to wire up, but suffers coherence decay and runaway retries. |

## Single-Turn Jobs or Noisy Checkers Falsify Harness Payoff

Two measurable cases show where a verification harness stops paying off:

1. **Single-turn tasks ($T = 1$):** One-step jobs have no sequential error compounding. Extra harness checks then add latency and token cost without stopping cascades.
2. **Noisy or broken verifiers:** Suppose the checker misses real errors or rejects valid steps. Local retries then burn tokens and time without raising task completion.

## Pinned Source Hashes and Offline Simulation Bounds Gate Every Claim

- **Pinned Source:** `research/deep-surveys/context-engineering-and-harness-design.md`
- **Pinned Source SHA-256:** `d874ea5fff95e7cfe736346d542291f781910c56b87833aff543077033e94d92`
- **Verification Lab:** `labs/lab07_context_engineering_and_harness_design.py`
- **What the source does not prove:** `lab07` models fixed step reliability ($p = 0.90$) and verifier recall ($v = 0.95$) offline. It is not a live multi-hour codebase run.
- **Governance Status:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. These gates stay closed until human review and external held-out agent tests complete.
