#!/usr/bin/env python3
"""Zero-GPU Lab 02: MoE Capacity vs. Active FLOPs and KV-Cache Compression (MHA vs GQA vs MLA vs Hybrid)."""
from __future__ import annotations


def simulate() -> dict:
    # Model dimensions inspired by 30B-class / 60-layer architecture at L=131072 (128K context), BF16 (2 bytes)
    n_layers = 60
    n_heads = 64
    d_head = 128
    bpe = 2
    seq_len = 131072

    # KV cache per sequence (GiB)
    # 1. MHA: 2 (K,V) * n_layers * n_heads * d_head * L * bpe
    mha_kv_gib = (2 * n_layers * n_heads * d_head * seq_len * bpe) / (1024**3)
    # 2. GQA (8 KV heads instead of 64 -> 8x compression)
    gqa_kv_gib = (2 * n_layers * 8 * d_head * seq_len * bpe) / (1024**3)
    # 3. MLA (single compressed latent vector d_c=512 + d_rope=64 per layer)
    mla_kv_gib = (n_layers * (512 + 64) * seq_len * bpe) / (1024**3)
    # 4. Hybrid Mamba-Transformer (10% attention layers with GQA-8 + 90% constant-state Mamba layers of 1 MiB/layer)
    hybrid_kv_gib = (0.10 * gqa_kv_gib) + (0.90 * n_layers * (1.0 / 1024.0))

    # Max concurrent 128K requests fitting in a 40 GiB KV-cache budget
    kv_budget_gib = 40.0
    mha_max_batch = int(kv_budget_gib // mha_kv_gib)
    mla_max_batch = int(kv_budget_gib // mla_kv_gib)
    hybrid_max_batch = int(kv_budget_gib // hybrid_kv_gib)

    # MoE active FLOPs vs total VRAM footprint (30B total, 3B active, BF16)
    total_params_b = 30.0
    active_params_b = 3.0
    vram_weights_gib = (total_params_b * 1e9 * bpe) / (1024**3)
    # Expert routing imbalance: 16 experts, mean load 64 tokens, skewed max load 148 tokens
    mean_load = 64.0
    skewed_max_load = 148.0
    straggler_slowdown_x = skewed_max_load / mean_load

    return {
        "lab_id": "lab02_moe_latent_kv_and_sparse_long_context",
        "topic": "MoE Capacity-Compute Decoupling & KV-Cache Compression (MHA vs GQA vs MLA vs Hybrid)",
        "fundamental_limit": "boundary_constraint",
        "metrics": {
            "mha_kv_gib_at_128k": round(mha_kv_gib, 2),
            "gqa8_kv_gib_at_128k": round(gqa_kv_gib, 2),
            "mla_kv_gib_at_128k": round(mla_kv_gib, 2),
            "hybrid_kv_gib_at_128k": round(hybrid_kv_gib, 2),
            "mla_vs_mha_compression_x": round(mha_kv_gib / mla_kv_gib, 1),
            "max_128k_concurrency_in_40gib_mha_vs_mla_vs_hybrid": f"{mha_max_batch} vs {mla_max_batch} vs {hybrid_max_batch}",
            "moe_30b_a3b_flop_reduction_x": round(total_params_b / active_params_b, 1),
            "moe_30b_a3b_weight_vram_gib": round(vram_weights_gib, 1),
            "expert_routing_skew_slowdown_x": round(straggler_slowdown_x, 2),
        },
        "takeaway": (
            f"At 128K context, MHA needs {mha_kv_gib:.1f} GiB/request (0 requests fit in 40 GiB KV budget), "
            f"whereas MLA cuts KV by {mha_kv_gib / mla_kv_gib:.1f}x ({mla_max_batch} requests) and Hybrid cuts to {hybrid_kv_gib:.2f} GiB ({hybrid_max_batch} requests). "
            f"Meanwhile, a 30B-A3B MoE cuts active FLOPs 10x but still requires {vram_weights_gib:.1f} GiB VRAM and suffers {straggler_slowdown_x:.2f}x straggler slowdown under skewed routing."
        ),
    }


if __name__ == "__main__":
    import json
    print(json.dumps(simulate(), indent=2))
