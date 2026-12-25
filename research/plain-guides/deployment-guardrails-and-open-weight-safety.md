# Why Polite Refusal Fails Under Pressure — and Why Live Safety Needs Both Outside Checks and Hardened Weights

- **Pinned Source:** `research/deep-surveys/deployment-guardrails-and-open-weight-safety.md`
- **Pinned Source SHA-256:** `04dd50fde53ceaaef70e11efed4aa58a73459d713cf0d7c7f43aa35ad385dd60`
- **Verification Lab:** `labs/lab08_deployment_guardrails_and_open_weight_safety.py`
- **Plane:** Plane 5B — Layered Safety, Hardened Weights & Records
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Teaching a Model to Say No Fails Against Hidden Document Tricks and Public Weight Edits

Why does teaching an AI model to refuse harmful requests still leave live apps and public model releases exposed?

Refusal training only covers how the model answers familiar test phrasing. In a live hosted app, attackers hide instructions inside fetched documents, disguise banned requests in new encodings, or trick connected tools into unsafe actions.

Once a team publishes the model's stored numbers (open weights), the threat shifts completely. Anyone with those files can run a few dozen extra training steps on uncensored data and strip standard refusal away.

## Everyday Words to Formal Engineering Names

| Everyday Words | Formal Engineering Name | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Hosted service threat | Black-box input access | Attackers send prompts or poisoned documents while defenders control rules, tools, and outside filters. |
| Public weight threat | White-box weight access | Attackers download model weights $\theta$ and run direct retraining updates $\theta' = \text{FineTune}(\theta, D_{\text{adv}})$. |
| Hidden document hijack | Indirect RAG injection | Hostile instructions planted inside fetched documents (Retrieval-Augmented Generation) that hijack model actions. |
| Automated security scanner | NVIDIA Garak (v0.17.1) | An offensive scanner with 50+ probe modules testing the full live service, including prompts, retrieval, and filters. |
| Outside policy filter | NeMo Guardrails | Programmable input, output, topic, and tool-permission checks enforced outside the model weights at runtime. |
| Retraining-resistant training | Tamper-Resistant Safeguards (TAR) | A two-stage training loop that simulates retraining attacks so stored numbers resist safeguard removal. |
| Everyday-use accuracy cost | Benign retain-accuracy tax | The drop in normal helpful task scores paid when hardening public weights against hostile retraining. |

## Five Whys Tracing Safety Bypasses Back to Measuring Static Tests Instead of Live Attacks

1. **Why do models that pass static safety tests still fail inside live hosted apps?**
   Built-in refusal optimizes replies to known test phrasing, whereas live apps add fetched documents, disguised text encodings, and connected software tools.
2. **Why do standard refusal rules collapse so fast once model weights are released publicly?**
   Standard preference tuning (RLHF and DPO) suppresses harmful replies near the surface without blocking direct retraining updates to the weights.
3. **Why can defenders not patch every live app exploit by retraining the base model alone?**
   Retraining takes too long and cannot enforce hard external permissions on which files, databases, or actions a software tool may touch.
4. **Why do even hardened public weights still face an ongoing arms race?**
   TamperBench (Feb 2026) and arXiv:2605.26526 (Oct 2026) show that adaptive and non-retraining attacks can still bypass weight-level defenses.
5. **Why is this a fundamental gap? (Fundamental Limit: `incentive_or_proxy_gap`)**
   Defenders score a static proxy, such as refusal rate on fixed test prompts. Attackers optimize directly against the real boundary using encodings, hidden document hijacks, or direct weight edits.

## Layered Outside Checks Catch Live Attacks While Hardened Weights Resist Malicious Retraining

Pinned evidence in `research/deep-surveys/deployment-guardrails-and-open-weight-safety.md` and `labs/lab08_deployment_guardrails_and_open_weight_safety.py` separates hosted runtime checks from public-weight hardening:

- **Ongoing live-service scanning (NVIDIA Garak v0.17.1):** Runs 50+ attack probe modules automatically against the full deployed app. It tests system rules, document fetching, and outside filters together to catch real exploits.
- **Four-stage outside checks (NeMo Guardrails + tool sandboxing):** External filters enforce input, output, and tool permissions outside the weights so teams patch exploits without retraining. In `lab08`, across 4 attack types, built-in refusal alone leaves a **37.5%** average bypass rate. Layering four independent checks in series forces an attack to defeat every boundary, dropping remaining bypass to **1.8%**.
- **Retraining-resistant public weights (TAR, ICLR 2025 / arXiv:2408.00761):** Hardened weights survive **26 retraining attackers** over hundreds of steps across bio, chemical, and cyber danger tests. Post-attack dangerous-task scores stay near random guessing, at a cost of **10.6% lower everyday task accuracy**.
- **Public-weight decay math (`lab08`):** Standard refusal drops to **3.6%** survival after 50 hostile retraining steps (15-step half-life). Hardened weights hold **64.1%** survival at 200 steps (450-step half-life) while paying the **10.6%** everyday-accuracy tax.

| Defense Layer | Target Setting | Measured Effect (Source / `lab08`) | Concrete Tradeoff or Limit |
| :--- | :--- | :--- | :--- |
| Built-in refusal alone | Hosted or Public | **37.5%** hosted bypass; **3.6%** public survival at 50 steps (`lab08`). | Zero extra runtime wait, but fails against encodings, document hijacks, and retraining. |
| Scanner + outside filters + tool sandbox | Hosted Service | Independent checks in series drop average bypass to **1.8%** (`lab08`); 50+ scanner probes. | Adds filter wait time; requires continuous scanning and patching. |
| Retraining-resistant weights (TAR) | Public Weights | Survives **26** retraining attackers; **64.1%** survival at 200 steps (`lab08`). | Costs **10.6%** everyday task accuracy; adaptive attacks remain an open race. |

## When Built-In Refusal Alone Blocking Every Adaptive Attack Would Disprove Layered Safety

Suppose built-in refusal alone blocked 100% of disguised encodings, hidden document hijacks, and hostile retraining steps with zero drop in everyday accuracy. Under that result, outside filters, ongoing attack scanning, and retraining-resistant weights would all be unnecessary.

## Evidence Boundaries and Review Gates

- **Pinned Source:** `research/deep-surveys/deployment-guardrails-and-open-weight-safety.md`
- **Pinned Source SHA-256:** `04dd50fde53ceaaef70e11efed4aa58a73459d713cf0d7c7f43aa35ad385dd60`
- **Verification Lab:** `labs/lab08_deployment_guardrails_and_open_weight_safety.py`
- **What the source does not prove:** `lab08` models bypass rates and retraining decay offline. It does not run live red-team probes or cluster-scale retraining attacks.
- **Governance Status:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. These gates stay closed until human review, live scanner audits, and external red-team checks complete.
