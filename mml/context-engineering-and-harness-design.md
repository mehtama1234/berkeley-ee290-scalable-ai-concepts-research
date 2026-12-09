# Why does stuffing more raw history into an agent make it fail more often?

> **Status:** `draft_awaiting_meaning_review` · `claims_allowed: false` · **Everyday words:** steps, clutter, checks, summary, drift

## Layer 1 — Everyday Puzzle & Plain Answer
**Puzzle:** Why do long multi-step agents go off the rails when you dump every log into a giant window without checks?

Small mistakes multiply across many steps, so a model that is right nine times out of ten still fails most twenty-step jobs. Dumping raw clutter into memory hides key rules and causes drift, unless you keep a clean summary and run checks after each step. If a job takes only one step or the checks are unreliable, extra loops just add delay.

## 5-Rung Why-Ladder (Fundamental Limit: `feedback_or_delay`)
1. **What changed:** Context engineering compacts working state and caches stable prefixes per turn, while harness engineering wraps the model in deterministic step-level verifiers, execution sandboxes, and bounded local retries.
2. **Why it helps:** Catching and retrying an error immediately after step t turns exponential open-loop failure (p^T) into high per-step survival, while compacting raw logs prevents noisy tokens from diluting attention and inflating prefill cost.
3. **Why that matters:** Addresses the feedback_or_delay limit: without fast local error detection, early mistakes propagate silently across downstream steps and burn massive token budgets.
4. **Simple picture:** A carpenter measuring and checking level after every wall stud instead of nailing an entire house frame blind and discovering at the roof that wall one was crooked.
5. **What would disprove it:** On single-step prompts (T=1) with no error compounding, or when a harness verifier has high noise and cannot reliably distinguish valid from invalid intermediate states, adding harness loops increases latency and token spend without raising success rate.

## Layer 2 — Familiar Example, Break Point & Transfer Check
- **Familiar situation:** A surgical checklist and clean instrument tray where the team verifies each stage before moving on and clears used gauze off the table instead of burying the tools under trash.
- **Where the analogy breaks:** A human surgeon keeps persistent physical memory of the room across steps, whereas an LLM has zero state outside the exact token window supplied on the current API call.
- **Boundary / counterexample:** Harnesses only beat open-loop calls when tasks span multiple dependent steps and when fast, accurate verifiers exist to judge intermediate progress.
- **Transfer puzzle:** An automated factory assembly line has 20 stations each with 90% accuracy, zero inspection gates between stations, and stacks every defective part back onto the conveyor belt alongside good parts. *Roughly what share of finished products pass final inspection, and how do mid-line test gates plus clearing scrap change cost per good unit?*
  - *Strong answer:* Calculates exponential drop (0.9^20 ~ 12.2% yield) and explains that station-level test gates with immediate rework plus removing scrap (compaction) sharply lower total cost per good unit despite per-station check overhead.
  - *Common misconception:* Assumes 90% station accuracy yields ~90% finished products and that skipping mid-line checks saves money.

## Layer 3 — Technical Names & Provenance
- **Technical names:** **Open-Loop Exponential Error Compounding (p^T)** (multiplying small per-step mistakes across many unchecked steps), **Context Compaction** (replacing raw turn clutter with a short verified state summary), **Verification Harness** (the outer software loop running checks, sandboxes, and bounded retries around the model)
- **Source:** `research/deep-surveys/context-engineering-and-harness-design.md` (SHA-256: `d874ea5fff95e7cf…`)
- **What proof does not establish:** Strong harness gains on coding and software workflows (Anthropic Mar 2026, LangChain Feb 2026) do not prove that generic one-size-fits-all harnesses beat lightweight prompts on simple or unverifiable creative tasks.
