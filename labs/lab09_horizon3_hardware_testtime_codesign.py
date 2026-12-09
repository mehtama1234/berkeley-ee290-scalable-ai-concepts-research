#!/usr/bin/env python3
"""Zero-GPU Lab 09 (Horizon 3 Greenfields): Hardware-Precision-Test-Time Compute Co-Design.

Combines verified roofline & precision scaling from UC Berkeley Scalable AI (L26-L28)
and Google DeepMind's Scaling Book (H100 BF16 vs GB200 NVL72 / Ironwood W4A16 & FP4)
with T2 test-time repeated sampling (pass@k) to compute total $/accepted-solution.
"""
from __future__ import annotations

import math
import sys
from pathlib import Path

REPOSITORY_ROOT = str(Path(__file__).resolve().parents[1])
if REPOSITORY_ROOT not in sys.path:
    sys.path.insert(0, REPOSITORY_ROOT)
from app.backend.lab09_baseline import LAB09_BASELINE, default_evidence


def pass_at_k(p_single: float, k: int) -> float:
    return 1.0 - (1.0 - p_single) ** k


def simulate() -> dict:
    # H100 SXM hardware inputs are pinned to NVIDIA's product-page capture in
    # the evidence register. Dense BF16 throughput is derived as half the
    # vendor's sparsity-enabled 1,979 TFLOP/s figure, truncating the 989.5
    # dense derivation down to the conservative integer 989 TFLOP/s.
    # Remaining co-design inputs below are illustrative assumptions.
    b = LAB09_BASELINE
    h100_bf16_bcrit = (b.h100_dense_bf16_tflop_s * 1e12) / (b.h100_sxm_memory_bandwidth_tb_s * 1e12)
    # Weight-only W4A16 cuts weight bytes 4x at identical BF16/FP16 compute -> 4x lower critical batch
    w4a16_bcrit = h100_bf16_bcrit / b.w4a16_weight_byte_reduction  # ~73.8 tokens
    # Utilization is shown at the registered illustrative interactive batch.
    b_interactive = float(b.interactive_batch_size)
    bf16_util_at_b64_pct = min(100.0, 100.0 * b_interactive / h100_bf16_bcrit)
    w4a16_util_at_b64_pct = min(100.0, 100.0 * b_interactive / w4a16_bcrit)

    # Independent-sample model with normalized large-model attempt cost = 1.
    large_p1 = b.large_model_single_sample_success_pct / 100.0
    small_p1 = b.compact_model_single_sample_success_pct / 100.0
    k_samples = b.test_time_samples
    small_pass_at_k = pass_at_k(small_p1, k_samples)
    compact_attempt_cost_ratio = b.compact_attempt_cost_ratio
    compact_cost_per_success = compact_attempt_cost_ratio / small_p1
    large_cost_per_success = 1.0 / large_p1

    verifier_noise_adjusted_proxy = small_pass_at_k * (1.0 - b.verifier_noise_penalty_pct / 100.0)

    return {
        "lab_id": "lab09_horizon3_hardware_testtime_codesign",
        "topic": "Horizon 3 Greenfields: W4A16/FP4 Accelerator Roofline x T2 Test-Time Co-Design",
        "fundamental_limit": "waiting_or_movement",
        "metrics": {
            "h100_bf16_critical_batch": round(h100_bf16_bcrit, 1),
            "w4a16_critical_batch": round(w4a16_bcrit, 1),
            "bf16_util_at_interactive_batch_pct": round(bf16_util_at_b64_pct, 1),
            "w4a16_util_at_interactive_batch_pct": round(w4a16_util_at_b64_pct, 1),
            "large_model_single_sample_success_pct": round(100.0 * large_p1, 1),
            "compact_model_pass_at_k_pct": round(100.0 * small_pass_at_k, 1),
            "cost_per_success_large_vs_compact_x": round(large_cost_per_success / compact_cost_per_success, 2),
            "verifier_noise_adjusted_pass_proxy_pct": round(100.0 * verifier_noise_adjusted_proxy, 1),
        },
        "takeaway": (
            f"Weight-only W4A16 cuts interactive critical batch 4x ({h100_bf16_bcrit:.1f} -> {w4a16_bcrit:.1f} tokens), "
            f"lifting B={b.interactive_batch_size} utilization from {bf16_util_at_b64_pct:.1f}% to {w4a16_util_at_b64_pct:.1f}%. "
            f"Under the stated independent-sample and relative-cost assumptions, k={k_samples} compact samples yield {100*small_pass_at_k:.1f}% pass probability versus {100*large_p1:.1f}% for one large-model sample. "
            f"The modeled cost ratio is {large_cost_per_success / compact_cost_per_success:.2f}x; these assumptions require workload-specific validation."
        ),
        "evidence": {
            "status": "partially_source_pinned_assumptions_unverified",
            "production_claims_allowed": False,
            "default_evidence": default_evidence(),
            "source_pins": [
                {
                    "claim_scope": "NVIDIA lists the H100 SXM variant at 3.35 TB/s and BF16 Tensor Core 1,979 TFLOP/s with sparsity. The model derives dense BF16 as 1,979/2=989.5 TFLOP/s and truncates down to 989; 3.35 TB/s is direct. This is a ceiling calculation, not measured utilization.",
                    "source": "data/evidence/vendor-sources/nvidia-h100-product-page-2026-12-07.html",
                    "sha256": "870abc510ec3f22a9d4a02ba8798b90f867ebfe7af2fc6394a31259637e3fe6a",
                },
                {
                    "claim_scope": "Roofline and weight-only precision mechanics only; does not substantiate the H100 peak inputs or measured utilization.",
                    "source": "data/evidence/imported-github/b6/sha256-b67a37d686fc609e7b348005a382e7a22f3d97e3ac135282f7b6272c13baa92b.blob",
                    "sha256": "b67a37d686fc609e7b348005a382e7a22f3d97e3ac135282f7b6272c13baa92b",
                },
                {
                    "claim_scope": "T2 scaling is a research direction; it does not validate these success probabilities, independence, verifier quality, or cost ratio.",
                    "source": "paper:chinchilla-sardana-t2-scaling",
                    "sha256": "146c76d0fdd8d5ba59b78404a4b694dbefce643dcd7b00e227ad09036bf334fa",
                },
            ],
            "checked_sources": [
                {
                    "status": "excluded_sku_scope_mismatch",
                    "title": "NVIDIA H100 NVL GPU Datasheet, PB-11773-001_v01",
                    "source": "data/evidence/vendor-sources/nvidia-h100-nvl-pb-11773-001-v01.pdf",
                    "sha256": "08fdff16f08b72010c206dd9c1aa6291620e108d11cbfea84080ff8be728b6ef",
                    "upstream": "https://www.nvidia.com/content/dam/en-zz/Solutions/Data-Center/h100/PB-11773-001_v01.pdf",
                    "sku": "P1010 SKU 210 (H100 NVL)",
                    "reported_memory_bandwidth_gb_s": 3938,
                    "scope_note": "Official source for H100 NVL only. It reports 3,938 GB/s and does not substantiate the scenario's 3.35 TB/s bandwidth or 989 TFLOP/s compute input for another H100 SKU. It is retained as an explicit mismatch, not used as the scenario baseline.",
                },
                {
                    "status": "sku_and_precision_scope_verified_with_dense_rate_derived",
                    "title": "NVIDIA H100 GPU product comparison page (captured 2026-12-07)",
                    "source": "data/evidence/vendor-sources/nvidia-h100-product-page-2026-12-07.html",
                    "sha256": "870abc510ec3f22a9d4a02ba8798b90f867ebfe7af2fc6394a31259637e3fe6a",
                    "upstream": "https://www.nvidia.com/en-us/data-center/h100/",
                    "sku": "H100 SXM",
                    "reported_memory_bandwidth_gb_s": 3350,
                    "reported_bf16_tensor_core_tflop_s_with_sparsity": 1979,
                    "dense_bf16_tflop_s_derivation": "1,979 / 2 = 989.5 TFLOP/s; scenario truncates down to 989 TFLOP/s.",
                    "scope_note": "The page comparison table separately labels H100 SXM and H100 NVL; the H100 SXM row reports 3.35 TB/s and 1,979 BF16 Tensor Core TFLOP/s with sparsity. The dense-rate conversion is an explicit derivation from NVIDIA's sparsity note, not a direct vendor table entry.",
                },
            ],
            "unverified_assumptions": [
                {"parameter": "large and compact single-sample success", "values": "62%; 28%", "required_evidence": "Matched, permissioned held-out workload with uncertainty intervals."},
                {"parameter": "compact attempt cost ratio", "values": "0.035 relative to normalized large-model attempt", "required_evidence": "Attributable serving-cost ledger on comparable hardware and workload."},
                {"parameter": "verifier noise penalty", "values": "35%", "required_evidence": "Measured false-accept behavior against independent human or trusted-oracle labels."},
            ],
        },
        "evaluation_contract": {
            "status": "design_only_not_preregistered",
            "protocol_reference": "vision/LAB09-MATCHED-EVALUATION-PROTOCOL.md",
            "shared_protocol_reference": "vision/MATCHED-OPERATOR-TRIAL-PROTOCOL.md",
            "calibration_scope": "Estimate first-candidate success, fixed-k human-acceptable pass probability, and verifier confusion on a cohort disjoint from holdout. Fixed-k generation after an early pass is calibration-only and its cost is not the sequential-policy cost.",
            "confirmatory_primary_outcome": "Human-accepted on-time patches per eligible held-out task, paired with complete attributable cost per accepted-on-time patch.",
            "uncertainty_method": "95% Wilson intervals for absolute task rates; paired block bootstrap intervals for comparative quality and cost, resampling preregistered independent blocks rather than attempts.",
            "data_rights_verified": False,
            "held_out_execution_authorized": False,
            "production_claims_allowed": False,
        },
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
