"""Python/PScript-compatible scenario equations from labs/lab01 through lab08.

Scenario metrics omit fixed scenario names (e.g. 'at_128k') so changing inputs
cannot silently mislabel a result. All percentages use the 0..100 scale.
"""


def scenario(lab, p):
    m = {}
    alerts = []

    def alert(code, message):
        alerts.append({"code": code, "message": message})

    if lab == "lab01":
        batch = p["batch_M"]
        length = p["seq_len"]
        tile = p["tile_size"]
        intensity = batch * 4096 / (2 * batch + 4096)
        tokens = [17, 135, 42, 260, 89, 13, 198, 67, 145, 31, 210, 54, 112, 25, 179, 93]
        padded = sum([((t + tile - 1) // tile) * tile for t in tokens])
        m = {"arithmetic_intensity": intensity, "utilization_pct": min(100, 100 * intensity * 3.35 / 989),
             "score_matrix_gib": length ** 2 * 2 / 1024 ** 3,
             "hbm_reduction_x": (8 * length + 1024) / (1024 + 512 * length / (tile * 16)),
             "padding_waste_pct": 100 * (1 - sum(tokens) / padded)}
        if intensity < 295.2:
            alert("memory_bound", "HBM bandwidth limits arithmetic throughput below the roofline ridge.")
    elif lab == "lab02":
        length = p["seq_len"]
        mha = 2 * 60 * 64 * 128 * length * 2 / 1024 ** 3
        mla = 60 * 576 * length * 2 / 1024 ** 3
        hybrid = 0.1 * mha / 8 + 0.9 * 60 / 1024
        m = {"mha_kv_gib": mha, "mla_kv_gib": mla, "gqa_kv_gib": mha / 8, "hybrid_kv_gib": hybrid,
             "mha_max_batch": p["kv_budget_gib"] // mha, "mla_max_batch": p["kv_budget_gib"] // mla,
             "hybrid_max_batch": p["kv_budget_gib"] // hybrid, "skew_slowdown_x": p["routing_skew"]}
        if m["mha_max_batch"] == 0:
            alert("kv_capacity", "One MHA request exceeds the KV budget.")
        if p["routing_skew"] > 2:
            alert("routing_skew", "The busiest expert has more than twice the mean load.")
    elif lab == "lab03":
        state = p["model_params_b"] * 1e9 * 16 / 1024 ** 3
        comm = 2 * 2 * 7 / 8 * (4 * 4096 * 8192 * 2 / 1e9)
        m = {"static_state_gib": state, "fsdp_per_gpu_gib": state / p["n_gpus"],
             "tp_comm_ms": 1000 * comm / (50 if p["tp_crosses_node"] else 450),
             "bubble_pct": 700 / (p["microbatches_M"] + 7)}
        if p["tp_crosses_node"]:
            alert("cross_node", "TP=8 crosses the node boundary. InfiniBand communication exceeds layer compute.")
        if m["bubble_pct"] > 20:
            alert("pipeline_bubble", "Pipeline bubbles consume more than 20% of the schedule.")
    elif lab == "lab04":
        best_train = 1e90
        best_total = 1e90
        train_choice_total = 0
        optimal_n = 0
        optimal_train = 0
        for i in range(10, 1001, 5):
            n = i * 1e8
            remaining = 2.05 - 1.69 - 406.4 / n ** 0.34
            if remaining <= 0.005:
                continue
            d = (410.7 / remaining) ** (1 / 0.28)
            train = 6 * n * d
            total = train + 2 * n * p["serving_tokens_T"] * 1e12
            if train < best_train:
                best_train = train
                train_choice_total = total
            if total < best_total:
                best_total = total
                optimal_n = n
                optimal_train = train
        effective = 1 + 15 * (1 - 2.718281828459045 ** (-(p["epochs"] - 1) / 15))
        m = {"optimal_model_b": optimal_n / 1e9, "lifecycle_compute_saving_x": train_choice_total / best_total,
             "training_flops": optimal_train, "effective_tokens_T": effective, "repetition_efficiency": effective / p["epochs"]}
        if p["epochs"] > 4:
            alert("repetition", "Repeated epochs have diminishing effective unique-token yield.")
        if p["serving_tokens_T"] < 0.5:
            alert("low_demand", "Low serving demand favors training-only sizing.")
    elif lab == "lab05":
        lengths = [720,840,910,980,1050,1120,1180,1240,1300,1360,1410,1490,1550,1620,1710,1800,
                   1920,2040,2180,2350,2500,2720,2980,3250,3600,4100,4800,5600,6900,8800,11500,16000]
        lengths = [min(x, p["max_tail_tokens"]) for x in lengths[:-1]] + [p["max_tail_tokens"]]
        capped = [min(x, p["cap_tokens"]) for x in lengths]
        rate = p["prompt_pass_rate"]
        idle = 100 * (1 - sum(lengths) / len(lengths) / max(lengths))
        m = {"idle_pct": idle, "capped_util_pct": 100 * sum(capped) / len(capped) / max(capped),
             "step_speedup_x": max(lengths) / max(capped), "zero_adv_waste_pct": 100 * ((1-rate)**8 + rate**8)}
        if idle > 50:
            alert("stragglers", "Synchronous rollout workers spend more than half their time idle.")
        if m["zero_adv_waste_pct"] > 40:
            alert("zero_advantage", "More than 40% of GRPO groups have no reward variation.")
    elif lab == "lab06":
        transfer = 2 * 60 * 8 * 128 * 16384 * 2 / 1e9 * 8000 / p["kv_link_gbps"]
        # Lab 06 measures only the single-core and multi-core router regimes.
        rate = 150 if p["router_cores"] == 1 else 363.8
        m = {"transfer_ms": transfer, "prefill_ms": p["prefill_ms"], "colocated_itl_ms": 18 + p["prefill_ms"],
             "disaggregated_itl_ms": 18, "router_starvation_pct": 100 * (1-rate/400)}
        if transfer > p["prefill_ms"]:
            alert("slow_link", "KV transfer exceeds prefill compute. Recompute or colocate.")
        if p["router_cores"] == 1:
            alert("gil_router", "Single-core routing starves the decode fleet.")
    elif lab == "lab07":
        steps = p["steps_T"]
        rate = p["step_reliability_p"]
        recall = p["verifier_recall"]
        retry = (1-rate) * recall
        verified = (1 - retry**3 - (1-rate)*(1-recall)*(1+retry+retry**2)) ** steps
        raw = 2000 * steps + 1500 * steps * (steps-1) / 2
        prompts = 2500 * steps if p["compact_context"] else raw
        m = {"open_loop_success_pct": 100 * rate**steps, "verified_success_pct": 100 * verified,
             "prompt_tokens": prompts, "open_tokens_per_success": raw / rate**steps,
             "verified_tokens_per_success": prompts * 1.15 / verified}
        if rate**steps < 0.5:
            alert("compounding", "Open-loop success falls below 50% across this many dependent steps.")
        if steps == 1:
            alert("one_step", "A single step has no multi-step compounding benefit.")
    elif lab == "lab08":
        vectors = [[.18,.85,.50],[.42,.80,.60],[.55,.75,.85],[.35,.70,.95]]
        residual = sum([v[0]*(1-v[1]*p["enable_guardrails"])*(1-v[2]*p["enable_sandbox"]) for v in vectors])
        survival = 100 * 2.718281828459045 ** (-p["ft_steps"] / (450 if p["use_tar"] else 15))
        m = {"hosted_bypass_pct": 100 * residual / len(vectors), "open_weight_survival_pct": survival,
             "retain_accuracy_tax_pct": 10.6 if p["use_tar"] else 0}
        if survival < 20:
            alert("safeguard_decay", "Modeled open-weight safeguard survival falls below 20%.")
        if m["hosted_bypass_pct"] > 10:
            alert("hosted_bypass", "Average residual hosted bypass exceeds 10%.")
    elif lab == "lab09":
        # Hypothetical co-design scenario. These are user-editable assumptions,
        # not measured benchmark or pricing data.
        bf16_critical = 989 / 3.35
        w4a16_critical = bf16_critical / 4
        batch = p["interactive_batch_size"]
        large_success = p["large_model_single_sample_success_pct"] / 100
        compact_success = p["compact_model_single_sample_success_pct"] / 100
        k = p["test_time_samples"]
        pass_k = 1 - (1 - compact_success) ** k
        compact_cost_per_success = p["compact_attempt_cost_ratio"] / compact_success
        large_cost_per_success = 1 / large_success
        cost_advantage = large_cost_per_success / compact_cost_per_success
        noise_adjusted = pass_k * (1 - p["verifier_noise_penalty_pct"] / 100)
        m = {
            "h100_bf16_critical_batch": bf16_critical,
            "w4a16_critical_batch": w4a16_critical,
            "bf16_util_at_interactive_batch_pct": min(100, 100 * batch / bf16_critical),
            "w4a16_util_at_interactive_batch_pct": min(100, 100 * batch / w4a16_critical),
            "large_model_single_sample_success_pct": 100 * large_success,
            "compact_model_pass_at_k_pct": 100 * pass_k,
            "cost_per_success_large_vs_compact_x": cost_advantage,
            "verifier_noise_adjusted_pass_proxy_pct": 100 * noise_adjusted,
        }
        if k == 1:
            alert("no_test_time_gain", "One compact sample provides no test-time sampling gain.")
        if cost_advantage < 1:
            alert("compact_cost_advantage_lost", "Under these assumed costs and success rates, the compact-model strategy costs more per success.")
        if noise_adjusted < large_success:
            alert("verifier_noise", "The illustrative noise penalty lowers the compact pass proxy below the large-model single-sample assumption.")
    return {"metrics": m, "breakpoints": alerts}


def flywheel(p):
    """Amortize Lab 04 training over its 20T-token forecast, in GPU-equivalent ms."""
    harness = scenario("lab07", {"steps_T": p["agent_steps"], "step_reliability_p": .9,
                       "verifier_recall": .95, "compact_context": p["use_harness"]})["metrics"]
    tokens = harness["verified_tokens_per_success"] if p["use_harness"] else harness["open_tokens_per_success"]
    kv = scenario("lab02", {"seq_len": p["seq_len"], "kv_budget_gib": 40, "routing_skew": 1})["metrics"]
    gib = kv["mla_kv_gib"] if p["use_mla"] else kv["mha_kv_gib"]
    transfer = gib * 1024**3 / 1e9 * 8000 / p["interconnect_gbps"]
    prefill = 320 * p["seq_len"] / 16384
    itl = 18 if p["use_disagg"] else 18 + prefill
    handoff = transfer if p["use_disagg"] else prefill
    rollout = 4096 if p["use_async"] else 16000
    sizing = scenario("lab04", {"serving_tokens_T": 20, "epochs": 8})["metrics"]
    train_ms_per_token = sizing["training_flops"] / 20e12 / 500e12 * 1000
    # Lab 06 supplies prefill time per input token. The scenario budgets one
    # decode interval per step, one rollout and, if disaggregated, one handoff.
    token_ms = 320 / 16384 + train_ms_per_token
    work_ms = tokens * token_ms + p["agent_steps"] * itl + rollout / 60 * 1000
    if p["use_disagg"]:
        work_ms += handoff
    reference = (325000 / .9**20) * token_ms + 20 * 338 + 16000 / 60 * 1000
    if p["use_disagg"] and transfer > prefill:
        plane, advice = 4, "KV handoff exceeds recomputation. Use a faster link or colocate."
    elif gib > 40:
        plane, advice = 1, "KV state exceeds the Lab 02 reference budget. Compress the cache."
    elif not p["use_harness"] and harness["open_loop_success_pct"] < 50:
        plane, advice = 5, "Per-step failures compound. Verify intermediate state."
    elif not p["use_async"]:
        plane, advice = 3, "Cap the rollout tail to reduce synchronous waiting."
    else:
        plane, advice = 2, "Revisit lifecycle sizing against the resulting serving demand."
    return {"bottleneck_plane": plane, "lifecycle_cost_index": p["daily_requests"] * work_ms / reference,
            "p99_itl_ms": itl, "task_success_pct": harness["verified_success_pct"] if p["use_harness"] else harness["open_loop_success_pct"],
            "tokens_per_success": tokens, "kv_transfer_ms": transfer, "recommendations": [advice],
            "assumptions": "Daily GPU-equivalent time relative to one baseline task. Lab 04 training is amortized over its 20T-token forecast at Lab 03’s 500 TFLOP/s effective rate. Prompt prefill scales linearly. Each completed task budgets one decode interval per step, one rollout, and a KV transfer when disaggregated. This is a scenario estimate, not a measured bill."}
