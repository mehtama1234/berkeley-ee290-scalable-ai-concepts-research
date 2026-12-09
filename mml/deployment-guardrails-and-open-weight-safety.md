# Why can a few minutes of tuning erase months of safety training?

> **Status:** `draft_awaiting_meaning_review` · `claims_allowed: false` · **Everyday words:** locks, rules, wrapper, probes, tradeoff

## Layer 1 — Everyday Puzzle & Plain Answer
**Puzzle:** Why do safety rules baked into a model's weights break so easily under clever inputs or weight edits?

Teaching a model polite refusal rules only trains a thin habit, not deep locks on what it knows. In hosted apps, you need active probes and an outside wrapper to catch sneaky inputs, while open weights can have refusal stripped in minutes of tuning. Harder weight locks resist tuning longer, but they carry a real tradeoff in everyday helpfulness and still face adaptive attacks.

## 5-Rung Why-Ladder (Fundamental Limit: `incentive_or_proxy_gap`)
1. **What changed:** Production hosted stacks pair continuous offensive scanning (NVIDIA Garak, 50+ probe modules) with runtime programmable enforcement (NeMo Guardrails), while open-weight safety research introduces meta-learned Tamper-Resistant Safeguards (TAR).
2. **Why it helps:** Garak + NeMo Guardrails test and enforce policies across the full application boundary (RAG, tools, encodings) without retraining weights, while TAR adversarially trains weights against simulated fine-tuning attackers so harmful capabilities are not trivially recovered.
3. **Why that matters:** Exposes the incentive_or_proxy_gap: static refusal benchmarks measure a narrow behavioral proxy, whereas real adversaries optimize against the full system boundary or directly against open weights.
4. **Simple picture:** Putting a 'Do Not Enter' sign on an unlocked door (refusal training) versus combining regular break-in drills (Garak) with a staffed security gate outside the building (NeMo Guardrails).
5. **What would disprove it:** If standard RLHF refusal training blocked 100% of indirect RAG injections, encoding bypasses, and weight fine-tuning attacks with zero drop in benign task accuracy, external runtime guardrails, continuous probing, and TAR training would be redundant.

## Layer 2 — Familiar Example, Break Point & Transfer Check
- **Familiar situation:** A bank that does not rely solely on telling tellers to say 'no' to robbers—it runs penetration tests on its branches and installs physical vault locks and transaction approval limits outside the teller's desk.
- **Where the analogy breaks:** In an open-weight model release, the adversary effectively receives a complete editable copy of the bank and its tellers on their own private server, where no external building security gate exists.
- **Boundary / counterexample:** Even meta-learned open-weight defenses (TAR, 10.6% average retain-accuracy drop) remain vulnerable to adaptive and non-fine-tuning bypasses (2026 TamperBench studies), so weight-level defenses cannot substitute for runtime isolation in hosted apps.
- **Transfer puzzle:** A software company trains customer-support reps to refuse sharing private passwords, then hands out an open-source copy of its internal database software with no authentication layer and never tests its web portal for SQL injection. *Why does staff refusal training fail to protect either the live web portal or the open-source release, and what separate defenses does each threat model require?*
  - *Strong answer:* Distinguishes the hosted threat model (needs continuous portal probing + runtime authentication/wrapper rails) from the open-release threat model (recipient controls code/weights, so behavioral rules alone are trivially bypassed).
  - *Common misconception:* Assumes passing a polite-refusal audit on the core component secures the entire deployed application and open release.

## Layer 3 — Technical Names & Provenance
- **Technical names:** **NVIDIA Garak Vulnerability Scanner** (automated offensive probes testing the whole app for prompt injection, jailbreaks, and leaks), **NeMo Guardrails** (an external programmable wrapper enforcing input, dialog, and tool policies at runtime), **Tamper-Resistant Safeguards (TAR)** (meta-learned weight locks trained against simulated fine-tuning attackers with a benign-accuracy tradeoff)
- **Source:** `research/deep-surveys/deployment-guardrails-and-open-weight-safety.md` (SHA-256: `d40f3ec57d047e14…`)
- **What proof does not establish:** TAR surviving 26 fine-tuning adversaries on WMDP benchmarks (ICLR 2025) does not establish permanent immunity against unseen adaptive or non-fine-tuning attacks documented in 2026 follow-ups.
