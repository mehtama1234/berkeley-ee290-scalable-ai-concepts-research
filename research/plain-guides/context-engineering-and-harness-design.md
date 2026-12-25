# Why Cheaper Models Still Produce Higher Monthly Bills When Multi-Step Loops Retry Silently

- **Pinned Source:** `research/deep-surveys/context-engineering-and-harness-design.md`
- **Pinned Source SHA-256:** `d4fa13556bc35ef927517fbec92a394b6ebf89767764566fa7fc981597bf895b`
- **Verification Lab:** `labs/lab07_context_engineering_and_harness_design.py`
- **Plane:** Plane 5A — Checked Tool Loops & Log Trimming
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Why Small Per-Step Mistakes Compound Into Near-Total Failure Across Long Tool Chains

Why does an AI helper that gets 9 out of 10 steps right still fail almost 9 out of 10 times on a 20-step job?

When an agent runs 20 actions in a row without checking its work, every single step must succeed for the final result to hold. One quiet mistake on step 3 poisons steps 4 through 20.

Multiplying 90% single-step success twenty times drops full-job success to **12.2%**.

Dumping every raw error log, tool printout, and failed try into the prompt makes things worse. Key rules get buried in clutter while every turn pays to re-read hundreds of thousands of noisy word pieces.

## Everyday Words to Formal Engineering Names

| Everyday Words | Formal Engineering Name | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Unchecked multi-step run | Open-loop trajectory | Running a chain of steps without intermediate checks; survival decays exponentially as $p^T$. |
| Step-checked control loop | Verification harness | Outer software rails: sandboxes, schema/type/test checks, bounded local retries, and state checkpoints. |
| Choosing what the model sees | Context engineering | Curating the minimal high-signal prompt per call: active rules, facts, short state, and scoped tools. |
| Trimming raw tool logs | Context compaction | Replacing bulky raw tool printouts and old retries with a short structured summary of current state. |
| Rules buried in clutter | Context coherence decay | Loss of rule following when raw logs and failed tries dilute key instructions in a long prompt. |
| Local error fix | Bounded step retry | Re-running only the failed step up to a fixed limit after an automatic checker catches an error. |

## Five Whys Tracing Steep Multi-Step Failure Back to Delayed Error Feedback

1. **Why do long automated agent jobs fail even when the model handles single turns well?**
   Without checks between steps, independent small mistakes multiply across every turn. At 90% success per step, surviving 20 steps drops to about **12.2%**.
2. **Why does one early mistake keep breaking every remaining step?**
   Later steps treat the broken output from step 3 as verified truth and build every new action on top of it.
3. **Why does giving the model a giant reading window (128,000 to 1,000,000 word pieces) not solve this?**
   Piling on raw logs, crash traces, and failed tries drowns out key rules and drives prompt-reading cost up on every single turn.
4. **Why does wrapping the exact same model numbers in a step-checked loop lift completion so sharply?**
   An automatic checker catches most errors right after each step. Fixing one step locally in up to 3 tries lifts per-step survival close to 100%.
5. **Why is this a hard system limit? (Fundamental Limit: `feedback_or_delay`)**
   Waiting until the end of a 20-step chain turns small single-step error rates into steep collapse. Checking every step replaces full-job collapse with small, local retry cost.

## Checking Each Step Locally and Trimming Raw Tool Logs Stop Runaway Retry Bills

Pinned research in `research/deep-surveys/context-engineering-and-harness-design.md` (Anthropic Mar 2026, LangChain Feb 2026, Martin Fowler Apr 2026) pairs with `labs/lab07_context_engineering_and_harness_design.py`. Together they separate two control layers:

- **Choosing what the model sees (context engineering):** Send only active rules, grounded facts, short state summaries, and narrow tool lists. Reuse stable prompt beginnings to keep prompt-reading wait low.
- **Step-checked control loops (harness engineering):** Run sandboxes, type/schema/unit-test checks, state checkpoints, and traces after every step. Task-specific rails beat generic wrappers using the exact same model weights.
- **Step-check survival math (`lab07`):** Over **20 steps** at **90%** single-step reliability, an unchecked run succeeds only **12.2%** of the time. A step checker (catching **95%** of errors) with up to 3 local tries raises success to **88.0%**, a **7.24x** gain.
- **Log-trimming cost math (`lab07`):** Adding 1,500 raw word pieces per turn to a 2,000-piece start burns **325,000** prompt word pieces over 20 steps. Trimming state to 2,500 word pieces per turn burns **50,000** word pieces (**6.5x** fewer). Combining local step checks with compact state stops compounding failures and quadratic log replay across retries.

| Agent Setup | 20-Step Success (`lab07`) | 20-Step Prompt Word Pieces (`lab07`) | Cost per Success (`lab07`) | Concrete Tradeoff |
| :--- | :--- | :--- | :--- | :--- |
| Unchecked run + raw log pileup | **12.2%** | **325,000** pieces | Baseline (highest waste) | Cheapest single turn, but fails 87.8% of 20-step jobs. |
| Step-checked loop + trimmed state | **88.0%** (**7.24x** gain) | **50,000** pieces (**6.5x** cut) | Eliminates failed rollouts + log replay | Adds checker wait time and setup work per task type. |
| Generic wrapper + huge raw dump | Low (silent early errors) | Grows every turn | High wasted reading | Easy to wire up, but suffers rule dilution and runaway retries. |

## When One-Step Jobs or Unreliable Checkers Erase Control-Loop Gains

Two measurable cases show where a step-checked control loop stops paying off:

1. **One-step jobs:** Single-turn tasks have no chain of compounding errors. Extra checking steps then add wait time and reading cost without stopping cascades.
2. **Broken or noisy checkers:** Suppose the checker misses real errors or rejects good steps. Local retries then burn reading cost and time without lifting completion.

## Evidence Boundaries and Review Gates

- **Pinned Source:** `research/deep-surveys/context-engineering-and-harness-design.md`
- **Pinned Source SHA-256:** `d4fa13556bc35ef927517fbec92a394b6ebf89767764566fa7fc981597bf895b`
- **Verification Lab:** `labs/lab07_context_engineering_and_harness_design.py`
- **What the source does not prove:** `lab07` models fixed step reliability (90%) and checker catch rate (95%) offline. It is not a live multi-hour codebase run.
- **Governance Status:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. These gates stay closed until human review and external held-out agent tests complete.
