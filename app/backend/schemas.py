from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from .lab09_baseline import LAB09_BASELINE


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Lab01(Inputs):
    batch_M: int = Field(1024, ge=1, le=8192, json_schema_extra={"step": 1})
    seq_len: int = Field(32768, ge=1024, le=131072, json_schema_extra={"step": 1024})
    tile_size: int = Field(128, ge=32, le=256, json_schema_extra={"step": 1})


class Lab02(Inputs):
    seq_len: int = Field(131072, ge=4096, le=262144, json_schema_extra={"step": 1024})
    kv_budget_gib: int = Field(40, ge=10, le=160, json_schema_extra={"step": 1})
    routing_skew: float = Field(2.3125, ge=1, le=4, json_schema_extra={"step": 0.0125})


class Lab03(Inputs):
    model_params_b: int = Field(70, ge=7, le=405, json_schema_extra={"step": 1})
    n_gpus: int = Field(64, ge=8, le=2048, json_schema_extra={"step": 1})
    tp_crosses_node: bool = False
    microbatches_M: int = Field(64, ge=4, le=128, json_schema_extra={"step": 1})


class Lab04(Inputs):
    serving_tokens_T: float = Field(20, ge=0.1, le=100, json_schema_extra={"step": 0.1})
    epochs: int = Field(8, ge=1, le=16, json_schema_extra={"step": 1})


class Lab05(Inputs):
    max_tail_tokens: int = Field(16000, ge=2048, le=32768, json_schema_extra={"step": 1})
    cap_tokens: int = Field(4096, ge=1024, le=16384, json_schema_extra={"step": 1})
    prompt_pass_rate: float = Field(0.45, ge=0.01, le=0.99, json_schema_extra={"step": 0.01})


class Lab06(Inputs):
    kv_link_gbps: int = Field(400, ge=10, le=800, json_schema_extra={"step": 1})
    prefill_ms: int = Field(320, ge=20, le=1000, json_schema_extra={"step": 1})
    router_cores: int = Field(4, ge=1, le=8, json_schema_extra={"step": 1})


class Lab07(Inputs):
    steps_T: int = Field(20, ge=1, le=50, json_schema_extra={"step": 1})
    step_reliability_p: float = Field(0.9, ge=0.7, le=0.99, json_schema_extra={"step": 0.01})
    verifier_recall: float = Field(0.95, ge=0, le=0.99, json_schema_extra={"step": 0.01})
    compact_context: bool = True


class Lab08(Inputs):
    ft_steps: int = Field(200, ge=0, le=500, json_schema_extra={"step": 1})
    enable_guardrails: bool = True
    enable_sandbox: bool = True
    use_tar: bool = True


class Lab09(Inputs):
    interactive_batch_size: int = Field(LAB09_BASELINE.interactive_batch_size, ge=1, le=512, json_schema_extra={"step": 1})
    large_model_single_sample_success_pct: float = Field(LAB09_BASELINE.large_model_single_sample_success_pct, ge=1, le=99, json_schema_extra={"step": 1})
    compact_model_single_sample_success_pct: float = Field(LAB09_BASELINE.compact_model_single_sample_success_pct, ge=1, le=99, json_schema_extra={"step": 1})
    compact_attempt_cost_ratio: float = Field(LAB09_BASELINE.compact_attempt_cost_ratio, ge=0.001, le=2, json_schema_extra={"step": 0.001})
    test_time_samples: int = Field(LAB09_BASELINE.test_time_samples, ge=1, le=32, json_schema_extra={"step": 1})
    verifier_noise_penalty_pct: float = Field(LAB09_BASELINE.verifier_noise_penalty_pct, ge=0, le=99, json_schema_extra={"step": 1})


LABS = {f"lab0{i}": cls for i, cls in enumerate(
    [Lab01, Lab02, Lab03, Lab04, Lab05, Lab06, Lab07, Lab08, Lab09], start=1
)}


class FlywheelInputs(Inputs):
    seq_len: int = Field(16384, ge=1024, le=262144)
    daily_requests: int = Field(1, ge=1)
    agent_steps: int = Field(20, ge=1, le=50)
    interconnect_gbps: float = Field(400, ge=10, le=800)
    use_mla: bool = False
    use_disagg: bool = False
    use_async: bool = False
    use_harness: bool = False


class SimulationRequest(Inputs):
    params: dict[str, int | float | bool | str] = Field(default_factory=dict)


class BreakpointAlert(BaseModel):
    code: str
    message: str


class SeriesPoint(BaseModel):
    metric: str
    baseline: float
    simulated: float


class SimulationResponse(BaseModel):
    lab_id: str
    fundamental_limit: str
    baseline: dict
    simulated: dict
    series: list[SeriesPoint]
    breakpoints: list[BreakpointAlert]
    takeaway: str


class Canonical(BaseModel):
    model_config = ConfigDict(extra="allow", strict=True)


class PaperEntry(Canonical):
    id: str
    title: str
    pinned_local_source: str
    source_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    inspection_scope: str
    theme_slug: str
    product_plane: str
    fundamental_limit: str


class ProductPlane(Canonical):
    id: str
    name: str
    theme_slugs: list[str]
    lab_ids: list[str]


class FlywheelEdge(Canonical):
    from_plane: str
    to_plane: str
    mechanism: str


class MMLPacketSummary(BaseModel):
    slug: str
    title: str
    fundamental_limit: str
    review_status: Literal["draft_awaiting_meaning_review"]
    claims_allowed: Literal[False]
