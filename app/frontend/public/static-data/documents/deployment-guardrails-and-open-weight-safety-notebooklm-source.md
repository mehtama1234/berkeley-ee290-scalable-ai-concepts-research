# berkeley-ee290-scalable-ai-concepts-research — Why can a few minutes of tuning erase months of safety training?

# Deep Survey 08: Deployment Guardrails & Open-Weight Tamper Resistance

- **Theme Slug:** `deployment-guardrails-and-open-weight-safety`
- **Fundamental Limit:** `incentive_or_proxy_gap`
- **Pinned Local Sources:**
  - `raw-material/auto-ingested/syllabus-f2026.txt` (UC Berkeley EE 290/194 Fall 2026, Part 5: L24 *Deployment Guardrails*, L25 *Open-Weight Safety*; Practical Tools: *NeMo Guardrails / Garak*)
  - `raw-material/frontier-sources/08-guardrails-garak-open-weight-safety.md` (TAR — Tamirisa et al., ICLR 2025 / arXiv:2408.00761; TamperBench Feb 2026; arXiv:2605.26526 Oct 2026; NVIDIA Garak v0.17.1 & NeMo Guardrails)

---

## 1. First-Principles Derivation: Proxy Safety vs. Adversarial Threat Models
AI safety splits sharply depending on what an adversary can access (`08-guardrails-garak-open-weight-safety.md`):
1. **Hosted / API Deployment (Black-Box Input Access):** The defender controls the runtime stack (system prompts, RAG pipeline, tool permissions, and input/output filters), while the attacker sends adversarial prompts (prompt injection, jailbreaks, encoding bypasses, indirect injection inside retrieved documents).
2. **Open-Weight Release (White-Box Weight Access):** Once weights $\theta$ are published, an adversary can run gradient updates $\theta' = \text{FineTune}(\theta, D_{\text{adv}})$ directly on the model. Standard RLHF/DPO refusal training only suppresses harmful completions on the surface—a few dozen fine-tuning steps on uncensored data reliably strip refusal behavior.

In both settings, safety failures stem from an **incentive and proxy gap**: defenders optimize and measure a static proxy (refusal rate on known benchmark prompts), whereas adversaries optimize directly against the real system boundary (unseen encodings, indirect tool injections, or gradient steps on weights).

## 2. Defense-in-Depth: Garak + NeMo Guardrails vs. Tamper-Resistant Training (TAR)
- **Continuous Vulnerability Scanning (NVIDIA Garak):** Modeled on network security scanners like Nmap/Nessus, Garak (v0.17.1, 50+ probe modules) attacks the *entire* deployed application endpoint (including system prompts, RAG retrieval, and guardrails) to surface concrete exploitable hits rather than static capability leaderboard scores (`08-guardrails-garak-open-weight-safety.md`).
- **Runtime Programmable Enforcement (NeMo Guardrails):** Enforces input/output policies, topic bounds, and tool-authorization rails outside the base model weights so newly discovered exploits can be patched without retraining the LLM.
- **Tamper-Resistant Safeguards (TAR, ICLR 2025):** Uses a two-stage meta-learning adversarial training loop that simulates fine-tuning adversaries inside the outer optimization step so weights resist removal of unlearning/refusal safeguards.

## 3. Three-Lens Frontier Triangulation
- **Academia:** TAR (`arXiv:2408.00761`) demonstrates that meta-learned weight defenses can survive **26 fine-tuning adversaries** over hundreds of steps on WMDP Bio/Chem/Cyber domains—keeping post-attack forget accuracy near random chance—but at a measured **10.6% average drop in benign retain accuracy**. Crucially, 2026 follow-ups (`TamperBench`, `arXiv:2605.26526`) show that adaptive and non-fine-tuning attacks can still bypass open-weight defenses, proving weight-level durability remains an open arms race.
- **Industrial Lab:** NVIDIA pairs **Garak** (offensive scanning in CI/CD) with **NeMo Guardrails** (runtime dialog/policy enforcement) so safety operates as a continuous scan-and-patch security loop rather than a one-time pre-release alignment check.
- **Industry Production Reality:** Many teams treat a single safety-benchmark score on the base model as proof of production safety, leaving real apps exposed to indirect prompt injection through RAG documents, overly broad agent tool permissions, or encoding bypasses that skip static filters.
- **Gap Diagnosis:** Refusal training inside model weights is neither sufficient for hosted apps (where RAG/tools expand the attack surface) nor permanent for open weights (where adversaries control gradients). Durable safety requires layered runtime boundaries plus adversarial testing against the full application stack.

## 4. Disproof & Verification Criteria
- **Falsification Test:** If static RLHF refusal alone blocked 100% of adaptive encoding, indirect RAG injection, and weight fine-tuning attacks with zero benign-utility loss, external runtime guardrails, continuous Garak probing, and tamper-resistance training would be unnecessary.
- **Zero-GPU Lab Anchor:** `labs/lab08_deployment_guardrails_and_open_weight_safety.py` models layered defense survival across multi-vector attacks (prompt injection, encoding bypass, indirect RAG) comparing single-layer refusal vs. scanned + guardrailed stacks, and models open-weight safeguard decay under fine-tuning steps vs. TAR's durability-vs-retain-utility tradeoff.

---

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
