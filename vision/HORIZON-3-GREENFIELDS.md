# Horizon 3 — Research Greenfields & Cross-Atlas Co-Design

> Bridges **UC Berkeley Scalable AI (Part 6: L26–L28 Research Greenfields)** and **Google DeepMind's *How to Scale Your Model*** (`mehtama1234/google-deepmind-scaling-book-concepts-research`) into the long-term **AetherStack** architecture.

---

## 1. Joint Hardware × Precision × Test-Time Compute Co-Design (`labs/lab09_horizon3_hardware_testtime_codesign.py`)
- **The Greenfield Shift:** Classic scaling optimizes `(N, D)` for 1-shot BF16 inference. On Blackwell GB200 NVL72 and TPU v7 Ironwood, **weight-only W4A16** cuts the interactive roofline critical batch **4×** (`295.2 → 73.8` tokens on H100 class; `312 → 78.1` on Ironwood/GB200), lifting `B=64` interactive hardware utilization from **21.7% to 86.7%**.
- **Co-Design Result (`lab09`):** Pairing an overtrained compact **7B W4A16** model with **`k=8` verified test-time samples** beats a monolithic 1-shot **70B BF16** model on accuracy (**92.8% vs. 62.0%**) while cutting total cost per accepted solution by **~11×** — **strictly contingent** on a low-noise deterministic verifier (a noisy/verifier-free proxy collapses effective success to ~60%).

## 2. Autonomous Closed-Loop Orchestration (`services/orchestrator/flywheel_daemon.py`)
- Closes **Flywheel 2 (Serving → RLVR)** and **Flywheel 3 (Harness & Garak Failures → Verifiable RLVR Curriculum)** automatically:
  - Continuously scrapes `/metrics` from `services/router-go` and `services/guardrails/sidecar.py` into `ControlPlane`.
  - Automatically grants off-peak Plane 4 decode leases to Plane 3 RLVR workers when `deploy_allowed == True` and `interactive_queue_depth == 0`, and immediately defers/preempts when alerts or interactive traffic spike.
  - Deduplicates Plane 5 harness/security failures by SHA-256 and routes mid-difficulty (`0.20 <= p <= 0.80`) tasks into `data/state/rlvr_curriculum_queue.jsonl` with `high_mid_band` priority.

## 3. Cross-Repo Atlas Linkage
- **Course Backbone:** `mehtama1234/berkeley-ee290-scalable-ai-concepts-research` (Full-stack lifecycle, AetherStack Workbench, 3 empirical decision trials, live 4-service Horizon 2–3 control plane).
- **Scaling & Silicon Math Companion:** `mehtama1234/google-deepmind-scaling-book-concepts-research` (TPU v6e/v7 Ironwood, GB200 NVL72, W4A16/FP4 roofline, 3D ICI topology, XProf bottleneck diagnosis).
