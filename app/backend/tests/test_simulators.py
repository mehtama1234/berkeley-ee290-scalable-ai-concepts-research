import pytest
from app.backend.schemas import LABS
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
])
def test_breakpoint_reversal(repo, lab, code, field, unsafe, safe):
    for value, tripped in [(unsafe,True),(safe,False)]:
        params = {field:value}
        if code == "hosted_bypass":
            params["enable_sandbox"] = False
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
