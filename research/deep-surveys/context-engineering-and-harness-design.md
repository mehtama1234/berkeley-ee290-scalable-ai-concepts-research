# Step-Level Verification and State Compaction Break Exponential Multi-Step Error Collapse

- **Theme Slug:** `context-engineering-and-harness-design`
- **Fundamental Limit:** `feedback_or_delay`
- **Pinned Local Sources:**
  - `raw-material/auto-ingested/syllabus-f2026.txt` (UC Berkeley EE 290/194 Fall 2026, Part 5: L22 *Fundamentals of Context Engineering*, L23 *Harness Design*)
  - `raw-material/frontier-sources/07-context-engineering-harness-design.md` (Anthropic Research Mar 2026 *Harness Design for Long-Running Application Development*; Martin Fowler Apr 2026; LangChain Feb 2026)
- **review_status:** `draft_awaiting_meaning_review`
- **claims_allowed:** `false`

**Why does an unverified 20-step agent fail almost 88% of the time even at 90% per-step accuracy, and how do step-level checks and compact state summaries reverse that collapse?**

## 1. First-Principles Derivation: Compounding Error & Attention Dilution
An LLM agent executing a $T$-step workflow without intermediate verification succeeds only if every step succeeds. If each unverified step has reliability $p = 0.90$, end-to-end reliability decays exponentially:
$$P_{\text{open-loop}}(T) = p^T \implies 0.90^{20} \approx 12.2\%$$
Compounding this failure, appending raw tool outputs, stack traces, and stale intermediate attempts into an ever-growing context window causes **context coherence decay** (`07-context-engineering-harness-design.md`): relevant instructions and state invariants get diluted by noisy words while prompt-reading cost grows linearly or quadratically with accumulated history.

## 2. Context Engineering vs. Harness Engineering
Modern production LLM applications separate two distinct control layers (`syllabus-f2026.txt`, `07-context-engineering-harness-design.md`):
1. **Context Engineering (What the Model Sees):** Curating the minimal high-signal working set on each inference call—system constraints, retrieved grounding chunks, compacted state summaries, and tightly scoped tool schemas—while caching stable prefixes to control latency and cost.
2. **Harness Engineering (The Outer Control Loop):** Wrapping the model in deterministic software rails: execution sandboxes, schema/type/test verifiers, bounded retry budgets, state checkpoints, and observability traces that detect errors immediately after step $t$ instead of letting a broken assumption poison steps $t+1 \dots T$.

With a step-level verifier that catches errors with recall $v$ and allows up to $r$ local retries, per-step survival jumps from $p$ to $p_{\text{eff}} = 1 - (1 - p)^r$ (when verified), turning an exponentially collapsing open-loop trajectory into a high-reliability bounded loop.

## 3. Three-Lens Frontier Triangulation
- **Academia:** Sequential decision theory and reliability engineering show that open-loop multi-step policies suffer exponential error accumulation ($p^T$), whereas closed-loop feedback with local error correction converts exponential failure into linear retry overhead.
- **Industrial Lab:** Anthropic's March 2026 long-running harness research and LangChain's February 2026 deep-agent studies demonstrate that structured harnesses (state compaction, explicit verification gates, isolated sub-task contexts) dramatically raise completion rates on multi-hour software tasks using the *exact same* underlying model weights.
- **Industry Production Reality:** Verification harnesses add per-step latency and extra tool/LLM calls, making single turns look more expensive. However, total cost per *successful* task drops sharply because early catches prevent runaway loops from burning tens of thousands of words on unusable output (`07-context-engineering-harness-design.md`). Task-specific harnesses consistently beat generic prompt wrappers.
- **Gap Diagnosis:** Teams treat larger context windows (128K–1M words) as a substitute for state management and verification, dumping raw logs into every call—paying more per word while driving coherence down and leaving silent early mistakes unchecked.

## 4. Disproof & Verification Criteria
- **Falsification Test:** On single-turn tasks ($T = 1$) where no multi-step error compounding occurs, or when the verifier itself has high false-negative/false-positive noise (failing to distinguish good steps from bad ones), a verification harness adds latency and word cost without improving task success.
- **Verification Lab Anchor:** `labs/lab07_context_engineering_and_harness_design.py` compares open-loop ($p^T$) vs. verified closed-loop multi-step reliability over $T=20$ steps, computes expected total word cost per *successful* completion, and models context-compaction word savings over a 20-turn trajectory.
