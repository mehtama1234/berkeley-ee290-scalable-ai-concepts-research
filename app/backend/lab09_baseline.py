"""Single typed source for Lab 09 baseline inputs and their evidence boundaries."""
from dataclasses import dataclass
import hashlib
import json
import math


@dataclass(frozen=True)
class Lab09Baseline:
    h100_sxm_memory_bandwidth_tb_s: float = 3.35
    h100_bf16_sparse_tflop_s: int = 1979
    w4a16_weight_byte_reduction: int = 4
    interactive_batch_size: int = 64
    large_model_single_sample_success_pct: float = 62
    compact_model_single_sample_success_pct: float = 28
    compact_attempt_cost_ratio: float = 0.035
    test_time_samples: int = 8
    verifier_noise_penalty_pct: float = 35

    @property
    def h100_dense_bf16_tflop_s(self) -> int:
        return int(self.h100_bf16_sparse_tflop_s / 2)


LAB09_BASELINE = Lab09Baseline()

LAB09_SCENARIO_FIELDS = {
    "interactive_batch_size": (int, 1, 512),
    "large_model_single_sample_success_pct": (float, 1, 99),
    "compact_model_single_sample_success_pct": (float, 1, 99),
    "compact_attempt_cost_ratio": (float, 0.001, 2),
    "test_time_samples": (int, 1, 32),
    "verifier_noise_penalty_pct": (float, 0, 99),
}


def validate_lab09_scenario_configuration(value: object) -> dict:
    """Validate the exact selected Lab 09 values before they are preregistered."""
    if not isinstance(value, dict) or set(value) != set(LAB09_SCENARIO_FIELDS):
        raise ValueError("Lab 09 scenario configuration must contain exactly the six selected input values")
    normalized = {}
    for name, (kind, minimum, maximum) in LAB09_SCENARIO_FIELDS.items():
        item = value[name]
        if isinstance(item, bool) or not isinstance(item, (int, float)) or not math.isfinite(item):
            raise ValueError(f"Lab 09 scenario value {name} must be a finite number")
        if kind is int and (not isinstance(item, int) or isinstance(item, bool)):
            raise ValueError(f"Lab 09 scenario value {name} must be an integer")
        if not minimum <= item <= maximum:
            raise ValueError(f"Lab 09 scenario value {name} must be between {minimum} and {maximum}")
        normalized[name] = item if kind is int else float(item)
    return normalized


def canonical_lab09_scenario_configuration(value: object) -> str:
    normalized = validate_lab09_scenario_configuration(value)
    return json.dumps(normalized, sort_keys=True, separators=(",", ":"))


def lab09_scenario_evidence_basis(value: object) -> dict:
    """Bind selected v6 values to the current evidence classification register."""
    selected = validate_lab09_scenario_configuration(value)
    register = default_evidence()
    register_by_field = {item["field_name"]: item for item in register if item["field_name"]}
    entries = []
    for field_name, selected_value in selected.items():
        item = register_by_field[field_name]
        entries.append({
            "field_name": field_name,
            "selected_value": selected_value,
            "illustrative_baseline_value": item["numeric_value"],
            "matches_illustrative_baseline": selected_value == item["numeric_value"],
            "evidence_status": item["status"],
            "source_reference": item["source"],
            "source_sha256": item["sha256"],
            "scope": item["scope"],
        })
    basis = {
        "schema": "aetherstack.lab09-scenario-evidence-basis/1",
        "configuration_sha256": hashlib.sha256(
            canonical_lab09_scenario_configuration(selected).encode("utf-8")
        ).hexdigest(),
        "evidence_register_sha256": hashlib.sha256(
            json.dumps(register, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).hexdigest(),
        "entries": entries,
    }
    basis["evidence_basis_sha256"] = hashlib.sha256(
        json.dumps(basis, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    return basis


def default_evidence() -> list[dict]:
    """Return display-ready evidence bindings derived from the baseline object."""
    b = LAB09_BASELINE
    vendor = "data/evidence/vendor-sources/nvidia-h100-product-page-2026-12-07.html"
    roofline = "data/evidence/imported-github/b6/sha256-b67a37d686fc609e7b348005a382e7a22f3d97e3ac135282f7b6272c13baa92b.blob"
    scaling = "data/evidence/federated-imports/ef/sha256-ef417d6aba1082c35d9ff843daa1065dd49861f4988322c1a87cc8b21fe3cf44.json"
    entries = [
        ("H100 SXM memory bandwidth", b.h100_sxm_memory_bandwidth_tb_s, "TB/s", "source_pinned_vendor_spec", vendor, "870abc510ec3f22a9d4a02ba8798b90f867ebfe7af2fc6394a31259637e3fe6a", "Vendor-listed SKU specification; does not imply realized workload bandwidth."),
        ("H100 dense BF16 throughput", b.h100_dense_bf16_tflop_s, "TFLOP/s", "source_pinned_derivation", vendor, "870abc510ec3f22a9d4a02ba8798b90f867ebfe7af2fc6394a31259637e3fe6a", "Derived by halving the vendor-listed sparsity-enabled peak and truncating down to a whole TFLOP/s; theoretical ceiling, not measured throughput."),
        ("W4A16 weight-byte reduction", b.w4a16_weight_byte_reduction, "x", "source_pinned_mechanism_only", roofline, "b67a37d686fc609e7b348005a382e7a22f3d97e3ac135282f7b6272c13baa92b", "Roofline/precision mechanism context; excludes packing, metadata, kernels, and measured speed."),
        ("Interactive batch size", b.interactive_batch_size, "", "illustrative_assumption_no_numeric_source", None, None, "Scenario setting only; selected to illustrate the modeled roofline crossover."),
        ("Large-model single-sample success probability", b.large_model_single_sample_success_pct, "%", "illustrative_assumption_no_numeric_source", None, None, "Scenario probability only; requires matched permissioned calibration data."),
        ("Compact-model single-sample success probability", b.compact_model_single_sample_success_pct, "%", "illustrative_assumption_no_numeric_source", None, None, "Scenario probability only; requires matched permissioned calibration data."),
        ("Compact attempt cost ratio", b.compact_attempt_cost_ratio, "normalized units", "illustrative_assumption_no_numeric_source", None, None, "Scenario cost only; requires attributable cost measurements on comparable workload and hardware."),
        ("Test-time sample count", b.test_time_samples, "", "source_pinned_method_value_unvalidated", scaling, "ef417d6aba1082c35d9ff843daa1065dd49861f4988322c1a87cc8b21fe3cf44", "Pinned source motivates test-time scaling as a research direction; it does not prescribe k=8 or validate the independence model."),
        ("Verifier-noise penalty", b.verifier_noise_penalty_pct, "%", "illustrative_assumption_no_numeric_source", None, None, "Proxy-only penalty; explicitly not an observed verifier error rate."),
    ]
    field_names = {
        "Interactive batch size": "interactive_batch_size",
        "Large-model single-sample success probability": "large_model_single_sample_success_pct",
        "Compact-model single-sample success probability": "compact_model_single_sample_success_pct",
        "Compact attempt cost ratio": "compact_attempt_cost_ratio",
        "Test-time sample count": "test_time_samples",
        "Verifier-noise penalty": "verifier_noise_penalty_pct",
    }
    result = []
    for parameter, value, unit, status, source, sha256, scope in entries:
        rendered = f"{value:g}{unit}" if unit in {"%", "x"} else f"{value:g} {unit}".strip()
        result.append({
            "parameter": parameter,
            "default_value": rendered,
            "numeric_value": value,
            "field_name": field_names.get(parameter),
            "status": status,
            "source": source,
            "sha256": sha256,
            "scope": scope,
        })
    return result
