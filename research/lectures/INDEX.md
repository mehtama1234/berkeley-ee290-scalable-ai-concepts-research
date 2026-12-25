# Master Lecture Guide Index for Scalable Artificial Intelligence Systems

## Evidence Pinning and Review Boundary

- **Course:** UC Berkeley EE 290 / 194, Fall 2026 — Scalable AI: Bridging Theory, Understanding, and Practice
- **Instructors:** Prof. Anant Sahai and Prof. Jiantao Jiao (teaching staff: Mayank Mishra, Nathan Henry, Hanchen Li, Venkat Srinivasan)
- **Pinned Syllabus Source:** `raw-material/auto-ingested/syllabus-f2026.txt` (`https://scalable-ai.eecs.berkeley.edu/F2026/assets/syllabus-f2026.pdf`, 4 pages)
- **Pinned Syllabus SHA-256:** `bf791692ce55b0d7571afa702091212088fe5b66670ac6f1cd1bafd4cc6b0acb`
- **Inspection Scope:** `complete_source_read`
- **Review Status:** `draft_awaiting_meaning_review`
- **Claims Allowed:** `false`
- **Production Authorized:** `false`

---

## Course Arc Across Thirteen Archived Lectures

The Fall 2026 syllabus treats large-scale model building as one connected engineering stack. Hardware limits, network wiring, math precision, data curation, optimization rules, and serving economics jointly determine what a system can learn and deliver.

The course progresses through five connected stages: system architecture, multi-machine parallelism, pre-training systems and data, post-training protocols, and reasoning reinforcement. Teams of four students share eight eight-chip nodes on Google Cloud to test these principles directly through four assignments and one semester research project.

**Archive Gap Notice:** `lecture12.txt` was not present in `raw-material/auto-ingested/` at ingestion time. This index maps all 13 verified lecture sources (`lecture1.txt` through `lecture11.txt`, `lecture13.txt`, and `lecture14.txt`) without inventing any content for Lecture 12.

---

## Complete Lecture Map With Verified Source Hashes

| Lecture | Guide File | Source File | Verified Source SHA-256 | Core Subject From Source Slides |
| --- | --- | --- | --- | --- |
| 01 | `lecture-01.md` | `raw-material/auto-ingested/lecture1.txt` | `f4fa01690553d493a41f27ace5c363b0758ab11aa338094758f689c5519df80e` | Course overview and full-stack engineering discipline |
| 02 | `lecture-02.md` | `raw-material/auto-ingested/lecture2.txt` | `7da949be86b1e36a56628120a710b0ee1c35b13f20884c1c84a79326bcb71a39` | Hardware ceilings, data movement limits, and model bottlenecks |
| 03 | `lecture-03.md` | `raw-material/auto-ingested/lecture3.txt` | `e1f200bd33192ffe5187d5ac1bcd9d313a597bcc6506ae9c71b86ea85f0ec3ef` | Execution profiling, kernel fusion, and utilization measurement |
| 04 | `lecture-04.md` | `raw-material/auto-ingested/lecture4.txt` | `c3c4c67202fe39299fed81ed5b7693bc720b22dce485c4afc88ff8d077549caa` | Sparse routing, compressed memory caches, and long-context designs |
| 05 | `lecture-05.md` | `raw-material/auto-ingested/lecture5.txt` | `b6d0c4854d85abd4082790e8e1fa8a23cff15f1cc8edc36615894c76b98ab2fd` | Splitting data, weights, layers, and experts across many machines |
| 06 | `lecture-06.md` | `raw-material/auto-ingested/lecture6.txt` | `005c5c255d82d33721bbb57feadc4f884ed5949ec1e346efca9a752a293f7de0` | Avoiding quadratic memory writes in attention and expert kernels |
| 07 | `lecture-07.md` | `raw-material/auto-ingested/lecture7.txt` | `5083aa07466df5ce2e190658c2aa85b2a32242884be62ef566b9275bab7fe67d` | Training framework design and custom layer acceleration case study |
| 08 | `lecture-08.md` | `raw-material/auto-ingested/lecture8.txt` | `47fb10cbe19f308f5c7d4624e111cc49d5fabfb1c197a161a7b92ecee2fe610c` | Pre-training objectives, compute budgets, checkpoints, and stability |
| 09 | `lecture-09.md` | `raw-material/auto-ingested/lecture9.txt` | `a7f839d8bd465bdc580c9e3c889ab20af171a6c5086814ec60852237df604419` | Pre-training data sources, filtering, repetition, and mixture curation |
| 10 | `lecture-10.md` | `raw-material/auto-ingested/lecture10.txt` | `53a4892a1adc197f699da68f73327d87782b01ae55ff7b2323cd3ed5da28c838` | Modern matrix optimizers at scale and memory-aware architectures |
| 11 | `lecture-11.md` | `raw-material/auto-ingested/lecture11.txt` | `31cb6142bbe9e848571882fadb30a16372824d2d3067dd07d51cdb3f59d16519` | Building, validating, and measuring multi-node pre-training fleets |
| 12 | Missing in source archive | Not present in `raw-material/auto-ingested/` | None | Lecture 12 slides were not included in the ingested archive |
| 13 | `lecture-13.md` | `raw-material/auto-ingested/lecture13.txt` | `38bf56def7fcd06ef2bcc2569d14459388e1802d23d82c7fd419f9bc37c77bca` | Post-training templates, tool use, preference tuning, checkers, and evaluation |
| 14 | `lecture-14.md` | `raw-material/auto-ingested/lecture14.txt` | `e6781d21e230f10e54842626d9bb53e37ff061c567a11f8eb9d9fb6c93943f3a` | Reasoning policy updates, serving bottlenecks, and sharpening versus discovery |

---

## How to Use These Guides Without Prior Background

Read each guide from top to bottom before checking the formal engineering glossary at the end. Every section heading states a direct physical or causal claim in everyday words.

Each lecture guide closes with a five-step causal chain ending in a physical or mathematical limit, plus one concrete test that would disprove the explanation. All guides remain unapproved drafts until human meaning review completes.
