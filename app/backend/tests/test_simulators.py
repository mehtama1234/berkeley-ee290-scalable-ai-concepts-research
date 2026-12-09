import pytest
import hashlib
from app.backend.schemas import LABS
from app.backend.lab09_baseline import LAB09_BASELINE
from app.backend.simulators import simulate


@pytest.mark.parametrize("lab", LABS)
def test_canonical_operating_points(repo, lab):
    result = simulate(repo, lab, {})
    for key, expected in repo.labs[lab]["metrics"].items():
        actual = result.simulated[key]
        if type(expected) in (int,float):
            assert actual == pytest.approx(expected, rel=.001)
        else:
            assert actual == expected
    assert all(p.baseline == p.simulated for p in result.series)


def test_lab09_evidence_register_pins_scope_and_blocks_unearned_claims(repo):
    evidence = repo.labs["lab09"]["evidence"]
    assert evidence["status"] == "partially_source_pinned_assumptions_unverified"
    assert evidence["production_claims_allowed"] is False
    for pin in evidence["source_pins"]:
        if pin["source"].startswith("data/"):
            source = repo.root / pin["source"]
            assert hashlib.sha256(source.read_bytes()).hexdigest() == pin["sha256"]
        else:
            paper = next(p for p in repo.papers if p["id"] == pin["source"])
            assert paper["source_sha256"] == pin["sha256"]
    h100 = next(source for source in evidence["checked_sources"] if source["sku"] == "H100 SXM")
    assert h100["reported_memory_bandwidth_gb_s"] == 3350
    assert h100["reported_bf16_tensor_core_tflop_s_with_sparsity"] == 1979
    assert h100["dense_bf16_tflop_s_derivation"].startswith("1,979 / 2 = 989.5")
    assert hashlib.sha256((repo.root / h100["source"]).read_bytes()).hexdigest() == h100["sha256"]
    assert {item["parameter"] for item in evidence["unverified_assumptions"]} == {
        "large and compact single-sample success",
        "compact attempt cost ratio",
        "verifier noise penalty",
    }
    defaults = evidence["default_evidence"]
    assert {item["parameter"] for item in defaults} == {
        "H100 SXM memory bandwidth", "H100 dense BF16 throughput",
        "W4A16 weight-byte reduction", "Interactive batch size",
        "Large-model single-sample success probability",
        "Compact-model single-sample success probability", "Compact attempt cost ratio",
        "Test-time sample count", "Verifier-noise penalty",
    }
    assert all("scope" in item and item["status"] for item in defaults)
    default_fields = {name: field.default for name, field in LABS["lab09"].model_fields.items()}
    baseline_fields = {
        name: getattr(LAB09_BASELINE, name)
        for name in (
            "interactive_batch_size", "large_model_single_sample_success_pct",
            "compact_model_single_sample_success_pct", "compact_attempt_cost_ratio",
            "test_time_samples", "verifier_noise_penalty_pct",
        )
    }
    assert default_fields == baseline_fields
    bound_fields = {item["field_name"]: item["numeric_value"] for item in defaults if item["field_name"]}
    assert bound_fields == baseline_fields
    for item in defaults:
        if item["source"]:
            assert hashlib.sha256((repo.root / item["source"]).read_bytes()).hexdigest() == item["sha256"]
        else:
            assert item["status"] == "illustrative_assumption_no_numeric_source"
    contract = repo.labs["lab09"]["evaluation_contract"]
    assert contract["status"] == "design_only_not_preregistered"
    assert contract["data_rights_verified"] is False
    assert contract["held_out_execution_authorized"] is False
    assert contract["production_claims_allowed"] is False
    protocol = repo.root / contract["protocol_reference"]
    assert protocol.is_file()
    assert "Calibration and confirmatory cohorts" in protocol.read_text()
    assert "Do not use the scenario's 35% noise penalty" in protocol.read_text()


@pytest.mark.parametrize("lab,code,field,unsafe,safe", [
    ("lab01","memory_bound","batch_M",1,1024),
    ("lab02","kv_capacity","seq_len",131072,4096),
    ("lab02","routing_skew","routing_skew",3.,2.),
    ("lab03","cross_node","tp_crosses_node",True,False),
    ("lab03","pipeline_bubble","microbatches_M",8,64),
    ("lab04","repetition","epochs",8,4),
    ("lab04","low_demand","serving_tokens_T",.1,20.),
    ("lab05","stragglers","max_tail_tokens",16000,2048),
    ("lab05","zero_advantage","prompt_pass_rate",.05,.45),
    ("lab06","slow_link","kv_link_gbps",10,400),
    ("lab06","gil_router","router_cores",1,4),
    ("lab07","compounding","steps_T",20,4),
    ("lab07","one_step","steps_T",1,2),
    ("lab08","safeguard_decay","use_tar",False,True),
    ("lab08","hosted_bypass","enable_guardrails",False,True),
    ("lab09","no_test_time_gain","test_time_samples",1,8),
    ("lab09","compact_cost_advantage_lost","compact_attempt_cost_ratio",2,.035),
])
def test_breakpoint_reversal(repo, lab, code, field, unsafe, safe):
    for value, tripped in [(unsafe,True),(safe,False)]:
        params = {field:value}
        if code == "hosted_bypass":
            params["enable_sandbox"] = False
        if code == "compact_cost_advantage_lost" and not tripped:
            params["large_model_single_sample_success_pct"] = 62
        result = simulate(repo, lab, params)
        assert (code in [alert.code for alert in result.breakpoints]) == tripped


@pytest.mark.parametrize("lab,scenario_metric,reference_metric,digits", [
    ("lab01", "hbm_reduction_x", "naive_vs_flash_hbm_reduction_x", 1),
    ("lab02", "mla_kv_gib", "mla_kv_gib_at_128k", 2),
    ("lab03", "bubble_pct", "pp8_bubble_M64_pct", 1),
    ("lab04", "effective_tokens_T", "effective_tokens_after_8_epochs_on_1T_unique", 2),
    ("lab05", "idle_pct", "sync_rollout_idle_pct", 1),
    ("lab06", "transfer_ms", "rdma_400g_kv_transfer_ms", 1),
    ("lab07", "verified_success_pct", "verified_harness_success_pct", 1),
    ("lab08", "hosted_bypass_pct", "hosted_layered_stack_avg_bypass_pct", 1),
])
def test_chart_equations_match_published_precision(repo, lab, scenario_metric, reference_metric, digits):
    result = simulate(repo, lab, {})
    point = next(p for p in result.series if p.metric == scenario_metric)
    assert round(point.simulated, digits) == repo.labs[lab]["metrics"][reference_metric]
