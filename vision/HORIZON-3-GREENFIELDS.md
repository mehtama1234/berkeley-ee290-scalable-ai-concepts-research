# Horizon 3 — Research Greenfields & Cross-Atlas Co-Design

> Bridges **UC Berkeley Scalable AI (Part 6: L26–L28 Research Greenfields)** and **Google DeepMind's *How to Scale Your Model*** (`mehtama1234/google-deepmind-scaling-book-concepts-research`) into the long-term **AetherStack** architecture.

---

## 1. Joint Hardware × Precision × Test-Time Compute Co-Design (`labs/lab09_horizon3_hardware_testtime_codesign.py`)
- **Mechanism scenario:** The interactive lab models a roofline critical-batch calculation and independent repeated-sample pass probability. Defaults use assumed H100-class peaks, `B=64`, success probabilities, a normalized attempt-cost ratio, and an illustrative verifier-noise penalty. Users can change all of these assumptions.
- **Evidence limit:** The displayed `4x`, `86.7%`, pass-at-k, cost ratio, and noise-adjusted proxy are outputs of a simplified scenario, not measured hardware utilization, workload accuracy, real prices, or verifier false-positive rates. The sample model assumes independent attempts and does not establish that accepted samples are correct. A permissioned held-out workload and attributable serving costs are required before using this to change a recommendation.
- **Source status:** the lab report carries a machine-readable evidence register generated from the typed Lab 09 baseline. A byte-pinned NVIDIA comparison page identifies the H100 SXM row (3.35 TB/s; 1,979 BF16 Tensor Core TFLOP/s with sparsity). The scenario derives dense BF16 as 1,979/2 = 989.5 TFLOP/s and truncates to 989. A separately pinned H100 NVL datasheet is marked excluded because that SKU reports 3,938 GB/s. Pinned research supports general roofline/weight-only mechanics and the T2 research direction. Success probabilities, relative attempt cost, batch choice, and noise penalty remain unverified; `production_claims_allowed` is false.

## 2. Autonomous Closed-Loop Orchestration (`services/orchestrator/flywheel_daemon.py`)
- Closes **Flywheel 2 (Serving → RLVR)** and **Flywheel 3 (Harness & Garak Failures → Verifiable RLVR Curriculum)** automatically:
  - Continuously scrapes `/metrics` from `services/router-go` and `services/guardrails/sidecar.py` into `ControlPlane`.
  - Automatically grants off-peak Plane 4 decode leases to Plane 3 RLVR workers when `deploy_allowed == True` and `interactive_queue_depth == 0`, and immediately defers/preempts when alerts or interactive traffic spike.
  - Deduplicates Plane 5 harness/security failures by SHA-256 and routes mid-difficulty (`0.20 <= p <= 0.80`) tasks into `data/state/rlvr_curriculum_queue.jsonl` with `high_mid_band` priority.

## 3. Cross-Repo Atlas Linkage
- **Course Backbone:** `mehtama1234/berkeley-ee290-scalable-ai-concepts-research` (Full-stack lifecycle, AetherStack Workbench, 3 empirical decision trials, live 4-service Horizon 2–3 control plane).
- **Scaling & Silicon Math Companion:** `mehtama1234/google-deepmind-scaling-book-concepts-research` (TPU v6e/v7 Ironwood, GB200 NVL72, W4A16/FP4 roofline, 3D ICI topology, XProf bottleneck diagnosis).
