# Frontier Source 08: Deployment Guardrails (Garak, NeMo Guardrails) & Open-Weight Tamper Resistance (TAR)

- **Primary URLs:**
  - Tamper-Resistant Safeguards for Open-Weight LLMs (TAR, ICLR 2025): https://arxiv.org/abs/2408.00761 (Tamirisa et al., Aug 2024 / Feb 2025)
  - TamperBench (Feb 2026): https://arxiv.org/html/2602.06911v1
  - Open-Weight LLM Fine-Tuning Defenses are Susceptible to Simple Attacks (May / Oct 2026): https://arxiv.org/html/2605.26526v2
  - NVIDIA Garak Vulnerability Scanner: https://github.com/NVIDIA/garak (v0.17.1, 50+ probe modules) & NeMo Guardrails
  - Course Link: L24 (Deployment Guardrails), L25 (Open-Weight Safety).
- **Inspection Scope:** `selected_sections_read` (verified arXiv abstracts/sections and security documentation)

## Verified Claims & Numbers
1. **Brittleness of Standard Open-Weight Refusal:** Standard RLHF/DPO refusal and unlearning safeguards can be stripped from open-weight models in a handful of fine-tuning steps on uncensored data.
2. **Tamper-Resistant Training (TAR, ICLR 2025):** Uses a two-stage meta-learning / adversarial training loop against simulated fine-tuning adversaries. Tested against **26 fine-tuning adversaries** (hundreds of steps) on WMDP Bio/Chem/Cyber domains, TAR keeps post-attack forget accuracy near random chance—at a measured **10.6% average drop in benign retain accuracy**, exposing a concrete capability-vs-durability tax.
3. **2026 Counter-Evidence:** Follow-up work (`arXiv:2605.26526`, Oct 2026) and `TamperBench` (`arXiv:2602.06911`) show that non-fine-tuning and adaptive attacks can still bypass open-weight defenses, meaning weight-level safeguards are not a permanent guarantee.
4. **Defense-in-Depth for Deployed Systems:** Production systems pair offensive vulnerability scanning (**NVIDIA Garak**, 50+ probe modules testing prompt injection, jailbreaks, encoding bypasses, and data extraction across the full RAG/API stack) with runtime programmable enforcement (**NeMo Guardrails**).
