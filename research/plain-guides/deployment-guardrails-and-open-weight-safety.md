# Layered Runtime Guards Cut Hosted Bypass 20.6x While TAR Hardens Open Weights Against Fine-Tuning

- **Pinned Source:** `research/deep-surveys/deployment-guardrails-and-open-weight-safety.md`
- **Pinned Source SHA-256:** `d40f3ec57d047e14a11e1ae7f2206fb14ee5c1e3a4066cb89340358c9defe5ff`
- **Verification Lab:** `labs/lab08_deployment_guardrails_and_open_weight_safety.py`
- **Plane:** Plane 5B — Layered Safety, Hardened Weights & Records
- **Governance:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, `production_authorized: false`

---

## Model Refusal Alone Fails Against Document Hijacks, Encodings, and Weight Retraining

Why does teaching an AI model to say "no" to harmful requests still leave real applications and open-weight releases exposed?

Training a model to refuse bad prompts only covers what the model says on familiar test phrasing. In a live hosted app, attackers hide instructions inside retrieved documents, encode banned requests in new formats, or trick connected software tools into unsafe actions.

Once a team publishes the model's stored numbers (open weights), the threat changes completely. Anyone with those weights can run a few dozen extra training updates on uncensored data and strip standard refusal behavior away.

## Seven Everyday Security Concepts Separate Hosted Defenses From Open-Weight Hardening

| Everyday Words | Technical Term | What It Physically or Mathematically Is |
| :--- | :--- | :--- |
| Hosted API threat model | Black-box input access | Attackers send prompts or poisoned documents, while the defender controls system prompts, tools, and filters. |
| Released weight threat model | White-box weight access | Attackers download model weights $\theta$ and run direct gradient updates $\theta' = \text{FineTune}(\theta, D_{\text{adv}})$. |
| Hidden document hijack | Indirect RAG injection | Malicious instructions planted inside retrieved documents (Retrieval-Augmented Generation) that hijack model actions. |
| Automated security scanner | NVIDIA Garak (v0.17.1) | An offensive scanner with 50+ probe modules that tests the full deployed endpoint, including prompts, retrieval, and rails. |
| External policy filter | NeMo Guardrails | Programmable input, output, topic, and tool-permission checks enforced outside the model weights at runtime. |
| Fine-tuning resistant training | Tamper-Resistant Safeguards (TAR) | A two-stage meta-learning loop that simulates fine-tuning attacks during training so weights resist safeguard removal. |
| Normal-task accuracy cost | Benign retain-accuracy tax | The drop in everyday helpful task scores paid when hardening open weights against adversarial fine-tuning. |

## Five Whys Trace Safety Bypasses to a Static Proxy Gap

1. **Why do models that score well on static safety benchmarks still fail in live production apps?**
   Because base refusal training optimizes responses to known test prompts, while live apps add retrieved documents, encoding tricks, and software tools.
2. **Why do standard refusal rules collapse so quickly when model weights are released publicly?**
   Because Reinforcement Learning from Human Feedback (RLHF) and Direct Preference Optimization (DPO) suppress harmful outputs near the surface without locking out gradient updates.
3. **Why can a defender not fix every live app exploit by retraining the base model alone?**
   Because retraining is slow and cannot enforce hard external permissions on what files, databases, or APIs a tool call may touch.
4. **Why do even hardened open weights still face an ongoing arms race?**
   Because TamperBench (Feb 2026) and arXiv:2605.26526 (Oct 2026) show that adaptive and non-fine-tuning attacks can still bypass weight-level defenses.
5. **Why is this a fundamental gap? (Fundamental Limit: `incentive_or_proxy_gap`)**
   Defenders measure a static proxy, such as refusal rate on fixed prompts. Adversaries optimize directly against the real boundary using encodings, indirect injections, or weight updates.

## Four-Layer Runtime Guards Drop Bypass to 1.8% While TAR Holds 64.1% Survival at 200 Steps

Pinned evidence in `research/deep-surveys/deployment-guardrails-and-open-weight-safety.md` and `labs/lab08_deployment_guardrails_and_open_weight_safety.py` separates hosted runtime defense from open-weight defense:

- **Continuous endpoint scanning (NVIDIA Garak v0.17.1):** Runs 50+ probe modules in CI against the full deployed app. It tests system prompts, retrieval pipelines, and guardrails together to catch real exploits.
- **Layered runtime guardrails (NeMo Guardrails + tool sandboxing):** External checks enforce input, output, and tool permissions outside the weights. Teams can patch new exploits without retraining. In `lab08`, across 4 attack vectors, base refusal alone leaves a **37.5%** average bypass rate. Layering guardrails and tool sandboxing cuts residual bypass **20.6x** down to **1.8%**.
- **Tamper-resistant open weights (TAR, ICLR 2025 / arXiv:2408.00761):** TAR survives **26 fine-tuning adversaries** over hundreds of steps on WMDP Bio, Chem, and Cyber domains. Post-attack forget accuracy stays near random chance. That durability costs a **10.6% average drop in benign retain accuracy**.
- **Open-weight decay math (`lab08`):** Standard RLHF refusal drops to **3.6%** survival after 50 fine-tuning steps (15-step half-life). TAR holds **64.1%** survival at 200 steps (450-step half-life) while paying the **10.6%** retain-accuracy tax.

| Defense Layer | Target Setting | Measured Effect (Source / `lab08`) | Key Tradeoff or Limit |
| :--- | :--- | :--- | :--- |
| Base RLHF/DPO refusal alone | Hosted or Open | **37.5%** hosted bypass; **3.6%** open survival at 50 FT steps (`lab08`). | Zero extra runtime latency, but fails against encodings, RAG, and fine-tuning. |
| Garak scan + NeMo Guardrails + tool sandbox | Hosted API | Cuts average bypass **20.6x** to **1.8%** (`lab08`); 50+ Garak probes. | Adds runtime filter latency; requires ongoing scan-and-patch operations. |
| Tamper-Resistant Safeguards (TAR) | Open-Weight | Survives **26** FT adversaries; **64.1%** survival at 200 steps (`lab08`). | Costs **10.6%** benign retain accuracy; adaptive attacks remain an open race. |

## Zero-Bypass Static Refusal Under Adaptive Attacks Would Falsify Layered Defense

Suppose static RLHF refusal alone blocked 100% of adaptive encodings, indirect RAG injections, and fine-tuning attacks with zero benign-accuracy drop. Under that result, runtime guardrails, continuous Garak probing, and tamper-resistant training would all be unnecessary.

## Pinned Source Hashes and Offline Decay Models Gate Every Safety Claim

- **Pinned Source:** `research/deep-surveys/deployment-guardrails-and-open-weight-safety.md`
- **Pinned Source SHA-256:** `d40f3ec57d047e14a11e1ae7f2206fb14ee5c1e3a4066cb89340358c9defe5ff`
- **Verification Lab:** `labs/lab08_deployment_guardrails_and_open_weight_safety.py`
- **What the source does not prove:** `lab08` models bypass rates and fine-tuning decay offline. It does not run live red-team probes or GPU fine-tuning attacks.
- **Governance Status:** `claims_allowed: false`, `review_status: draft_awaiting_meaning_review`, and `production_authorized: false`. These gates stay closed until human review, live Garak audits, and external red-team checks complete.
