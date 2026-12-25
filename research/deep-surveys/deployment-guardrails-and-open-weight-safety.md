# Layered Runtime Guardrails and Tamper-Resistant Training Close the Proxy Safety Gap

- **Theme Slug:** `deployment-guardrails-and-open-weight-safety`
- **Fundamental Limit:** `incentive_or_proxy_gap`
- **Pinned Local Sources:**
  - `raw-material/auto-ingested/syllabus-f2026.txt` (UC Berkeley EE 290/194 Fall 2026, Part 5: L24 *Deployment Guardrails*, L25 *Open-Weight Safety*; Practical Tools: *NeMo Guardrails / Garak*)
  - `raw-material/frontier-sources/08-guardrails-garak-open-weight-safety.md` (TAR — Tamirisa et al., ICLR 2025 / arXiv:2408.00761; TamperBench Feb 2026; arXiv:2605.26526 Oct 2026; NVIDIA Garak v0.17.1 & NeMo Guardrails)
- **review_status:** `draft_awaiting_meaning_review`
- **claims_allowed:** `false`

**Why does base-model refusal training collapse under indirect tool injections or a few dozen weight updates, and what separates hosted runtime boundaries from open-weight tamper resistance?**

## 1. First-Principles Derivation: Proxy Safety vs. Adversarial Threat Models
AI safety splits sharply depending on what an adversary can access (`08-guardrails-garak-open-weight-safety.md`):
1. **Hosted / API Deployment (Black-Box Input Access):** The defender controls the runtime stack (system prompts, RAG pipeline, tool permissions, and input/output filters), while the attacker sends adversarial prompts (prompt injection, jailbreaks, encoding bypasses, indirect injection inside retrieved documents).
2. **Open-Weight Release (White-Box Weight Access):** Once weights $\theta$ are published, an adversary can run gradient updates $\theta' = \text{Adapt}(\theta, D_{\text{adv}})$ directly on the model. Standard RLHF/DPO refusal training only suppresses harmful completions on the surface—a few dozen weight-adaptation steps on uncensored data reliably strip refusal behavior.

In both settings, safety failures stem from an **incentive and proxy gap**: defenders optimize and measure a static proxy (refusal rate on known benchmark prompts), whereas adversaries optimize directly against the real system boundary (unseen encodings, indirect tool injections, or gradient steps on weights).

## 2. Defense-in-Depth: Garak + NeMo Guardrails vs. Tamper-Resistant Training (TAR)
- **Continuous Vulnerability Scanning (NVIDIA Garak):** Modeled on network security scanners like Nmap/Nessus, Garak (v0.17.1, 50+ probe modules) attacks the *entire* deployed application endpoint (including system prompts, RAG retrieval, and guardrails) to surface concrete exploitable hits rather than static capability leaderboard scores (`08-guardrails-garak-open-weight-safety.md`).
- **Runtime Programmable Enforcement (NeMo Guardrails):** Enforces input/output policies, topic bounds, and tool-authorization rails outside the base model weights so newly discovered exploits can be patched without retraining the LLM.
- **Tamper-Resistant Safeguards (TAR, ICLR 2025):** Uses a two-stage meta-learning adversarial training loop that simulates weight-adaptation adversaries inside the outer optimization step so weights resist removal of unlearning/refusal safeguards.

## 3. Three-Lens Frontier Triangulation
- **Academia:** TAR (`arXiv:2408.00761`) demonstrates that meta-learned weight defenses can survive **26 weight-adaptation adversaries** over hundreds of steps on WMDP Bio/Chem/Cyber domains—keeping post-attack forget accuracy near random chance—but at a measured **10.6% average drop in benign retain accuracy**. Crucially, 2026 follow-ups (`TamperBench`, `arXiv:2605.26526`) show that adaptive and non-weight-adaptation attacks can still bypass open-weight defenses, proving weight-level durability remains an open arms race.
- **Industrial Lab:** NVIDIA pairs **Garak** (offensive scanning in CI/CD) with **NeMo Guardrails** (runtime dialog/policy enforcement) so safety operates as a continuous scan-and-patch security loop rather than a one-time pre-release alignment check.
- **Industry Production Reality:** Many teams treat a single safety-benchmark score on the base model as proof of production safety, leaving real apps exposed to indirect prompt injection through RAG documents, overly broad agent tool permissions, or encoding bypasses that skip static filters.
- **Gap Diagnosis:** Refusal training inside model weights is neither sufficient for hosted apps (where RAG/tools expand the attack surface) nor permanent for open weights (where adversaries control gradients). Durable safety requires layered runtime boundaries plus adversarial testing against the full application stack.

## 4. Disproof & Verification Criteria
- **Falsification Test:** If static RLHF refusal alone blocked 100% of adaptive encoding, indirect RAG injection, and weight-adaptation attacks with zero benign-utility loss, external runtime guardrails, continuous Garak probing, and tamper-resistance training would be unnecessary.
- **Verification Lab Anchor:** `labs/lab08_deployment_guardrails_and_open_weight_safety.py` models layered defense survival across multi-vector attacks (prompt injection, encoding bypass, indirect RAG) comparing single-layer refusal vs. scanned + guardrailed stacks, and models open-weight safeguard decay under weight-adaptation steps vs. TAR's durability-vs-retain-utility tradeoff.
