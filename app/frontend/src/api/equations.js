var _pyfunc_op_add = function (a, b) { // nargs: 2
    if (Array.isArray(a) && Array.isArray(b)) {
        return a.concat(b);
    } return a + b;
};
var _pyfunc_op_equals = function op_equals (a, b) { // nargs: 2
    var a_type = typeof a;
    // If a (or b actually) is of type string, number or boolean, we don't need
    // to do all the other type checking below.
    if (a_type === "string" || a_type === "boolean" || a_type === "number") {
        return a == b;
    }

    if (a == null || b == null) {
    } else if (Array.isArray(a) && Array.isArray(b)) {
        var i = 0, iseq = a.length == b.length;
        while (iseq && i < a.length) {iseq = op_equals(a[i], b[i]); i+=1;}
        return iseq;
    } else if (a.constructor === Object && b.constructor === Object) {
        var akeys = Object.keys(a), bkeys = Object.keys(b);
        akeys.sort(); bkeys.sort();
        var i=0, k, iseq = op_equals(akeys, bkeys);
        while (iseq && i < akeys.length)
            {k=akeys[i]; iseq = op_equals(a[k], b[k]); i+=1;}
        return iseq;
    } return a == b;
};
var _pyfunc_op_mult = function (a, b) { // nargs: 2
    if ((typeof a === 'number') + (typeof b === 'number') === 1) {
        if (a.constructor === String) return _pymeth_repeat.call(a, b);
        if (b.constructor === String) return _pymeth_repeat.call(b, a);
        if (Array.isArray(b)) {var t=a; a=b; b=t;}
        if (Array.isArray(a)) {
            var res = []; for (var i=0; i<b; i++) res = res.concat(a);
            return res;
        }
    } return a * b;
};
var _pyfunc_sum = function (x) {  // nargs: 1
    return x.reduce(function(a, b) {return a + b;});
};
var _pyfunc_truthy = function (v) {
    if (v === null || typeof v !== "object") {return v;}
    else if (v.length !== undefined) {return v.length ? v : false;}
    else if (v.byteLength !== undefined) {return v.byteLength ? v : false;}
    else if (v.constructor !== Object) {return true;}
    else {return Object.getOwnPropertyNames(v).length ? v : false;}
};
var _pymeth_append = function (x) { // nargs: 1
    if (!Array.isArray(this)) return this.append.apply(this, arguments);
    this.push(x);
};
var _pymeth_repeat = function(count) { // nargs: 0
    if (this.repeat) return this.repeat(count);
    if (count < 1) return '';
    var result = '', pattern = this.valueOf();
    while (count > 1) {
        if (count & 1) result += pattern;
        count >>= 1, pattern += pattern;
    }
    return result + pattern;
};
var flywheel, scenario;
"Python/PScript-compatible scenario equations from labs/lab01 through lab08.\n\nScenario metrics omit fixed scenario names (e.g. 'at_128k') so changing inputs\ncannot silently mislabel a result. All percentages use the 0..100 scale.\n";
scenario = function flx_scenario (lab, p) {
    var alert, alerts, batch, best_total, best_train, bf16_critical, capped, comm, compact_cost_per_success, compact_success, cost_advantage, d, effective, hybrid, i, idle, intensity, k, large_cost_per_success, large_success, length, lengths, m, mha, mla, n, noise_adjusted, optimal_n, optimal_train, padded, pass_k, prompts, rate, raw, recall, remaining, residual, retry, state, steps, stub1_, stub1_i0, stub1_iter0, stub1_x, survival, tile, tokens, total, train, train_choice_total, transfer, vectors, verified, w4a16_critical;
    m = ({});
    alerts = [];
    alert = (function flx_alert (code, message) {
        _pymeth_append.call(alerts, ({code: code, message: message}));
        return null;
    }).bind(this);

    if (_pyfunc_op_equals(lab, "lab01")) {
        batch = p["batch_M"];
        length = p["seq_len"];
        tile = p["tile_size"];
        intensity = _pyfunc_op_mult(batch, 4096) / (_pyfunc_op_mult(2, batch) + 4096);
        tokens = [17, 135, 42, 260, 89, 13, 198, 67, 145, 31, 210, 54, 112, 25, 179, 93];
        padded = _pyfunc_sum(((function list_comprehension (iter0) {var res = [];var t, i0;if ((typeof iter0 === "object") && (!Array.isArray(iter0))) {iter0 = Object.keys(iter0);}for (i0=0; i0<iter0.length; i0++) {t = iter0[i0];{res.push(_pyfunc_op_mult((Math.floor((_pyfunc_op_add(t, tile) - 1)/tile)), tile));}}return res;}).call(this, tokens)));
        m = ({arithmetic_intensity: intensity, utilization_pct: Math.min(100, ((_pyfunc_op_mult(_pyfunc_op_mult(100, intensity), 3.35)) / 989)), score_matrix_gib: (_pyfunc_op_mult(Math.pow(length, 2), 2)) / Math.pow(1024, 3), hbm_reduction_x: (_pyfunc_op_mult(8, length) + 1024) / (1024 + (_pyfunc_op_mult(512, length) / _pyfunc_op_mult(tile, 16))), padding_waste_pct: _pyfunc_op_mult(100, (1 - (_pyfunc_sum(tokens) / padded)))});
        if ((intensity < 295.2)) {
            alert("memory_bound", "HBM bandwidth limits arithmetic throughput below the roofline ridge.");
        }
    } else if (_pyfunc_op_equals(lab, "lab02")) {
        length = p["seq_len"];
        mha = (_pyfunc_op_mult((_pyfunc_op_mult((_pyfunc_op_mult((_pyfunc_op_mult((2 * 60), 64)), 128)), length)), 2)) / Math.pow(1024, 3);
        mla = (_pyfunc_op_mult((_pyfunc_op_mult((60 * 576), length)), 2)) / Math.pow(1024, 3);
        hybrid = _pyfunc_op_add((_pyfunc_op_mult(0.1, mha) / 8), ((0.9 * 60) / 1024));
        m = ({mha_kv_gib: mha, mla_kv_gib: mla, gqa_kv_gib: mha / 8, hybrid_kv_gib: hybrid, mha_max_batch: Math.floor(p["kv_budget_gib"]/mha), mla_max_batch: Math.floor(p["kv_budget_gib"]/mla), hybrid_max_batch: Math.floor(p["kv_budget_gib"]/hybrid), skew_slowdown_x: p["routing_skew"]});
        if (_pyfunc_op_equals(m["mha_max_batch"], 0)) {
            alert("kv_capacity", "One MHA request exceeds the KV budget.");
        }
        if ((p["routing_skew"] > 2)) {
            alert("routing_skew", "The busiest expert has more than twice the mean load.");
        }
    } else if (_pyfunc_op_equals(lab, "lab03")) {
        state = (_pyfunc_op_mult(_pyfunc_op_mult(p["model_params_b"], 1000000000.0), 16)) / Math.pow(1024, 3);
        comm = _pyfunc_op_mult(((_pyfunc_op_mult((2 * 2), 7)) / 8), ((_pyfunc_op_mult((_pyfunc_op_mult((4 * 4096), 8192)), 2)) / 1000000000.0));
        m = ({static_state_gib: state, fsdp_per_gpu_gib: state / p["n_gpus"], tp_comm_ms: _pyfunc_op_mult(1000, comm) / ((_pyfunc_truthy(p["tp_crosses_node"]))? (50) : (450)), bubble_pct: 700 / (p["microbatches_M"] + 7)});
        if (_pyfunc_truthy(p["tp_crosses_node"])) {
            alert("cross_node", "TP=8 crosses the node boundary. InfiniBand communication exceeds layer compute.");
        }
        if ((m["bubble_pct"] > 20)) {
            alert("pipeline_bubble", "Pipeline bubbles consume more than 20% of the schedule.");
        }
    } else if (_pyfunc_op_equals(lab, "lab04")) {
        best_train = 1e+90;
        best_total = 1e+90;
        train_choice_total = 0;
        optimal_n = 0;
        optimal_train = 0;
        for (i = 10; i < 1001; i += 5) {
            n = _pyfunc_op_mult(i, 100000000.0);
            remaining = (2.05 - 1.69) - (406.4 / Math.pow(n, 0.34));
            if ((remaining <= 0.005)) {
                continue;
            }
            d = Math.pow((410.7 / remaining), (1 / 0.28));
            train = _pyfunc_op_mult(_pyfunc_op_mult(6, n), d);
            total = _pyfunc_op_add(train, (_pyfunc_op_mult((_pyfunc_op_mult(_pyfunc_op_mult(2, n), p["serving_tokens_T"])), 1000000000000.0)));
            if ((train < best_train)) {
                best_train = train;
                train_choice_total = total;
            }
            if ((total < best_total)) {
                best_total = total;
                optimal_n = n;
                optimal_train = train;
            }
        }
        effective = 1 + (_pyfunc_op_mult(15, (1 - (Math.pow(2.718281828459045, ((-(p["epochs"] - 1)) / 15))))));
        m = ({optimal_model_b: optimal_n / 1000000000.0, lifecycle_compute_saving_x: train_choice_total / best_total, training_flops: optimal_train, effective_tokens_T: effective, repetition_efficiency: effective / p["epochs"]});
        if ((p["epochs"] > 4)) {
            alert("repetition", "Repeated epochs have diminishing effective unique-token yield.");
        }
        if ((p["serving_tokens_T"] < 0.5)) {
            alert("low_demand", "Low serving demand favors training-only sizing.");
        }
    } else if (_pyfunc_op_equals(lab, "lab05")) {
        lengths = [720, 840, 910, 980, 1050, 1120, 1180, 1240, 1300, 1360, 1410, 1490, 1550, 1620, 1710, 1800, 1920, 2040, 2180, 2350, 2500, 2720, 2980, 3250, 3600, 4100, 4800, 5600, 6900, 8800, 11500, 16000];
        lengths = _pyfunc_op_add(((function list_comprehension (iter0) {var res = [];var x, i0;if ((typeof iter0 === "object") && (!Array.isArray(iter0))) {iter0 = Object.keys(iter0);}for (i0=0; i0<iter0.length; i0++) {x = iter0[i0];{res.push(Math.min(x, p["max_tail_tokens"]));}}return res;}).call(this, lengths.slice(0,-1))), ([p["max_tail_tokens"]]));
        stub1_ = [];stub1_iter0 = lengths;if ((typeof stub1_iter0 === "object") && (!Array.isArray(stub1_iter0))) {stub1_iter0 = Object.keys(stub1_iter0);}for (stub1_i0=0; stub1_i0<stub1_iter0.length; stub1_i0++) {stub1_x = stub1_iter0[stub1_i0];{stub1_.push(Math.min(stub1_x, p["cap_tokens"]));}}
        capped = stub1_;
        rate = p["prompt_pass_rate"];
        idle = _pyfunc_op_mult(100, (1 - ((_pyfunc_sum(lengths) / lengths.length) / Math.max.apply(null, lengths))));
        m = ({idle_pct: idle, capped_util_pct: ((_pyfunc_op_mult(100, _pyfunc_sum(capped))) / capped.length) / Math.max.apply(null, capped), step_speedup_x: Math.max.apply(null, lengths) / Math.max.apply(null, capped), zero_adv_waste_pct: _pyfunc_op_mult(100, (_pyfunc_op_add((Math.pow((1 - rate), 8)), Math.pow(rate, 8))))});
        if ((idle > 50)) {
            alert("stragglers", "Synchronous rollout workers spend more than half their time idle.");
        }
        if ((m["zero_adv_waste_pct"] > 40)) {
            alert("zero_advantage", "More than 40% of GRPO groups have no reward variation.");
        }
    } else if (_pyfunc_op_equals(lab, "lab06")) {
        transfer = (_pyfunc_op_mult(((_pyfunc_op_mult((_pyfunc_op_mult((_pyfunc_op_mult((_pyfunc_op_mult((2 * 60), 8)), 128)), 16384)), 2)) / 1000000000.0), 8000)) / p["kv_link_gbps"];
        rate = (_pyfunc_op_equals(p["router_cores"], 1))? (150) : (363.8);
        m = ({transfer_ms: transfer, prefill_ms: p["prefill_ms"], colocated_itl_ms: 18 + p["prefill_ms"], disaggregated_itl_ms: 18, router_starvation_pct: _pyfunc_op_mult(100, (1 - (rate / 400)))});
        if ((transfer > p["prefill_ms"])) {
            alert("slow_link", "KV transfer exceeds prefill compute. Recompute or colocate.");
        }
        if (_pyfunc_op_equals(p["router_cores"], 1)) {
            alert("gil_router", "Single-core routing starves the decode fleet.");
        }
    } else if (_pyfunc_op_equals(lab, "lab07")) {
        steps = p["steps_T"];
        rate = p["step_reliability_p"];
        recall = p["verifier_recall"];
        retry = _pyfunc_op_mult((1 - rate), recall);
        verified = Math.pow(((1 - Math.pow(retry, 3)) - (_pyfunc_op_mult((_pyfunc_op_mult((1 - rate), (1 - recall))), ((1 + retry) + Math.pow(retry, 2))))), steps);
        raw = _pyfunc_op_add(_pyfunc_op_mult(2000, steps), ((_pyfunc_op_mult(_pyfunc_op_mult(1500, steps), (steps - 1))) / 2));
        prompts = (_pyfunc_truthy(p["compact_context"]))? (_pyfunc_op_mult(2500, steps)) : (raw);
        m = ({open_loop_success_pct: _pyfunc_op_mult(100, Math.pow(rate, steps)), verified_success_pct: _pyfunc_op_mult(100, verified), prompt_tokens: prompts, open_tokens_per_success: raw / Math.pow(rate, steps), verified_tokens_per_success: _pyfunc_op_mult(prompts, 1.15) / verified});
        if ((Math.pow(rate, steps) < 0.5)) {
            alert("compounding", "Open-loop success falls below 50% across this many dependent steps.");
        }
        if (_pyfunc_op_equals(steps, 1)) {
            alert("one_step", "A single step has no multi-step compounding benefit.");
        }
    } else if (_pyfunc_op_equals(lab, "lab08")) {
        vectors = [[0.18, 0.85, 0.5], [0.42, 0.8, 0.6], [0.55, 0.75, 0.85], [0.35, 0.7, 0.95]];
        residual = _pyfunc_sum(((function list_comprehension (iter0) {var res = [];var v, i0;if ((typeof iter0 === "object") && (!Array.isArray(iter0))) {iter0 = Object.keys(iter0);}for (i0=0; i0<iter0.length; i0++) {v = iter0[i0];{res.push(_pyfunc_op_mult((_pyfunc_op_mult(v[0], (1 - _pyfunc_op_mult(v[1], p["enable_guardrails"])))), (1 - _pyfunc_op_mult(v[2], p["enable_sandbox"]))));}}return res;}).call(this, vectors)));
        survival = _pyfunc_op_mult(100, (Math.pow(2.718281828459045, ((-p["ft_steps"]) / ((_pyfunc_truthy(p["use_tar"]))? (450) : (15))))));
        m = ({hosted_bypass_pct: _pyfunc_op_mult(100, residual) / vectors.length, open_weight_survival_pct: survival, retain_accuracy_tax_pct: (_pyfunc_truthy(p["use_tar"]))? (10.6) : (0)});
        if ((survival < 20)) {
            alert("safeguard_decay", "Modeled open-weight safeguard survival falls below 20%.");
        }
        if ((m["hosted_bypass_pct"] > 10)) {
            alert("hosted_bypass", "Average residual hosted bypass exceeds 10%.");
        }
    } else if (_pyfunc_op_equals(lab, "lab09")) {
        bf16_critical = 989 / 3.35;
        w4a16_critical = bf16_critical / 4;
        batch = p["interactive_batch_size"];
        large_success = p["large_model_single_sample_success_pct"] / 100;
        compact_success = p["compact_model_single_sample_success_pct"] / 100;
        k = p["test_time_samples"];
        pass_k = 1 - (Math.pow((1 - compact_success), k));
        compact_cost_per_success = p["compact_attempt_cost_ratio"] / compact_success;
        large_cost_per_success = 1 / large_success;
        cost_advantage = large_cost_per_success / compact_cost_per_success;
        noise_adjusted = _pyfunc_op_mult(pass_k, (1 - (p["verifier_noise_penalty_pct"] / 100)));
        m = ({h100_bf16_critical_batch: bf16_critical, w4a16_critical_batch: w4a16_critical, bf16_util_at_interactive_batch_pct: Math.min(100, (_pyfunc_op_mult(100, batch) / bf16_critical)), w4a16_util_at_interactive_batch_pct: Math.min(100, (_pyfunc_op_mult(100, batch) / w4a16_critical)), large_model_single_sample_success_pct: _pyfunc_op_mult(100, large_success), compact_model_pass_at_k_pct: _pyfunc_op_mult(100, pass_k), cost_per_success_large_vs_compact_x: cost_advantage, verifier_noise_adjusted_pass_proxy_pct: _pyfunc_op_mult(100, noise_adjusted)});
        if (_pyfunc_op_equals(k, 1)) {
            alert("no_test_time_gain", "One compact sample provides no test-time sampling gain.");
        }
        if ((cost_advantage < 1)) {
            alert("compact_cost_advantage_lost", "Under these assumed costs and success rates, the compact-model strategy costs more per success.");
        }
        if ((noise_adjusted < large_success)) {
            alert("verifier_noise", "The illustrative noise penalty lowers the compact pass proxy below the large-model single-sample assumption.");
        }
    }
    return ({metrics: m, breakpoints: alerts});
};

flywheel = function flx_flywheel (p) {
    var advice, gib, handoff, harness, itl, kv, plane, prefill, reference, rollout, sizing, stub2_, stub3_, stub4_, stub5_, stub6_, token_ms, tokens, train_ms_per_token, transfer, work_ms;
    // Amortize Lab 04 training over its 20T-token forecast, in GPU-equivalent ms.
    harness = scenario("lab07", ({steps_T: p["agent_steps"], step_reliability_p: 0.9, verifier_recall: 0.95, compact_context: p["use_harness"]}))["metrics"];
    tokens = (_pyfunc_truthy(p["use_harness"]))? (harness["verified_tokens_per_success"]) : (harness["open_tokens_per_success"]);
    kv = scenario("lab02", ({seq_len: p["seq_len"], kv_budget_gib: 40, routing_skew: 1}))["metrics"];
    gib = (_pyfunc_truthy(p["use_mla"]))? (kv["mla_kv_gib"]) : (kv["mha_kv_gib"]);
    transfer = (_pyfunc_op_mult(((_pyfunc_op_mult(gib, Math.pow(1024, 3))) / 1000000000.0), 8000)) / p["interconnect_gbps"];
    prefill = _pyfunc_op_mult(320, p["seq_len"]) / 16384;
    itl = (_pyfunc_truthy(p["use_disagg"]))? (18) : (18 + prefill);
    handoff = (_pyfunc_truthy(p["use_disagg"]))? (transfer) : (prefill);
    rollout = (_pyfunc_truthy(p["use_async"]))? (4096) : (16000);
    sizing = scenario("lab04", ({serving_tokens_T: 20, epochs: 8}))["metrics"];
    train_ms_per_token = _pyfunc_op_mult(((sizing["training_flops"] / 20000000000000.0) / 500000000000000.0), 1000);
    token_ms = _pyfunc_op_add((320 / 16384), train_ms_per_token);
    work_ms = _pyfunc_op_add((_pyfunc_op_add(_pyfunc_op_mult(tokens, token_ms), _pyfunc_op_mult(p["agent_steps"], itl))), (_pyfunc_op_mult((rollout / 60), 1000)));
    if (_pyfunc_truthy(p["use_disagg"])) {
        work_ms = _pyfunc_op_add(work_ms, handoff);
    }
    reference = _pyfunc_op_add((_pyfunc_op_add((_pyfunc_op_mult((325000 / Math.pow(0.9, 20)), token_ms)), (20 * 338))), (_pyfunc_op_mult((16000 / 60), 1000)));
    if ((_pyfunc_truthy(p["use_disagg"]) && (transfer > prefill))) {
        stub2_ = [4, "KV handoff exceeds recomputation. Use a faster link or colocate."];
        plane = stub2_[0];advice = stub2_[1];
    } else if ((gib > 40)) {
        stub3_ = [1, "KV state exceeds the Lab 02 reference budget. Compress the cache."];
        plane = stub3_[0];advice = stub3_[1];
    } else if ((((!_pyfunc_truthy(p["use_harness"]))) && (harness["open_loop_success_pct"] < 50))) {
        stub4_ = [5, "Per-step failures compound. Verify intermediate state."];
        plane = stub4_[0];advice = stub4_[1];
    } else if ((!_pyfunc_truthy(p["use_async"]))) {
        stub5_ = [3, "Cap the rollout tail to reduce synchronous waiting."];
        plane = stub5_[0];advice = stub5_[1];
    } else {
        stub6_ = [2, "Revisit lifecycle sizing against the resulting serving demand."];
        plane = stub6_[0];advice = stub6_[1];
    }
    return ({bottleneck_plane: plane, lifecycle_cost_index: _pyfunc_op_mult(p["daily_requests"], work_ms) / reference, p99_itl_ms: itl, task_success_pct: (_pyfunc_truthy(p["use_harness"]))? (harness["verified_success_pct"]) : (harness["open_loop_success_pct"]), tokens_per_success: tokens, kv_transfer_ms: transfer, recommendations: [advice], assumptions: "Daily GPU-equivalent time relative to one baseline task. Lab 04 training is amortized over its 20T-token forecast at Lab 03\u2019s 500 TFLOP/s effective rate. Prompt prefill scales linearly. Each completed task budgets one decode interval per step, one rollout, and a KV transfer when disaggregated. This is a scenario estimate, not a measured bill."});
};
export { scenario, flywheel };
