import hashlib
import json
from pathlib import Path
import subprocess
import sys
import uuid

import pytest

from evidence_record_store import (
    EvidenceRecordError,
    _verify_local_github_source,
    compare_evidence_records,
    import_evidence_record,
    validate_evidence_record,
)
import evidence_record_store as evidence_record_store_module
from federated_report import (
    build_federated_report,
    _inventory_imported_github_evidence,
    _verify_adapter_lineage,
)
import federated_report as federated_report_module
from github_evidence import parse_pinned_github_source
from scripts.check_federated_report_snapshot import verify_snapshot
import scripts.check_federated_report_snapshot as snapshot_module
import scripts.build_federated_evidence_report as report_builder_module
import scripts.import_evidence_record as evidence_import_cli
from scripts.diagnose_federated_exports import (
    aggregate_status_snapshot,
    compare_aggregate_status,
    diagnose_federated_exports,
    read_aggregate_baseline,
)
import scripts.diagnose_federated_exports as federated_export_diagnostic_module
from scripts.check_matched_trial_readiness import inspect_protocol


ROOT = Path(__file__).resolve().parents[3]
SCHEMA = ROOT / "vision/schemas/evidence-record-v1.schema.json"
EXPORTED_RECORD = ROOT / "data/exports/federated-evidence/signaldesk-inference-aware-test-time-scaling.json"
DEEPMIND_RECORD = ROOT / "data/exports/federated-evidence/google-deepmind-roofline-mml.json"
MLSYS_RECORD = ROOT / "data/exports/federated-evidence/mlsys-moe-serving-tax-mml.json"


def test_evidence_import_cli_reads_only_the_schema_size_limit(tmp_path, monkeypatch):
    oversized = tmp_path / "oversized-record.json"
    oversized.write_bytes(b" " * 9)
    monkeypatch.setattr(evidence_import_cli, "MAX_RECORD_BYTES", 8)

    def unbounded_read_must_not_be_used(_path):
        raise AssertionError("read_bytes would load the entire source before validation")

    monkeypatch.setattr(Path, "read_bytes", unbounded_read_must_not_be_used)
    with pytest.raises(EvidenceRecordError, match="4 MiB import limit"):
        evidence_import_cli.read_record_bytes(oversized)


def test_evidence_import_cli_rejects_symlinked_record_input(tmp_path):
    linked = tmp_path / "record.json"
    outside = tmp_path / "outside.json"
    outside.write_bytes(b'{"private":"content"}')
    linked.symlink_to(outside)

    with pytest.raises(EvidenceRecordError, match="cannot be read safely"):
        evidence_import_cli.read_record_bytes(linked)
    assert outside.read_bytes() == b'{"private":"content"}'


def test_v1_import_preserves_exact_bytes_and_emits_unverified_status_when_source_is_remote(tmp_path):
    source_bytes = EXPORTED_RECORD.read_bytes()
    digest = hashlib.sha256(source_bytes).hexdigest()
    receipt = import_evidence_record(
        source_bytes,
        expected_sha256=digest,
        repository_root=tmp_path,
        schema_path=SCHEMA,
    )
    stored = tmp_path / receipt["record_reference"]
    assert stored.read_bytes() == source_bytes
    assert receipt["record_sha256"] == digest
    assert receipt["source_check"]["status"] == "remote_not_rehashed"
    assert receipt["review"] == {
        "claims_allowed": False,
        "review_status": "draft_awaiting_meaning_review",
    }
    repeated = import_evidence_record(
        source_bytes,
        expected_sha256=digest,
        repository_root=tmp_path,
        schema_path=SCHEMA,
    )
    assert repeated["imported_at"] == receipt["imported_at"]


def test_v1_import_rejects_content_addressed_symlink_destination(tmp_path):
    from evidence_record_store import _atomic_create

    destination = tmp_path / "data/evidence/federated-imports/aa/sha256-record.json"
    destination.parent.mkdir(parents=True)
    outside = tmp_path / "outside.json"
    outside.write_bytes(b"preserve")
    destination.symlink_to(outside)

    with pytest.raises(EvidenceRecordError, match="unsafe or unreadable"):
        _atomic_create(destination, b"new evidence")
    assert outside.read_bytes() == b"preserve"


def test_v1_import_rejects_symlinked_existing_receipt(tmp_path):
    source_bytes = EXPORTED_RECORD.read_bytes()
    digest = hashlib.sha256(source_bytes).hexdigest()
    receipt = import_evidence_record(
        source_bytes, expected_sha256=digest, repository_root=tmp_path, schema_path=SCHEMA,
    )
    receipt_path = tmp_path / receipt["receipt_reference"]
    outside = tmp_path / "outside-receipt.json"
    outside.write_text("{}", encoding="utf-8")
    receipt_path.unlink()
    receipt_path.symlink_to(outside)

    with pytest.raises(EvidenceRecordError, match="unsafe or unreadable"):
        import_evidence_record(
            source_bytes, expected_sha256=digest, repository_root=tmp_path, schema_path=SCHEMA,
        )
    assert outside.read_text(encoding="utf-8") == "{}"


def test_existing_evidence_import_receipt_rejects_duplicate_properties(tmp_path):
    source_bytes = EXPORTED_RECORD.read_bytes()
    digest = hashlib.sha256(source_bytes).hexdigest()
    receipt = import_evidence_record(
        source_bytes, expected_sha256=digest, repository_root=tmp_path, schema_path=SCHEMA,
    )
    receipt_path = tmp_path / receipt["receipt_reference"]
    content = receipt_path.read_text(encoding="utf-8")
    receipt_path.write_text(content.replace(
        '"status": "validated"\n}',
        '"status": "rejected",\n  "status": "validated"\n}',
    ), encoding="utf-8")

    with pytest.raises(EvidenceRecordError, match="receipt is unreadable"):
        import_evidence_record(
            source_bytes, expected_sha256=digest, repository_root=tmp_path, schema_path=SCHEMA,
        )


def test_unknown_schema_version_rejected_before_schema_coercion():
    record = json.loads(EXPORTED_RECORD.read_bytes())
    record["schema_version"] = "aetherstack.evidence/2.0"
    with pytest.raises(EvidenceRecordError, match="unsupported schema_version"):
        validate_evidence_record(json.dumps(record).encode(), schema_path=SCHEMA)


def test_duplicate_json_properties_are_rejected():
    raw = b'{"schema_version":"aetherstack.evidence/1.0","schema_version":"aetherstack.evidence/1.0"}'
    with pytest.raises(EvidenceRecordError, match="duplicate JSON property"):
        validate_evidence_record(raw, schema_path=SCHEMA)


def test_unknown_fields_and_invalid_draft_permission_are_rejected():
    record = json.loads(EXPORTED_RECORD.read_bytes())
    record["unrecognized"] = "must not be silently discarded"
    with pytest.raises(EvidenceRecordError, match="fails pinned schema"):
        validate_evidence_record(json.dumps(record).encode(), schema_path=SCHEMA)

    record.pop("unrecognized")
    record["review"]["claims_allowed"] = True
    with pytest.raises(EvidenceRecordError, match="fails pinned schema"):
        validate_evidence_record(json.dumps(record).encode(), schema_path=SCHEMA)


def test_source_hash_mismatch_blocks_import(tmp_path):
    record = json.loads(EXPORTED_RECORD.read_bytes())
    record["source"]["sha256"] = "0" * 64
    record_bytes = json.dumps(record).encode()
    with pytest.raises(EvidenceRecordError, match="hash_mismatch"):
        import_evidence_record(
            record_bytes,
            expected_sha256=hashlib.sha256(record_bytes).hexdigest(),
            repository_root=ROOT,
            schema_path=SCHEMA,
        )


def test_local_pinned_source_hash_is_reverified_without_network():
    record = json.loads(EXPORTED_RECORD.read_bytes())
    result = _verify_local_github_source(record, ROOT)
    assert result["status"] == "verified"
    assert result["sha256"] == record["source"]["sha256"]


def test_imported_github_inventory_reconciles_direct_references_and_orphans(tmp_path):
    source_uri = f"https://github.com/acme/research/blob/{'0123456789abcdef0123456789abcdef01234567'}/source.md"
    content = b"pinned source bytes"
    digest = hashlib.sha256(content).hexdigest()
    shard = tmp_path / "data/evidence/imported-github" / digest[:2]
    shard.mkdir(parents=True)
    relative = f"data/evidence/imported-github/{digest[:2]}/sha256-{digest}.blob"
    (shard / f"sha256-{digest}.blob").write_bytes(content)
    (shard / f"sha256-{digest}.provenance.json").write_text(json.dumps({
        "schema": "aetherstack.github-evidence-import/1",
        "status": "content_hash_verified",
        "source_uri": source_uri,
        "repository": "acme/research",
        "commit": "0123456789abcdef0123456789abcdef01234567",
        "source_path": "source.md",
        "sha256": digest,
        "local_reference": relative,
    }))
    orphan_content = b"staged but not cited"
    orphan_digest = hashlib.sha256(orphan_content).hexdigest()
    orphan_shard = tmp_path / "data/evidence/imported-github" / orphan_digest[:2]
    orphan_shard.mkdir()
    (orphan_shard / f"sha256-{orphan_digest}.blob").write_bytes(orphan_content)
    (orphan_shard / f"sha256-{orphan_digest}.provenance.json").write_text(json.dumps({
        "schema": "aetherstack.github-evidence-import/1",
        "status": "content_hash_verified",
        "source_uri": source_uri,
        "repository": "acme/research",
        "commit": "0123456789abcdef0123456789abcdef01234567",
        "source_path": "source.md",
        "sha256": orphan_digest,
        "local_reference": f"data/evidence/imported-github/{orphan_digest[:2]}/sha256-{orphan_digest}.blob",
    }))

    report = _inventory_imported_github_evidence(
        tmp_path, referenced_sources={(source_uri, digest)},
    )

    by_digest = {item["sha256"]: item for item in report["artifacts"]}
    assert by_digest[digest]["status"] == "verified_direct_reference"
    assert by_digest[orphan_digest]["status"] == "unreferenced_by_federated_record"
    assert report["summary"] == {
        "artifact_count": 2,
        "directly_referenced_count": 1,
        "unreferenced_count": 1,
        "invalid_count": 0,
        "unsafe_entry_count": 0,
    }
    assert source_uri not in json.dumps(report)


def test_imported_github_inventory_rejects_symlinked_blob_without_reading_target(tmp_path):
    source_uri = f"https://github.com/acme/research/blob/{'0123456789abcdef0123456789abcdef01234567'}/source.md"
    content = b"pinned source bytes"
    digest = hashlib.sha256(content).hexdigest()
    shard = tmp_path / "data/evidence/imported-github" / digest[:2]
    shard.mkdir(parents=True)
    outside = tmp_path / "outside.blob"
    outside.write_bytes(content)
    (shard / f"sha256-{digest}.blob").symlink_to(outside)
    (shard / f"sha256-{digest}.provenance.json").write_text(json.dumps({
        "schema": "aetherstack.github-evidence-import/1",
        "status": "content_hash_verified",
        "source_uri": source_uri,
        "repository": "acme/research",
        "commit": "0123456789abcdef0123456789abcdef01234567",
        "source_path": "source.md",
        "sha256": digest,
        "local_reference": f"data/evidence/imported-github/{digest[:2]}/sha256-{digest}.blob",
    }))

    report = _inventory_imported_github_evidence(tmp_path, referenced_sources={(source_uri, digest)})

    assert report["summary"]["invalid_count"] == 1
    assert report["artifacts"][0]["status"] == "invalid_artifact"
    assert "blob_sha256" not in report["artifacts"][0]
    assert outside.read_bytes() == content


def test_importer_reverifies_pinned_companion_source_from_local_stage():
    record_bytes = DEEPMIND_RECORD.read_bytes()
    receipt = import_evidence_record(
        record_bytes,
        expected_sha256=hashlib.sha256(record_bytes).hexdigest(),
        repository_root=ROOT,
        schema_path=SCHEMA,
    )
    assert receipt["source_check"]["status"] == "verified"
    assert receipt["source_check"]["verification_path"].startswith("data/evidence/imported-github/")


def test_imported_github_rehash_pins_tree_across_namespace_swap(tmp_path, monkeypatch):
    record = json.loads(DEEPMIND_RECORD.read_bytes())
    evidence_root = tmp_path / "data/evidence/imported-github"
    shard = evidence_root / "b6"
    shard.mkdir(parents=True)
    for suffix in (".blob", ".provenance.json"):
        source = ROOT / "data/evidence/imported-github/b6" / (
            "sha256-b67a37d686fc609e7b348005a382e7a22f3d97e3ac135282f7b6272c13baa92b" + suffix
        )
        (shard / source.name).write_bytes(source.read_bytes())
    outside = tmp_path / "outside"
    outside.mkdir()
    saved = tmp_path / "data/evidence/imported-github-saved"
    real_open_directory = evidence_record_store_module.open_private_directory
    swapped = False

    def swap_after_open(path, **kwargs):
        nonlocal swapped
        descriptor = real_open_directory(path, **kwargs)
        if Path(path) == evidence_root and not swapped:
            swapped = True
            evidence_root.rename(saved)
            evidence_root.symlink_to(outside, target_is_directory=True)
        return descriptor

    monkeypatch.setattr(evidence_record_store_module, "open_private_directory", swap_after_open)
    result = _verify_local_github_source(record, tmp_path)

    assert result["status"] == "verified"
    assert result["sha256"] == record["source"]["sha256"]
    assert list(outside.iterdir()) == []


def test_importer_rejects_unsafe_pinned_github_receipt_path(tmp_path):
    record_bytes = DEEPMIND_RECORD.read_bytes()
    record = json.loads(record_bytes)
    pinned = parse_pinned_github_source(record["source"]["uri"])
    evidence_root = tmp_path / "data/evidence/imported-github/aa"
    evidence_root.mkdir(parents=True)
    (evidence_root / "unsafe.provenance.json").write_text(json.dumps({
        "schema": "aetherstack.github-evidence-import/1",
        "status": "content_hash_verified",
        "source_uri": pinned.source_uri,
        "repository": pinned.repository,
        "commit": pinned.commit,
        "source_path": pinned.source_path,
        "sha256": record["source"]["sha256"],
        "local_reference": "data/evidence/imported-github/../../outside.blob",
    }))
    with pytest.raises(EvidenceRecordError, match="source verification failed: unsafe_import_path"):
        import_evidence_record(
            record_bytes,
            expected_sha256=hashlib.sha256(record_bytes).hexdigest(),
            repository_root=tmp_path,
            schema_path=SCHEMA,
        )


def test_importer_reverifies_mlsys_cited_bytes_and_keeps_selected_scope():
    record_bytes = MLSYS_RECORD.read_bytes()
    receipt = import_evidence_record(
        record_bytes,
        expected_sha256=hashlib.sha256(record_bytes).hexdigest(),
        repository_root=ROOT,
        schema_path=SCHEMA,
    )
    assert receipt["source_check"]["status"] == "verified"
    record = json.loads(record_bytes)
    assert record["source"]["inspection_scope"] == "selected_sections_read"
    assert receipt["review"]["claims_allowed"] is False


def _comparable_record(record_id: str, *, workload: str = "repair-py311") -> dict:
    record = json.loads(EXPORTED_RECORD.read_bytes())
    record["record_id"] = record_id
    record["classification"]["evidence_class"] = "measured"
    record["claim"]["metrics"] = [{
        "name": "cost per accepted on-time patch",
        "unit": "USD/patch",
        "reference": "operator incumbent",
        "candidate": "serving policy",
        "relative_difference": -0.12,
    }]
    record["evaluation"] = {
        "workload": workload,
        "population": {"submitted": 24, "qualified": 20, "description": "same frozen task cohort"},
        "acceptance_rule": "automated suite passes and blind human review accepts",
        "deadline": {"value": 60, "unit": "seconds"},
        "cost_attribution": "provider invoice plus attributable GPU and operator time",
        "protocol_uri": "https://example.invalid/protocol/v1",
    }
    record["decision"]["rule"] = "advance only if reduction >= 10% and interval lower bound > 0"
    record["review"] = {"review_status": "accepted", "claims_allowed": True}
    return record


def test_comparison_flags_workload_mismatches_and_never_ranks_them():
    left = _comparable_record("record:left")
    right = _comparable_record("record:right", workload="repair-rust-nightly")
    result = compare_evidence_records(left, right)
    assert result["dimensions_compatible"] is False
    assert result["eligible_for_decision_review"] is False
    assert "evaluation.workload" in result["mismatches"]


def test_signal_and_deepmind_drafts_remain_noncomparable_without_metrics():
    left = json.loads(EXPORTED_RECORD.read_bytes())
    right = json.loads(DEEPMIND_RECORD.read_bytes())
    result = compare_evidence_records(left, right)
    assert result["dimensions_compatible"] is False
    assert result["eligible_for_decision_review"] is False
    assert "claim.metrics (no evaluable metrics)" in result["mismatches"]


def test_saved_cross_producer_comparison_report_preserves_mismatches_and_source_checks():
    report_path = ROOT / "data/exports/federated-evidence/signaldesk-vs-deepmind-comparability.json"
    report = json.loads(report_path.read_text())
    assert report["dimensions_compatible"] is False
    assert report["eligible_for_decision_review"] is False
    assert "evaluation.workload" in report["mismatches"]
    assert "claim.metrics (no evaluable metrics)" in report["mismatches"]
    assert [check["status"] for check in report["source_checks"]] == ["verified", "verified"]


def test_consolidated_report_covers_four_producer_paths_without_claim_promotion():
    report = build_federated_report(
        repository_root=ROOT,
        records_dir=ROOT / "data/exports/federated-evidence",
        schema_path=SCHEMA,
    )
    assert report["summary"] == {
        "record_count": 4,
        "validated_count": 4,
        "invalid_count": 0,
        "source_verified_count": 4,
        "imported_count": 4,
        "draft_count": 4,
        "claims_allowed_true_count": 0,
        "comparison_count": 6,
        "non_comparable_count": 6,
        "decision_review_eligible_count": 0,
        "imported_github_artifact_count": 5,
        "imported_github_directly_referenced_count": 2,
        "imported_github_adapter_linked_count": 3,
        "imported_github_unreferenced_count": 0,
        "imported_github_invalid_count": 0,
        "imported_github_unsafe_entry_count": 0,
        "adapter_lineage_verified_count": 4,
        "adapter_lineage_invalid_count": 0,
    }
    assert report["imported_github_reconciliation"]["summary"]["artifact_count"] == 5
    assert all(row["adapter_lineage_status"] == "verified" for row in report["records"])
    assert len(report["input_manifest"]["adapter_receipts"]) == 4
    mlsys = next(row for row in report["records"] if row["record_id"].startswith("mlsys-2026-systems"))
    mlsys_record = json.loads(MLSYS_RECORD.read_bytes())
    assert mlsys_record["source"]["inspection_scope"] == "selected_sections_read"
    assert mlsys["source_check"]["status"] == "verified"
    assert all(row["import_source_check"]["status"] == "verified" for row in report["records"])
    assert all(row["import_source_check"]["sha256"] == row["source_sha256"] for row in report["records"])


@pytest.mark.parametrize("record_name", [
    "berkeley-moe-latent-kv-mml.json",
    "google-deepmind-roofline-mml.json",
    "mlsys-moe-serving-tax-mml.json",
    "signaldesk-inference-aware-test-time-scaling.json",
])
def test_adapter_lineage_fails_closed_when_any_bound_component_changes(tmp_path, record_name):
    record_path = ROOT / "data/exports/federated-evidence" / record_name
    lineage_path = record_path.with_suffix(".adapter-provenance.json")
    record_bytes = record_path.read_bytes()
    record = json.loads(record_bytes)
    lineage = json.loads(lineage_path.read_bytes())
    record_sha256 = hashlib.sha256(record_bytes).hexdigest()

    def stage(case_name):
        case_root = tmp_path / case_name
        for source in lineage["adapter_sources"]:
            target = case_root / source["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes((ROOT / source["path"]).read_bytes())
        for item in lineage["inputs"]:
            keys = ["reference"] + (["receipt_reference"] if item.get("receipt_reference") else [])
            for key in keys:
                target = case_root / item[key]
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes((ROOT / item[key]).read_bytes())
        return case_root

    def verify(case_root, candidate_lineage=lineage, candidate_record=record, candidate_hash=record_sha256):
        inventory = _inventory_imported_github_evidence(case_root, referenced_sources=set())
        by_digest = {item["sha256"]: item for item in inventory["artifacts"] if "sha256" in item}
        return _verify_adapter_lineage(
            candidate_lineage,
            record=candidate_record,
            record_sha256=candidate_hash,
            repository_root=case_root,
            inventory_by_digest=by_digest,
        )

    baseline = stage("baseline")
    links = verify(baseline)
    assert links == {
        (item["sha256"], item["receipt_sha256"])
        for item in lineage["inputs"] if item.get("kind") == "imported_github"
    }

    changed_record = json.loads(json.dumps(record))
    changed_record["claim"]["statement"] += " changed"
    changed_record_hash = hashlib.sha256(
        json.dumps(changed_record, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    assert verify(baseline, candidate_record=changed_record, candidate_hash=changed_record_hash) is None

    for index, source in enumerate(lineage["adapter_sources"]):
        changed_adapter = stage(f"changed-adapter-{index}")
        adapter_file = changed_adapter / source["path"]
        adapter_file.write_bytes(adapter_file.read_bytes() + b"\n# changed")
        assert verify(changed_adapter) is None

    for index, item in enumerate(lineage["inputs"]):
        changed_input = stage(f"changed-input-{index}")
        input_path = changed_input / item["reference"]
        input_path.write_bytes(input_path.read_bytes() + b" changed")
        assert verify(changed_input) is None
        if item.get("receipt_reference"):
            changed_receipt = stage(f"changed-receipt-{index}")
            import_receipt_path = changed_receipt / item["receipt_reference"]
            import_receipt = json.loads(import_receipt_path.read_bytes())
            import_receipt["source_path"] = "changed.md"
            import_receipt_path.write_text(json.dumps(import_receipt), encoding="utf-8")
            assert verify(changed_receipt) is None

    changed_sidecar = json.loads(json.dumps(lineage))
    if "receipt_sha256" in changed_sidecar["inputs"][0]:
        changed_sidecar["inputs"][0]["receipt_sha256"] = "0" * 64
    else:
        changed_sidecar["inputs"][0]["sha256"] = "0" * 64
    assert verify(baseline, candidate_lineage=changed_sidecar) is None


@pytest.mark.parametrize(("record_name", "linked_input_sha256"), [
    ("berkeley-moe-latent-kv-mml.json", None),
    ("google-deepmind-roofline-mml.json", "1c37ead0a21d11913d2bbb964bec7a6c1d19f85fe698b6cdcbb41a4c1604a15f"),
    ("mlsys-moe-serving-tax-mml.json", "27b3e1e60ceae0f448fd9853892774537ce9046915fa3b97dd9657d2aa9a449f"),
    ("signaldesk-inference-aware-test-time-scaling.json", "a31f14f40f708fbd2bb3c7a8bd4e67dddab227d39197f68733a7e0a316826954"),
])
def test_report_removes_adapter_link_when_record_bound_sidecar_is_stale(record_name, linked_input_sha256):
    source_record = ROOT / "data/exports/federated-evidence" / record_name
    source_lineage = source_record.with_suffix(".adapter-provenance.json")
    records_dir = ROOT / "data/exports/federated-evidence" / f"lineage-stale-{uuid.uuid4()}"
    records_dir.mkdir()
    record_path = records_dir / source_record.name
    lineage_path = records_dir / source_lineage.name
    record_path.write_bytes(source_record.read_bytes())
    lineage_bytes = source_lineage.read_bytes()
    lineage_path.write_bytes(lineage_bytes)
    try:
        verified = build_federated_report(
            repository_root=ROOT, records_dir=records_dir, schema_path=SCHEMA,
        )
        assert verified["records"][0]["adapter_lineage_status"] == "verified"
        expected_adapter_links = 1 if linked_input_sha256 else 0
        assert verified["summary"]["imported_github_adapter_linked_count"] == expected_adapter_links

        stale = json.loads(lineage_bytes)
        stale["record_sha256"] = "0" * 64
        lineage_path.write_text(json.dumps(stale), encoding="utf-8")
        report = build_federated_report(
            repository_root=ROOT, records_dir=records_dir, schema_path=SCHEMA,
        )
    finally:
        record_path.unlink(missing_ok=True)
        lineage_path.unlink(missing_ok=True)
        records_dir.rmdir()

    assert report["records"][0]["adapter_lineage_status"] == "invalid_lineage_receipt"
    assert report["summary"]["adapter_lineage_invalid_count"] == 1
    assert report["summary"]["imported_github_adapter_linked_count"] == expected_adapter_links - (1 if linked_input_sha256 else 0)
    if linked_input_sha256:
        artifact = next(
            item for item in report["imported_github_reconciliation"]["artifacts"]
            if item.get("sha256") == linked_input_sha256
        )
        assert artifact["status"] == "unreferenced_by_federated_record"
    assert report["summary"]["claims_allowed_true_count"] == 0
    assert report["summary"]["decision_review_eligible_count"] == 0
    readiness = inspect_protocol(ROOT / "vision/MATCHED-OPERATOR-TRIAL-PROTOCOL.md")
    assert readiness["data_rights_verified"] is False
    assert readiness["held_out_execution_authorized"] is False


def test_fresh_imported_mml_cli_output_imports_and_reconciles_end_to_end():
    source_record = ROOT / "data/exports/federated-evidence/google-deepmind-roofline-mml.json"
    packet_reference = Path(
        "data/evidence/imported-github/1c/sha256-1c37ead0a21d11913d2bbb964bec7a6c1d19f85fe698b6cdcbb41a4c1604a15f.blob"
    )
    cited_reference = Path(
        "data/evidence/imported-github/b6/sha256-b67a37d686fc609e7b348005a382e7a22f3d97e3ac135282f7b6272c13baa92b.blob"
    )
    packet_hash = json.loads(packet_reference.with_suffix(".provenance.json").read_bytes())["sha256"]
    cited_hash = json.loads(cited_reference.with_suffix(".provenance.json").read_bytes())["sha256"]

    records_dir = ROOT / "data/exports/federated-evidence" / f"fresh-mml-cli-{uuid.uuid4()}"
    records_dir.mkdir()
    output_path = records_dir / source_record.name
    lineage_path = output_path.with_suffix(".adapter-provenance.json")
    try:
        adapted = subprocess.run(
            [
                sys.executable,
                str(ROOT / "scripts/adapt_imported_mml.py"),
                packet_reference.as_posix(),
                cited_reference.as_posix(),
                "--packet-sha256", packet_hash,
                "--source-sha256", cited_hash,
                "--output", str(output_path),
            ],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        assert adapted.returncode == 0, adapted.stderr
        generated_record = output_path.read_bytes()
        generated_hash = hashlib.sha256(generated_record).hexdigest()
        assert generated_hash == hashlib.sha256(source_record.read_bytes()).hexdigest()
        assert lineage_path.is_file()

        imported = import_evidence_record(
            generated_record,
            expected_sha256=generated_hash,
            repository_root=ROOT,
            schema_path=SCHEMA,
        )
        assert imported["record_sha256"] == generated_hash

        report = build_federated_report(
            repository_root=ROOT,
            records_dir=records_dir,
            schema_path=SCHEMA,
        )
    finally:
        output_path.unlink(missing_ok=True)
        lineage_path.unlink(missing_ok=True)
        records_dir.rmdir()

    row = report["records"][0]
    assert row["import_status"] == "validated"
    assert row["adapter_lineage_status"] == "verified"
    assert report["summary"]["imported_github_adapter_linked_count"] == 1
    assert report["summary"]["claims_allowed_true_count"] == 0
    assert report["summary"]["decision_review_eligible_count"] == 0
    readiness = inspect_protocol(ROOT / "vision/MATCHED-OPERATOR-TRIAL-PROTOCOL.md")
    assert readiness["data_rights_verified"] is False
    assert readiness["held_out_execution_authorized"] is False


def test_fresh_berkeley_mml_cli_output_imports_and_reconciles_end_to_end():
    source_record = ROOT / "data/exports/federated-evidence/berkeley-moe-latent-kv-mml.json"
    records_dir = ROOT / "data/exports/federated-evidence" / f"fresh-berkeley-cli-{uuid.uuid4()}"
    records_dir.mkdir()
    output_path = records_dir / source_record.name
    lineage_path = output_path.with_suffix(".adapter-provenance.json")
    source_uri = json.loads(source_record.read_bytes())["source"]["uri"]
    source_revision = source_uri.split("/blob/", 1)[1].split("/", 1)[0]
    try:
        adapted = subprocess.run(
            [
                sys.executable, str(ROOT / "scripts/adapt_berkeley_mml.py"),
                "mml/moe-latent-kv-and-sparse-long-context.json",
                "--revision", source_revision,
                "--output", str(output_path),
            ],
            cwd=ROOT, capture_output=True, text=True, check=False,
        )
        assert adapted.returncode == 0, adapted.stderr
        generated_record = output_path.read_bytes()
        generated_hash = hashlib.sha256(generated_record).hexdigest()
        assert generated_hash == hashlib.sha256(source_record.read_bytes()).hexdigest()
        assert lineage_path.is_file()
        imported = import_evidence_record(
            generated_record, expected_sha256=generated_hash,
            repository_root=ROOT, schema_path=SCHEMA,
        )
        assert imported["record_sha256"] == generated_hash
        report = build_federated_report(
            repository_root=ROOT, records_dir=output_path.parent,
            schema_path=SCHEMA,
        )
    finally:
        output_path.unlink(missing_ok=True)
        lineage_path.unlink(missing_ok=True)
        records_dir.rmdir()

    row = next(row for row in report["records"] if row.get("record_sha256") == generated_hash)
    assert row["import_status"] == "validated"
    assert row["adapter_lineage_status"] == "verified"
    assert report["summary"]["claims_allowed_true_count"] == 0
    assert report["summary"]["decision_review_eligible_count"] == 0
    readiness = inspect_protocol(ROOT / "vision/MATCHED-OPERATOR-TRIAL-PROTOCOL.md")
    assert readiness["data_rights_verified"] is False
    assert readiness["held_out_execution_authorized"] is False


def test_fresh_signaldesk_cli_output_imports_and_reconciles_end_to_end():
    source_record = ROOT / "data/exports/federated-evidence/signaldesk-inference-aware-test-time-scaling.json"
    ledger = Path(
        "data/evidence/imported-github/a3/sha256-a31f14f40f708fbd2bb3c7a8bd4e67dddab227d39197f68733a7e0a316826954.blob"
    )
    ledger_hash = json.loads(ledger.with_suffix(".provenance.json").read_bytes())["sha256"]
    records_dir = ROOT / "data/exports/federated-evidence" / f"fresh-signaldesk-cli-{uuid.uuid4()}"
    records_dir.mkdir()
    output_path = records_dir / source_record.name
    lineage_path = output_path.with_suffix(".adapter-provenance.json")
    source_uri = json.loads(source_record.read_bytes())["source"]["uri"]
    source_revision = source_uri.split("/blob/", 1)[1].split("/", 1)[0]
    try:
        adapted = subprocess.run(
            [
                sys.executable, str(ROOT / "scripts/adapt_signaldesk_signal.py"),
                ledger.as_posix(), "sig:inference-aware-and-test-time-scaling-laws:001",
                "--ledger-sha256", ledger_hash,
                "--source-revision", source_revision,
                "--output", str(output_path),
            ],
            cwd=ROOT, capture_output=True, text=True, check=False,
        )
        assert adapted.returncode == 0, adapted.stderr
        generated_record = output_path.read_bytes()
        generated_hash = hashlib.sha256(generated_record).hexdigest()
        assert generated_hash == hashlib.sha256(source_record.read_bytes()).hexdigest()
        assert lineage_path.is_file()
        imported = import_evidence_record(
            generated_record, expected_sha256=generated_hash,
            repository_root=ROOT, schema_path=SCHEMA,
        )
        assert imported["record_sha256"] == generated_hash
        report = build_federated_report(
            repository_root=ROOT, records_dir=output_path.parent,
            schema_path=SCHEMA,
        )
    finally:
        output_path.unlink(missing_ok=True)
        lineage_path.unlink(missing_ok=True)
        records_dir.rmdir()

    row = next(row for row in report["records"] if row.get("record_sha256") == generated_hash)
    assert row["import_status"] == "validated"
    assert row["adapter_lineage_status"] == "verified"
    assert report["summary"]["claims_allowed_true_count"] == 0
    assert report["summary"]["decision_review_eligible_count"] == 0
    readiness = inspect_protocol(ROOT / "vision/MATCHED-OPERATOR-TRIAL-PROTOCOL.md")
    assert readiness["data_rights_verified"] is False
    assert readiness["held_out_execution_authorized"] is False


def test_report_marks_missing_adapter_sidecar_and_removes_linked_artifact_credit():
    source_record = ROOT / "data/exports/federated-evidence/signaldesk-inference-aware-test-time-scaling.json"
    records_dir = ROOT / "data/exports/federated-evidence" / f"lineage-missing-{uuid.uuid4()}"
    records_dir.mkdir()
    record_path = records_dir / source_record.name
    record_path.write_bytes(source_record.read_bytes())
    try:
        report = build_federated_report(
            repository_root=ROOT, records_dir=records_dir, schema_path=SCHEMA,
        )
    finally:
        record_path.unlink(missing_ok=True)
        records_dir.rmdir()

    row = next(row for row in report["records"] if row.get("path", row.get("file", "")).endswith(source_record.name))
    assert row["adapter_lineage_status"] == "missing"
    assert report["summary"]["adapter_lineage_verified_count"] == 0
    assert report["summary"]["imported_github_adapter_linked_count"] == 0
    artifact = next(
        item for item in report["imported_github_reconciliation"]["artifacts"]
        if item.get("sha256") == "a31f14f40f708fbd2bb3c7a8bd4e67dddab227d39197f68733a7e0a316826954"
    )
    assert artifact["status"] == "unreferenced_by_federated_record"
    assert report["summary"]["claims_allowed_true_count"] == 0
    assert report["summary"]["decision_review_eligible_count"] == 0
    readiness = inspect_protocol(ROOT / "vision/MATCHED-OPERATOR-TRIAL-PROTOCOL.md")
    assert readiness["data_rights_verified"] is False
    assert readiness["held_out_execution_authorized"] is False


@pytest.mark.parametrize("producer", ["berkeley", "imported_mml", "signaldesk"])
@pytest.mark.parametrize("failure_stage", ["lineage", "record"])
def test_adapter_cli_publication_failure_never_creates_a_report_eligible_record(tmp_path, producer, failure_stage):
    records_dir = ROOT / "data/exports/federated-evidence" / f"cli-publication-{uuid.uuid4()}"
    records_dir.mkdir()
    output_path = records_dir / "generated.json"
    lineage_path = output_path.with_suffix(".adapter-provenance.json")
    external_path = tmp_path / "external.json"
    external_path.write_bytes(b"preserve this target")
    if failure_stage == "lineage":
        lineage_path.symlink_to(external_path)
    else:
        output_path.symlink_to(external_path)

    if producer == "berkeley":
        command = [
            sys.executable, str(ROOT / "scripts/adapt_berkeley_mml.py"),
            "mml/moe-latent-kv-and-sparse-long-context.json",
            "--revision", "8bb71b215fb0c9e1fdfda8db7b6b3941bd87a18d",
            "--output", str(output_path),
        ]
    elif producer == "imported_mml":
        packet = Path("data/evidence/imported-github/1c/sha256-1c37ead0a21d11913d2bbb964bec7a6c1d19f85fe698b6cdcbb41a4c1604a15f.blob")
        cited = Path("data/evidence/imported-github/b6/sha256-b67a37d686fc609e7b348005a382e7a22f3d97e3ac135282f7b6272c13baa92b.blob")
        packet_hash = json.loads(packet.with_suffix(".provenance.json").read_bytes())["sha256"]
        cited_hash = json.loads(cited.with_suffix(".provenance.json").read_bytes())["sha256"]
        command = [
            sys.executable, str(ROOT / "scripts/adapt_imported_mml.py"),
            packet.as_posix(), cited.as_posix(),
            "--packet-sha256", packet_hash, "--source-sha256", cited_hash,
            "--output", str(output_path),
        ]
    else:
        ledger = Path("data/evidence/imported-github/a3/sha256-a31f14f40f708fbd2bb3c7a8bd4e67dddab227d39197f68733a7e0a316826954.blob")
        ledger_hash = json.loads(ledger.with_suffix(".provenance.json").read_bytes())["sha256"]
        command = [
            sys.executable, str(ROOT / "scripts/adapt_signaldesk_signal.py"),
            ledger.as_posix(), "sig:inference-aware-and-test-time-scaling-laws:001",
            "--ledger-sha256", ledger_hash,
            "--source-revision", "8bb71b215fb0c9e1fdfda8db7b6b3941bd87a18d",
            "--output", str(output_path),
        ]

    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=False)
    try:
        assert result.returncode == 2, result.stderr
        assert external_path.read_bytes() == b"preserve this target"
        report = build_federated_report(
            repository_root=ROOT, records_dir=records_dir, schema_path=SCHEMA,
        )
        assert report["summary"]["claims_allowed_true_count"] == 0
        assert report["summary"]["decision_review_eligible_count"] == 0
        if failure_stage == "lineage":
            assert "lineage output failed" in result.stderr
            assert not output_path.exists()
            assert lineage_path.is_symlink()
            assert report["summary"]["record_count"] == 0
        else:
            assert "output failed" in result.stderr
            assert output_path.is_symlink()
            assert lineage_path.is_file()
            assert report["summary"]["invalid_count"] == 1
            assert report["summary"]["adapter_lineage_verified_count"] == 0
    finally:
        output_path.unlink(missing_ok=True)
        lineage_path.unlink(missing_ok=True)
        records_dir.rmdir()


def test_malformed_adapter_sidecar_fails_closed_and_recovers_after_receipt_restore():
    source_record = ROOT / "data/exports/federated-evidence/signaldesk-inference-aware-test-time-scaling.json"
    source_lineage = source_record.with_suffix(".adapter-provenance.json")
    records_dir = ROOT / "data/exports/federated-evidence" / f"lineage-recovery-{uuid.uuid4()}"
    records_dir.mkdir()
    record_path = records_dir / source_record.name
    lineage_path = record_path.with_suffix(".adapter-provenance.json")
    record_path.write_bytes(source_record.read_bytes())
    valid_record = source_record.read_bytes()
    valid_lineage = source_lineage.read_bytes()
    try:
        record_path.write_bytes(b'{"schema_version":"aetherstack.evidence-record/1",')
        malformed_record_report = build_federated_report(
            repository_root=ROOT, records_dir=records_dir, schema_path=SCHEMA,
        )
        record_path.write_bytes(valid_record)
        lineage_path.write_bytes(b'{"schema":"aetherstack.evidence-adapter-lineage/1",')
        invalid_report = build_federated_report(
            repository_root=ROOT, records_dir=records_dir, schema_path=SCHEMA,
        )
        lineage_path.write_bytes(valid_lineage)
        recovered_report = build_federated_report(
            repository_root=ROOT, records_dir=records_dir, schema_path=SCHEMA,
        )
    finally:
        record_path.unlink(missing_ok=True)
        lineage_path.unlink(missing_ok=True)
        records_dir.rmdir()

    malformed_row = next(row for row in malformed_record_report["records"] if row.get("file", "").endswith(source_record.name))
    assert malformed_row["status"] == "invalid"
    assert malformed_record_report["summary"]["invalid_count"] == 1
    assert malformed_record_report["summary"]["claims_allowed_true_count"] == 0
    assert malformed_record_report["summary"]["decision_review_eligible_count"] == 0

    invalid_row = next(row for row in invalid_report["records"] if row.get("file", "").endswith(source_record.name))
    assert invalid_row["adapter_lineage_status"] == "invalid_lineage_receipt"
    assert invalid_report["summary"]["adapter_lineage_invalid_count"] == 1
    assert invalid_report["summary"]["imported_github_adapter_linked_count"] == 0
    invalid_artifact = next(
        item for item in invalid_report["imported_github_reconciliation"]["artifacts"]
        if item.get("sha256") == "a31f14f40f708fbd2bb3c7a8bd4e67dddab227d39197f68733a7e0a316826954"
    )
    assert invalid_artifact["status"] == "unreferenced_by_federated_record"
    assert invalid_report["summary"]["claims_allowed_true_count"] == 0
    assert invalid_report["summary"]["decision_review_eligible_count"] == 0

    recovered_row = next(row for row in recovered_report["records"] if row.get("file", "").endswith(source_record.name))
    assert recovered_row["adapter_lineage_status"] == "verified"
    assert recovered_report["summary"]["imported_github_adapter_linked_count"] == 1
    assert recovered_report["summary"]["claims_allowed_true_count"] == 0
    assert recovered_report["summary"]["decision_review_eligible_count"] == 0
    readiness = inspect_protocol(ROOT / "vision/MATCHED-OPERATOR-TRIAL-PROTOCOL.md")
    assert readiness["data_rights_verified"] is False
    assert readiness["held_out_execution_authorized"] is False


def test_consolidated_report_content_hash_is_stable_and_covers_input_manifest():
    reports = [
        build_federated_report(
            repository_root=ROOT,
            records_dir=ROOT / "data/exports/federated-evidence",
            schema_path=SCHEMA,
        )
        for _ in range(2)
    ]
    assert reports[0]["content_sha256"] == reports[1]["content_sha256"]
    assert reports[0]["generated_at"] != reports[1]["generated_at"]
    content = {key: value for key, value in reports[0].items() if key not in {"generated_at", "content_sha256"}}
    calculated = hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert reports[0]["content_sha256"] == calculated
    assert reports[0]["input_manifest"]["schema"]["sha256"] == hashlib.sha256(SCHEMA.read_bytes()).hexdigest()
    assert len(reports[0]["input_manifest"]["records"]) == 4
    assert len(reports[0]["input_manifest"]["builder_sources"]) == 9
    static = json.loads((ROOT / "app/frontend/public/static-data/evidence-federated-report.json").read_text())
    assert static["content_sha256"] == reports[0]["content_sha256"]
    assert verify_snapshot(
        ROOT / "app/frontend/public/static-data/evidence-federated-report.json", reports[0]
    ) == reports[0]["content_sha256"]


def test_static_snapshot_verifier_rejects_symlinked_snapshot(tmp_path):
    snapshot_path = tmp_path / "snapshot.json"
    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    snapshot_path.symlink_to(outside)

    with pytest.raises(EvidenceRecordError, match="unreadable or ambiguous"):
        verify_snapshot(snapshot_path, {})
    assert outside.read_text(encoding="utf-8") == "{}"


def test_static_snapshot_verifier_bounds_snapshot_reads(tmp_path, monkeypatch):
    snapshot_path = tmp_path / "snapshot.json"
    snapshot_path.write_bytes(b" " * 9)
    monkeypatch.setattr(snapshot_module, "MAX_FEDERATED_REPORT_BYTES", 8)

    with pytest.raises(EvidenceRecordError, match="unreadable or ambiguous"):
        verify_snapshot(snapshot_path, {})


def test_report_writer_replaces_regular_files_atomically_and_rejects_symlinks(tmp_path):
    output = tmp_path / "report.json"
    output.write_text("old", encoding="utf-8")
    report_builder_module._write_report_atomically(output, b'{"fresh":true}\n')
    assert output.read_bytes() == b'{"fresh":true}\n'
    assert output.stat().st_mode & 0o777 == 0o644

    outside = tmp_path / "outside.json"
    outside.write_text("preserve", encoding="utf-8")
    output.unlink()
    output.symlink_to(outside)
    with pytest.raises(ValueError, match="symlink or non-regular"):
        report_builder_module._write_report_atomically(output, b'{"changed":true}\n')
    assert outside.read_text(encoding="utf-8") == "preserve"


def test_consolidated_report_rejects_oversized_records_with_bounded_reads(monkeypatch):
    records_dir = ROOT / "data/exports/federated-evidence"
    oversized = records_dir / f"oversized-test-{uuid.uuid4()}.json"
    oversized.write_bytes(b" " * 17)
    monkeypatch.setattr(federated_report_module, "MAX_RECORD_BYTES", 16)
    original_read_bytes = Path.read_bytes

    def forbid_full_read(path):
        if path == oversized:
            raise AssertionError("report builder must bound evidence-file reads")
        return original_read_bytes(path)

    monkeypatch.setattr(Path, "read_bytes", forbid_full_read)
    try:
        report = build_federated_report(
            repository_root=ROOT,
            records_dir=records_dir,
            schema_path=SCHEMA,
        )
    finally:
        oversized.unlink(missing_ok=True)

    row = next(item for item in report["records"] if item["file"] == oversized.relative_to(ROOT).as_posix())
    assert row["status"] == "invalid"
    assert row["record_sha256"] is None
    assert "exceeds the 16-byte import limit" in row["error"]


def test_consolidated_report_rejects_record_count_overflow(monkeypatch):
    records_dir = ROOT / "data/exports/federated-evidence" / f"record-limit-{uuid.uuid4()}"
    records_dir.mkdir()
    try:
        for index in range(3):
            (records_dir / f"record-{index}.json").write_text("{}", encoding="utf-8")
        monkeypatch.setattr(federated_report_module, "MAX_FEDERATED_RECORDS", 2)
        with pytest.raises(EvidenceRecordError, match="2-record limit"):
            build_federated_report(
                repository_root=ROOT, records_dir=records_dir, schema_path=SCHEMA,
            )
    finally:
        for path in records_dir.iterdir():
            path.unlink()
        records_dir.rmdir()


def test_consolidated_report_rejects_aggregate_byte_overflow(monkeypatch):
    records_dir = ROOT / "data/exports/federated-evidence" / f"byte-limit-{uuid.uuid4()}"
    records_dir.mkdir()
    try:
        (records_dir / "record-a.json").write_bytes(b"1234567")
        (records_dir / "record-b.json").write_bytes(b"1234567")
        monkeypatch.setattr(federated_report_module, "MAX_FEDERATED_REPORT_BYTES", 10)
        with pytest.raises(EvidenceRecordError, match="10-byte aggregate limit"):
            build_federated_report(
                repository_root=ROOT, records_dir=records_dir, schema_path=SCHEMA,
            )
    finally:
        for path in records_dir.iterdir():
            path.unlink()
        records_dir.rmdir()


def test_consolidated_report_does_not_follow_record_symlinks():
    records_dir = ROOT / "data/exports/federated-evidence" / f"symlink-test-{uuid.uuid4()}"
    records_dir.mkdir()
    linked = records_dir / "linked-record.json"
    try:
        linked.symlink_to(EXPORTED_RECORD)
        report = build_federated_report(
            repository_root=ROOT, records_dir=records_dir, schema_path=SCHEMA,
        )
    finally:
        linked.unlink(missing_ok=True)
        records_dir.rmdir()
    assert report["records"] == [{
        "file": linked.relative_to(ROOT).as_posix(),
        "record_sha256": None,
        "status": "invalid",
        "error": "evidence record cannot be read safely",
    }]


def test_consolidated_report_keeps_scanned_directory_pinned_across_swap(tmp_path, monkeypatch):
    records_dir = ROOT / "data/exports/federated-evidence" / f"namespace-swap-{uuid.uuid4()}"
    records_dir.mkdir()
    (records_dir / "record.json").write_bytes(EXPORTED_RECORD.read_bytes())
    outside = tmp_path / "outside"
    outside.mkdir()
    saved = records_dir.with_name(records_dir.name + "-saved")
    real_open_directory = federated_report_module.open_private_directory
    swapped = False

    def swap_after_open(path, **kwargs):
        nonlocal swapped
        descriptor = real_open_directory(path, **kwargs)
        if Path(path) == records_dir and not swapped:
            swapped = True
            records_dir.rename(saved)
            records_dir.symlink_to(outside, target_is_directory=True)
        return descriptor

    monkeypatch.setattr(federated_report_module, "open_private_directory", swap_after_open)
    try:
        report = build_federated_report(
            repository_root=ROOT, records_dir=records_dir, schema_path=SCHEMA,
        )
    finally:
        if records_dir.is_symlink():
            records_dir.unlink()
        if saved.exists():
            for path in saved.iterdir():
                path.unlink()
            saved.rmdir()

    assert report["summary"]["record_count"] == 1
    assert report["records"][0]["record_id"] == json.loads(EXPORTED_RECORD.read_bytes())["record_id"]
    assert list(outside.iterdir()) == []


def test_compatible_measured_records_are_only_eligible_for_human_decision_review():
    result = compare_evidence_records(
        _comparable_record("record:left"),
        _comparable_record("record:right"),
        source_checks=({"status": "verified"}, {"status": "verified"}),
    )
    assert result["dimensions_compatible"] is True
    assert result["eligible_for_decision_review"] is True
    assert any("do not validate claim truth" in limit for limit in result["limitations"])
    assert any("permission to use or share" in limit for limit in result["limitations"])


def test_federated_export_diagnostic_reports_broken_pairs_without_mutating_files():
    source_record = ROOT / "data/exports/federated-evidence/signaldesk-inference-aware-test-time-scaling.json"
    source_sidecar = source_record.with_suffix(".adapter-provenance.json")
    records_dir = ROOT / "data/exports/federated-evidence" / f"diagnostic-{uuid.uuid4()}"
    records_dir.mkdir()
    missing_sidecar_record = records_dir / "missing-sidecar.json"
    invalid_sidecar_record = records_dir / "invalid-sidecar.json"
    invalid_record = records_dir / "invalid-record.json"
    orphan_sidecar = records_dir / "orphan.adapter-provenance.json"
    missing_sidecar_record.write_bytes(source_record.read_bytes())
    invalid_sidecar_record.write_bytes(source_record.read_bytes())
    invalid_sidecar_record.with_suffix(".adapter-provenance.json").write_bytes(b"not valid json")
    invalid_record.write_bytes(b'{"record_id":')
    invalid_record.with_suffix(".adapter-provenance.json").write_bytes(source_sidecar.read_bytes())
    orphan_sidecar.write_bytes(source_sidecar.read_bytes())
    before = {path.name: path.read_bytes() for path in records_dir.iterdir() if path.is_file()}
    try:
        result = diagnose_federated_exports(repository_root=ROOT, records_dir=records_dir)
        after = {path.name: path.read_bytes() for path in records_dir.iterdir() if path.is_file()}
    finally:
        for path in records_dir.iterdir():
            path.unlink()
        records_dir.rmdir()

    statuses = {(item["file"], item["status"]) for item in result["diagnostics"]}
    assert ("missing-sidecar.json", "missing_adapter_sidecar") in statuses
    assert ("invalid-sidecar.json", "invalid_adapter_sidecar") in statuses
    assert ("invalid-record.json", "invalid_record") in statuses
    assert ("orphan.adapter-provenance.json", "orphan_adapter_sidecar") in statuses
    assert result["diagnostic_count"] == 4
    assert result["error_count"] == 2
    assert result["warning_count"] == 2
    assert result["allowed_issues"] == {"errors": 0, "warnings": 0}
    assert result["alert_triggered"] is True
    assert result["read_only"] is True
    assert result["claims_allowed_true_count"] == 0
    assert result["decision_review_eligible_count"] == 0
    assert result["data_rights_verified"] is False
    assert result["held_out_execution_authorized"] is False
    assert before == after


def test_export_diagnostic_cli_exit_codes_distinguish_clear_issues_and_unsafe_path(tmp_path, monkeypatch, capsys):
    records_dir = ROOT / "data/exports/federated-evidence" / f"diagnostic-cli-{uuid.uuid4()}"
    records_dir.mkdir()
    monkeypatch.setattr(federated_export_diagnostic_module, "ROOT", ROOT)
    monkeypatch.setattr(sys, "argv", ["diagnose_federated_exports.py", "--records-dir", str(records_dir)])
    try:
        assert federated_export_diagnostic_module.main() == 0
        assert json.loads(capsys.readouterr().out)["diagnostic_count"] == 0
        (records_dir / "orphan.adapter-provenance.json").write_text("{}", encoding="utf-8")
        assert federated_export_diagnostic_module.main() == 1
        issue_output = json.loads(capsys.readouterr().out)
        assert issue_output["diagnostics"] == [{
            "file": "orphan.adapter-provenance.json", "status": "orphan_adapter_sidecar",
            "severity": "warning",
        }]
        assert issue_output["warning_count"] == 1
        assert issue_output["error_count"] == 0
        assert issue_output["allowed_issues"] == {"errors": 0, "warnings": 0}
        assert issue_output["alert_triggered"] is True
        (records_dir / "orphan.adapter-provenance.json").unlink()
        assert federated_export_diagnostic_module.main() == 0
        recovered_output = json.loads(capsys.readouterr().out)
        assert recovered_output["diagnostic_count"] == 0
        assert recovered_output["alert_triggered"] is False
        monkeypatch.setattr(sys, "argv", ["diagnose_federated_exports.py", "--records-dir", str(tmp_path)])
        assert federated_export_diagnostic_module.main() == 2
        assert "must stay under" in capsys.readouterr().err
    finally:
        for path in records_dir.iterdir():
            path.unlink()
        records_dir.rmdir()


def test_export_diagnostic_detects_directory_swap_without_reading_replacement(tmp_path, monkeypatch):
    records_dir = ROOT / "data/exports/federated-evidence" / f"diagnostic-swap-{uuid.uuid4()}"
    records_dir.mkdir()
    (records_dir / "marker").write_text("pinned export", encoding="utf-8")
    replacement = tmp_path / "replacement"
    replacement.mkdir()
    saved = records_dir.with_name(records_dir.name + "-saved")

    def swap_during_report(**_kwargs):
        records_dir.rename(saved)
        records_dir.symlink_to(replacement, target_is_directory=True)
        return {"records": [], "summary": {
            "claims_allowed_true_count": 0,
            "decision_review_eligible_count": 0,
        }}

    monkeypatch.setattr(federated_export_diagnostic_module, "build_federated_report", swap_during_report)
    try:
        with pytest.raises(ValueError, match="changed during diagnosis"):
            diagnose_federated_exports(repository_root=ROOT, records_dir=records_dir)
        assert list(replacement.iterdir()) == []
        assert (saved / "marker").read_text(encoding="utf-8") == "pinned export"
    finally:
        if records_dir.is_symlink():
            records_dir.unlink()
        if saved.exists():
            for path in saved.iterdir():
                path.unlink()
            saved.rmdir()
        records_dir.rmdir() if records_dir.exists() else None


def test_aggregate_export_status_digest_ignores_filenames_and_tracks_count_changes():
    left = ROOT / "data/exports/federated-evidence" / f"digest-left-{uuid.uuid4()}"
    right = ROOT / "data/exports/federated-evidence" / f"digest-right-{uuid.uuid4()}"
    left.mkdir()
    right.mkdir()
    (left / "left-private-name.adapter-provenance.json").write_text("{}", encoding="utf-8")
    (right / "different-secret-name.adapter-provenance.json").write_text("{}", encoding="utf-8")
    try:
        left_status = diagnose_federated_exports(repository_root=ROOT, records_dir=left)
        right_status = diagnose_federated_exports(repository_root=ROOT, records_dir=right)
        assert left_status["aggregate_status_sha256"] == right_status["aggregate_status_sha256"]
        assert len(left_status["aggregate_status_sha256"]) == 64
        (right / "second-orphan.adapter-provenance.json").write_text("{}", encoding="utf-8")
        changed_status = diagnose_federated_exports(repository_root=ROOT, records_dir=right)
    finally:
        for directory in (left, right):
            for path in directory.iterdir():
                path.unlink()
            directory.rmdir()

    assert changed_status["warning_count"] == 2
    assert changed_status["aggregate_status_sha256"] != left_status["aggregate_status_sha256"]
    assert "left-private-name" not in left_status["aggregate_status_sha256"]
    assert "different-secret-name" not in right_status["aggregate_status_sha256"]


def test_aggregate_status_trend_is_local_non_identifying_and_recovery_aware(tmp_path):
    records_dir = ROOT / "data/exports/federated-evidence" / f"trend-{uuid.uuid4()}"
    records_dir.mkdir()
    orphan = records_dir / "transient-private-name.adapter-provenance.json"
    orphan.write_text("{}", encoding="utf-8")
    try:
        before = aggregate_status_snapshot(diagnose_federated_exports(repository_root=ROOT, records_dir=records_dir))
        baseline_path = tmp_path / "aggregate-status.json"
        baseline_path.write_text(json.dumps(before), encoding="utf-8")
        baseline = read_aggregate_baseline(baseline_path)
        orphan.unlink()
        after = aggregate_status_snapshot(diagnose_federated_exports(repository_root=ROOT, records_dir=records_dir))
    finally:
        records_dir.rmdir()

    trend = compare_aggregate_status(after, baseline)
    assert trend["direction"] == "improved"
    assert trend["warning_count_change"] == -1
    assert trend["alert_cleared"] is True
    assert "transient-private-name" not in json.dumps({"baseline": baseline, "current": after, "trend": trend})
    assert "quality" in trend["interpretation_limit"]


def test_aggregate_baseline_rejects_tampering_duplicates_and_symlinks(tmp_path):
    baseline_path = tmp_path / "baseline.json"
    baseline_path.write_text('{"schema":"aetherstack.federated-export-status/1","schema":"duplicate"}', encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate JSON property"):
        read_aggregate_baseline(baseline_path)

    baseline_path.write_text(json.dumps({"schema": "aetherstack.federated-export-status/1"}), encoding="utf-8")
    with pytest.raises(ValueError, match="approved status fields"):
        read_aggregate_baseline(baseline_path)

    external = tmp_path / "external.json"
    external.write_text("{}", encoding="utf-8")
    baseline_path.unlink()
    baseline_path.symlink_to(external)
    with pytest.raises((OSError, ValueError)):
        read_aggregate_baseline(baseline_path)


def test_diagnostic_cli_compares_only_explicit_aggregate_baselines(tmp_path, monkeypatch, capsys):
    records_dir = ROOT / "data/exports/federated-evidence" / f"trend-cli-{uuid.uuid4()}"
    records_dir.mkdir()
    orphan = records_dir / "cli-private-name.adapter-provenance.json"
    orphan.write_text("{}", encoding="utf-8")
    baseline_path = tmp_path / "status.json"
    monkeypatch.setattr(federated_export_diagnostic_module, "ROOT", ROOT)
    monkeypatch.setattr(sys, "argv", [
        "diagnose_federated_exports.py", "--records-dir", str(records_dir), "--status-only",
    ])
    try:
        assert federated_export_diagnostic_module.main() == 1
        status_only = json.loads(capsys.readouterr().out)
        assert "diagnostics" not in status_only
        assert "records_dir" not in status_only
        assert "cli-private-name" not in json.dumps(status_only)
        baseline_path.write_text(json.dumps(status_only), encoding="utf-8")
        orphan.unlink()
        monkeypatch.setattr(sys, "argv", [
            "diagnose_federated_exports.py", "--records-dir", str(records_dir),
            "--compare-to", str(baseline_path),
        ])
        assert federated_export_diagnostic_module.main() == 0
        comparison = json.loads(capsys.readouterr().out)
    finally:
        for path in records_dir.iterdir():
            path.unlink()
        records_dir.rmdir()

    assert comparison["trend"]["direction"] == "improved"
    assert comparison["trend"]["warning_count_change"] == -1
    assert comparison["trend"]["alert_cleared"] is True
    assert "cli-private-name" not in json.dumps(comparison)
