# Frontier Source 07: Context Engineering & Software Harness Design for Long-Running Agents

- **Primary URLs:**
  - Anthropic Research — Harness Design for Long-Running Application Development: https://www.anthropic.com/research/harness-design-long-running-apps (Mar 2026)
  - Martin Fowler — Harness Engineering for Coding Agent Users: https://martinfowler.com/articles/harness-engineering.html (Apr 2026)
  - LangChain — Improving Deep Agents with Harness Engineering: https://www.langchain.com/blog/improving-deep-agents-with-harness-engineering (Feb 2026)
  - Course Link: L22 (Fundamentals of Context Engineering), L23 (Harness Design).
- **Inspection Scope:** `selected_sections_read` (verified engineering articles and research excerpts)

## Verified Claims & Numbers
1. **Context Window Coherence Decay:** Models lose coherence on lengthy multi-step tasks as the context window fills with raw tool outputs, stale logs, and conflicting intermediate attempts.
2. **Context Engineering vs. Harness Engineering:** Context engineering curates *what the model sees* on each inference call (system instructions, retrieved snippets, compressed state, tool schemas), while harness engineering builds the *outer control loop* (execution sandboxes, deterministic verifiers, retries, observability, and cost/latency budgets) that delivers context and catches errors early.
3. **Production Cost-Reliability Tradeoff:** Verification harnesses add per-step latency and extra tool/LLM calls, yet prevent catastrophic token waste from unvalidated autonomous loops that drift for minutes or hours producing unusable artifacts. Task-specific harnesses consistently outperform generic unverified loops on reliability and total cost of ownership.
