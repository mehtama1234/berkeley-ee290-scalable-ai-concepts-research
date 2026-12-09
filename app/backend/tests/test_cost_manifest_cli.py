import hashlib
import json
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from scripts.attach_attempt_cost_manifest import CostManifestError, attach_cost_manifest
from app.backend.decision_records import verify_operator_evidence_reference
import scripts.attach_attempt_cost_manifest as cost_cli


ARMS = ("incumbent", "servingPlanner", "aetherstack")


def _package(tmp_path: Path):
    root = tmp_path / "repo"
    source_reference = "app/backend/tests/fixtures/task.json"
    task_source = root / source_reference
    task_source.parent.mkdir(parents=True)
    task_source.write_text('{"task":"synthetic"}\n', encoding="utf-8")
    task_hash = hashlib.sha256(task_source.read_bytes()).hexdigest()
    record = {"schema_version": 1, "task_records": []}
    manifest = {"schema_version": 3, "entries": []}
    policies = {}
    for arm_index, arm in enumerate(ARMS, 1):
        spend = float(arm_index)
        breakdown = {
            "model_inference_usd": spend - 0.5,
            "tool_execution_usd": 0.1,
            "evaluation_usd": 0.1,
            "human_review_usd": 0.1,
            "infrastructure_usd": 0.1,
            "other_usd": 0.1,
        }
        cost_source_reference = f"data/evidence/provider-usage-{arm}.json"
        cost_source_path = root / cost_source_reference
        cost_source_path.parent.mkdir(parents=True, exist_ok=True)
        cost_source_path.write_text(json.dumps({"components_usd": breakdown}) + "\n", encoding="utf-8")
        cost_source_hash = hashlib.sha256(cost_source_path.read_bytes()).hexdigest()
        policies[arm] = {
            "submitted": True, "accepted": False, "on_time": True,
            "review_required": False, "human_interventions": 0,
            "attempts": [{
                "attempt_number": 1, "spend_usd": spend,
                "automated_checks": "passed", "human_review": "not_required",
                "cost_breakdown": breakdown,
            }],
        }
        manifest["entries"].append({
            "task_id": "task-1", "policy": arm, "attempt_number": 1,
            "spend_usd": spend, "cost_breakdown": breakdown,
            "component_evidence": [
                {"component": component, "amount_usd": amount,
                 "source_reference": cost_source_reference, "source_sha256": cost_source_hash,
                 "source_json_pointer": f"/components_usd/{component}",
                 "allocation_basis": "synthetic per-attempt usage allocation"}
                for component, amount in breakdown.items()
            ],
        })
    record["task_records"].append({
        "task_id": "task-1", "block_id": "block-1",
        "task_reference": source_reference, "task_sha256": task_hash,
        "policies": policies,
    })
    manifest_path = root / "data/evidence/attempt-cost-manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    record_path = tmp_path / "decision.json"
    record_path.write_text(json.dumps(record), encoding="utf-8")
    return root, record_path, manifest_path, record, manifest


def test_attach_cost_manifest_reconciles_and_pins_every_attempt(tmp_path):
    root, record_path, manifest_path, record, manifest = _package(tmp_path)
    output = tmp_path / "attached.json"
    result = attach_cost_manifest(
        record_path=record_path, manifest_path=manifest_path, output_path=output,
        reference="data/evidence/attempt-cost-manifest.json", repository_root=root,
    )
    attached = json.loads(output.read_text(encoding="utf-8"))
    digest = hashlib.sha256(manifest_path.read_bytes()).hexdigest()

    assert result["status"] == "verified_and_attached"
    assert result["attempt_count"] == 3
    assert all(
        attempt["cost_source_reference"] == "data/evidence/attempt-cost-manifest.json"
        and attempt["cost_source_sha256"] == digest
        for task in attached["task_records"]
        for policy in task["policies"].values()
        for attempt in policy["attempts"]
    )
    assert json.loads(record_path.read_text(encoding="utf-8")) == record
    assert output.stat().st_mode & 0o777 == 0o600

    with pytest.raises(CostManifestError, match="output already exists"):
        attach_cost_manifest(
            record_path=record_path, manifest_path=manifest_path, output_path=output,
            reference="data/evidence/attempt-cost-manifest.json", repository_root=root,
        )


def test_cost_manifest_v3_json_schema_matches_operator_fixture(tmp_path):
    _root, _record_path, _manifest_path, _record, manifest = _package(tmp_path)
    schema_path = Path(__file__).resolve().parents[3] / "vision/schemas/attempt-cost-evidence-manifest-v3.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    validator.check_schema(schema)
    assert list(validator.iter_errors(manifest)) == []

    missing_pointer = json.loads(json.dumps(manifest))
    del missing_pointer["entries"][0]["component_evidence"][0]["source_json_pointer"]
    assert any("source_json_pointer" in error.message for error in validator.iter_errors(missing_pointer))


def test_cost_manifest_v4_reconciles_usage_to_registered_rate_card(tmp_path):
    root, record_path, manifest_path, _record, manifest = _package(tmp_path)
    rates = []
    rate_path = root / "data/evidence/cost-rate-card.json"
    for entry in manifest["entries"]:
        for index, component in enumerate(entry["component_evidence"]):
            resource = f"{entry['policy']}-{component['component']}"
            rate = {
                "resource": resource,
                "unit": "unit",
                "unit_cost_usd": component["amount_usd"],
            }
            rate_index = len(rates)
            rates.append(rate)
            component.update({
                "resource": resource,
                "unit": "unit",
                "quantity": 1.0,
                "unit_rate_usd": component["amount_usd"],
                "rate_card_source_reference": "data/evidence/cost-rate-card.json",
                "rate_card_json_pointer": f"/rates/{rate_index}",
            })
    rate_path.write_text(json.dumps({
        "schema": "aetherstack.cost-rate-card/1", "currency": "USD", "rates": rates,
    }) + "\n", encoding="utf-8")
    rate_digest = hashlib.sha256(rate_path.read_bytes()).hexdigest()
    for entry in manifest["entries"]:
        for component in entry["component_evidence"]:
            component["rate_card_source_sha256"] = rate_digest
    manifest["schema_version"] = 4
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    schema_path = Path(__file__).resolve().parents[3] / "vision/schemas/attempt-cost-evidence-manifest-v4.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    validator = Draft202012Validator(schema)
    validator.check_schema(schema)
    assert list(validator.iter_errors(manifest)) == []

    result = attach_cost_manifest(
        record_path=record_path,
        manifest_path=manifest_path,
        output_path=tmp_path / "attached-v4.json",
        reference="data/evidence/attempt-cost-manifest.json",
        repository_root=root,
        registered_rate_card_sha256=rate_digest,
    )
    assert result["status"] == "verified_and_attached"
    api_check = verify_operator_evidence_reference(
        "data/evidence/attempt-cost-manifest.json",
        hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        root,
        tenant_id="synthetic",
        expected_cost_entries=manifest["entries"],
        expected_rate_card_sha256=rate_digest,
    )
    assert api_check["source_bytes_verified"] is True
    assert all(item["status"] == "verified_matches_source" for item in api_check["cost_evidence_checks"])
    unregistered_check = verify_operator_evidence_reference(
        "data/evidence/attempt-cost-manifest.json",
        hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        root,
        tenant_id="synthetic",
        expected_cost_entries=manifest["entries"],
        expected_rate_card_sha256="0" * 64,
    )
    assert unregistered_check["source_bytes_verified"] is False
    assert all(item["status"] == "rate_card_application_unverified" for item in unregistered_check["cost_evidence_checks"])

    with pytest.raises(CostManifestError, match="preregistered digest"):
        attach_cost_manifest(
            record_path=record_path,
            manifest_path=manifest_path,
            output_path=tmp_path / "unregistered-v4.json",
            reference="data/evidence/attempt-cost-manifest.json",
            repository_root=root,
            registered_rate_card_sha256="0" * 64,
        )


def test_attach_cost_manifest_rejects_mismatches_and_unsafe_references(tmp_path):
    root, record_path, manifest_path, _record, manifest = _package(tmp_path)
    manifest["entries"][0]["cost_breakdown"]["model_inference_usd"] += 0.05
    manifest["entries"][0]["cost_breakdown"]["other_usd"] -= 0.05
    manifest["entries"][0]["component_evidence"][0]["amount_usd"] += 0.05
    manifest["entries"][0]["component_evidence"][-1]["amount_usd"] -= 0.05
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(CostManifestError, match="values do not match"):
        attach_cost_manifest(
            record_path=record_path, manifest_path=manifest_path,
            output_path=tmp_path / "bad.json", reference="data/evidence/attempt-cost-manifest.json",
            repository_root=root,
        )


def test_attach_cost_manifest_rejects_source_pointer_amount_mismatch(tmp_path):
    root, record_path, manifest_path, _record, manifest = _package(tmp_path)
    component = manifest["entries"][0]["component_evidence"][0]
    source_path = root / component["source_reference"]
    source = json.loads(source_path.read_text(encoding="utf-8"))
    source["components_usd"][component["component"]] += 0.25
    source_path.write_text(json.dumps(source) + "\n", encoding="utf-8")
    digest = hashlib.sha256(source_path.read_bytes()).hexdigest()
    for entry in manifest["entries"]:
        for evidence in entry["component_evidence"]:
            if evidence["source_reference"] == component["source_reference"]:
                evidence["source_sha256"] = digest
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(CostManifestError, match="source claim does not match"):
        attach_cost_manifest(
            record_path=record_path, manifest_path=manifest_path,
            output_path=tmp_path / "bad-source-claim.json",
            reference="data/evidence/attempt-cost-manifest.json", repository_root=root,
        )
    with pytest.raises(CostManifestError, match="repository-relative"):
        attach_cost_manifest(
            record_path=record_path, manifest_path=manifest_path,
            output_path=tmp_path / "unsafe.json", reference="../data/evidence/attempt-cost-manifest.json",
            repository_root=root,
        )


def test_attach_cost_manifest_rejects_duplicate_json_keys(tmp_path):
    root, record_path, manifest_path, _record, _manifest = _package(tmp_path)
    manifest_path.write_text('{"schema_version":1,"schema_version":1,"entries":[]}', encoding="utf-8")
    with pytest.raises(CostManifestError, match="duplicate JSON property"):
        attach_cost_manifest(
            record_path=record_path, manifest_path=manifest_path,
            output_path=tmp_path / "duplicate.json", reference="data/evidence/attempt-cost-manifest.json",
            repository_root=root,
        )


def test_cost_manifest_json_read_is_bounded(tmp_path, monkeypatch):
    source = tmp_path / "too-large.json"
    source.write_bytes(b" " * 17)
    monkeypatch.setattr(cost_cli, "MAX_JSON_BYTES", 16)

    def unbounded_read_must_not_be_used(_path):
        raise AssertionError("read_bytes would load the full input before checking its size")

    monkeypatch.setattr(Path, "read_bytes", unbounded_read_must_not_be_used)
    with pytest.raises(CostManifestError, match="exceeds the 16-byte limit"):
        cost_cli._read_json(source, "test JSON")


def test_cost_manifest_inputs_reject_symlinks_and_preserve_targets(tmp_path):
    root, record_path, manifest_path, _record, manifest = _package(tmp_path)
    outside = tmp_path / "outside.json"
    outside.write_bytes(record_path.read_bytes())
    original_record = record_path.with_suffix(".original.json")
    record_path.rename(original_record)
    record_path.symlink_to(outside)

    with pytest.raises(CostManifestError, match="cannot read decision export"):
        attach_cost_manifest(
            record_path=record_path, manifest_path=manifest_path,
            output_path=tmp_path / "symlink-input.json",
            reference="data/evidence/attempt-cost-manifest.json", repository_root=root,
        )
    assert outside.read_bytes() == original_record.read_bytes()


def test_cost_manifest_component_source_and_output_reject_symlinks(tmp_path):
    root, record_path, manifest_path, _record, manifest = _package(tmp_path)
    source_reference = manifest["entries"][0]["component_evidence"][0]["source_reference"]
    source_path = root / source_reference
    outside_source = tmp_path / "outside-source.json"
    outside_source.write_bytes(source_path.read_bytes())
    saved_source = source_path.with_suffix(".saved.json")
    source_path.rename(saved_source)
    source_path.symlink_to(outside_source)

    with pytest.raises(CostManifestError, match="cannot read cost component source"):
        attach_cost_manifest(
            record_path=record_path, manifest_path=manifest_path,
            output_path=tmp_path / "symlink-source.json",
            reference="data/evidence/attempt-cost-manifest.json", repository_root=root,
        )
    assert outside_source.read_bytes() == saved_source.read_bytes()
    source_path.unlink()
    saved_source.rename(source_path)

    output = tmp_path / "linked-output.json"
    outside_output = tmp_path / "outside-output.json"
    outside_output.write_bytes(b"preserve")
    output.symlink_to(outside_output)
    with pytest.raises(CostManifestError, match="output already exists"):
        attach_cost_manifest(
            record_path=record_path, manifest_path=manifest_path,
            output_path=output,
            reference="data/evidence/attempt-cost-manifest.json", repository_root=root,
        )
    assert outside_output.read_bytes() == b"preserve"


def test_cost_manifest_command_emits_a_machine_readable_receipt(tmp_path, monkeypatch, capsys):
    root, record_path, manifest_path, _record, _manifest = _package(tmp_path)
    monkeypatch.setattr(cost_cli, "ROOT", root)
    output = tmp_path / "cli-attached.json"
    result = cost_cli.main([
        "--record", str(record_path), "--manifest", str(manifest_path),
        "--reference", "data/evidence/attempt-cost-manifest.json", "--output", str(output),
    ])
    response = json.loads(capsys.readouterr().out)
    assert result == 0
    assert response["status"] == "verified_and_attached"
    assert response["attempt_count"] == 3
