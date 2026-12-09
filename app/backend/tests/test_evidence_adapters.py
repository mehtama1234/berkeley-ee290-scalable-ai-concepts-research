import hashlib
import json
import shutil
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator, FormatChecker

from evidence_adapters import (
    EvidenceAdapterError,
    adapt_berkeley_mml_packet,
    adapt_imported_mml_packet,
    adapt_signaldesk_signal,
    build_adapter_lineage_receipt,
)


ROOT = Path(__file__).resolve().parents[3]
PACKET = ROOT / "mml/moe-latent-kv-and-sparse-long-context.json"
SCHEMA = ROOT / "vision/schemas/evidence-record-v1.schema.json"
REVISION = "8bb71b215fb0c9e1fdfda8db7b6b3941bd87a18d"
SIGNAL_ID = "sig:inference-aware-and-test-time-scaling-laws:001"
SIGNAL_LEDGER_HASH = "a31f14f40f708fbd2bb3c7a8bd4e67dddab227d39197f68733a7e0a316826954"
SIGNAL_LEDGER = ROOT / "data/evidence/imported-github/a3" / f"sha256-{SIGNAL_LEDGER_HASH}.blob"
DEEPMIND_REVISION = "647f932663b203e5e10ba96d16b43176d30c6512"
DEEPMIND_PACKET_HASH = "1c37ead0a21d11913d2bbb964bec7a6c1d19f85fe698b6cdcbb41a4c1604a15f"
DEEPMIND_SOURCE_HASH = "b67a37d686fc609e7b348005a382e7a22f3d97e3ac135282f7b6272c13baa92b"
DEEPMIND_PACKET = ROOT / "data/evidence/imported-github/1c" / f"sha256-{DEEPMIND_PACKET_HASH}.blob"
DEEPMIND_SOURCE = ROOT / "data/evidence/imported-github/b6" / f"sha256-{DEEPMIND_SOURCE_HASH}.blob"
MLSYS_REVISION = "c36c92bfc9fae48fde85dd8b7eceff48f00f4bf0"
MLSYS_PACKET_HASH = "27b3e1e60ceae0f448fd9853892774537ce9046915fa3b97dd9657d2aa9a449f"
MLSYS_SOURCE_HASH = "eb8df3ec9d3595c23060dbd5cd2a018e7843b8731844c877511290a84f33077f"
MLSYS_PACKET = ROOT / "data/evidence/imported-github/27" / f"sha256-{MLSYS_PACKET_HASH}.blob"
MLSYS_SOURCE = ROOT / "data/evidence/imported-github/eb" / f"sha256-{MLSYS_SOURCE_HASH}.blob"


def test_berkeley_mml_adapter_round_trips_hash_and_draft_review_state(tmp_path):
    packet = json.loads(PACKET.read_text())
    source = ROOT / packet["evidence"]["source"]
    source_copy = tmp_path / packet["evidence"]["source"]
    source_copy.parent.mkdir(parents=True)
    shutil.copyfile(source, source_copy)
    packet_copy = tmp_path / "mml" / PACKET.name
    packet_copy.parent.mkdir(parents=True)
    shutil.copyfile(PACKET, packet_copy)

    record = adapt_berkeley_mml_packet(
        Path("mml") / PACKET.name,
        repository_root=tmp_path,
        revision=REVISION,
        schema_path=SCHEMA,
    )
    encoded = json.loads(json.dumps(record))
    Draft202012Validator(
        json.loads(SCHEMA.read_text()), format_checker=FormatChecker()
    ).validate(encoded)

    assert encoded["source"]["sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert encoded["origin"]["path"] == f"mml/{PACKET.name}"
    assert encoded["review"] == {
        "review_status": "draft_awaiting_meaning_review",
        "claims_allowed": False,
    }
    assert encoded["classification"]["evidence_class"] == "proposed"
    assert encoded["evaluation"]["population"]["submitted"] == 0
    assert encoded["decision"]["outcome"] == "not_applicable"


def test_berkeley_mml_lineage_binds_local_packet_and_cited_source():
    record, lineage = adapt_berkeley_mml_packet(
        PACKET, repository_root=ROOT, revision=REVISION, schema_path=SCHEMA, return_lineage=True,
    )
    receipt = build_adapter_lineage_receipt(
        record, lineage, adapter_name="berkeley_mml_packet", repository_root=ROOT,
    )
    assert receipt["schema"] == "aetherstack.evidence-adapter-lineage/1"
    assert {item["role"] for item in receipt["inputs"]} == {"berkeley_mml_packet", "cited_source"}
    assert all(item["kind"] == "repository_source" for item in receipt["inputs"])


def test_berkeley_mml_adapter_rejects_changed_source_bytes(tmp_path):
    packet = json.loads(PACKET.read_text())
    source_path = tmp_path / packet["evidence"]["source"]
    source_path.parent.mkdir(parents=True)
    source_path.write_bytes((ROOT / packet["evidence"]["source"]).read_bytes() + b"changed")
    packet_path = tmp_path / "mml" / PACKET.name
    packet_path.parent.mkdir(parents=True)
    packet_path.write_text(json.dumps(packet))

    with pytest.raises(EvidenceAdapterError, match="source hash"):
        adapt_berkeley_mml_packet(
            Path("mml") / PACKET.name,
            repository_root=tmp_path,
            revision=REVISION,
            schema_path=SCHEMA,
        )


def test_berkeley_mml_adapter_rejects_non_full_revision():
    with pytest.raises(EvidenceAdapterError, match="full 40- or 64-character"):
        adapt_berkeley_mml_packet(PACKET, repository_root=ROOT, revision="main", schema_path=SCHEMA)


def test_imported_deepmind_mml_packet_round_trips_pinned_source_and_draft_gate():
    record = adapt_imported_mml_packet(
        DEEPMIND_PACKET,
        DEEPMIND_PACKET.with_suffix(".provenance.json"),
        DEEPMIND_SOURCE,
        DEEPMIND_SOURCE.with_suffix(".provenance.json"),
        repository_root=ROOT,
        expected_packet_sha256=DEEPMIND_PACKET_HASH,
        expected_source_sha256=DEEPMIND_SOURCE_HASH,
        schema_path=SCHEMA,
    )
    encoded = json.loads(json.dumps(record))
    Draft202012Validator(
        json.loads(SCHEMA.read_text()), format_checker=FormatChecker()
    ).validate(encoded)

    assert encoded["origin"] == {
        "repository": "https://github.com/mehtama1234/google-deepmind-scaling-book-concepts-research",
        "revision": DEEPMIND_REVISION,
        "path": "mml/roofline-arithmetic-intensity.json",
    }
    assert encoded["source"]["sha256"] == DEEPMIND_SOURCE_HASH
    assert encoded["review"] == {
        "review_status": "draft_awaiting_meaning_review",
        "claims_allowed": False,
    }
    assert encoded["classification"]["evidence_class"] == "proposed"
    assert encoded["decision"]["outcome"] == "not_applicable"


def test_imported_mml_lineage_binds_exact_packet_source_and_adapter_code():
    record, lineage = adapt_imported_mml_packet(
        DEEPMIND_PACKET,
        DEEPMIND_PACKET.with_suffix(".provenance.json"),
        DEEPMIND_SOURCE,
        DEEPMIND_SOURCE.with_suffix(".provenance.json"),
        repository_root=ROOT,
        expected_packet_sha256=DEEPMIND_PACKET_HASH,
        expected_source_sha256=DEEPMIND_SOURCE_HASH,
        schema_path=SCHEMA,
        return_lineage=True,
    )
    receipt = build_adapter_lineage_receipt(
        record, lineage, adapter_name="imported_mml_packet", repository_root=ROOT,
    )
    assert receipt["schema"] == "aetherstack.evidence-adapter-lineage/1"
    assert receipt["record_sha256"] == hashlib.sha256(
        (json.dumps(record, indent=2, sort_keys=True) + "\n").encode()
    ).hexdigest()
    assert {item["role"] for item in receipt["inputs"]} == {"mml_packet", "cited_source"}
    assert {item["sha256"] for item in receipt["inputs"]} == {DEEPMIND_PACKET_HASH, DEEPMIND_SOURCE_HASH}
    assert len(receipt["adapter_sources"]) == 3


def test_imported_deepmind_mml_packet_rejects_wrong_pinned_bytes():
    with pytest.raises(EvidenceAdapterError, match="expected SHA-256"):
        adapt_imported_mml_packet(
            DEEPMIND_PACKET,
            DEEPMIND_PACKET.with_suffix(".provenance.json"),
            DEEPMIND_SOURCE,
            DEEPMIND_SOURCE.with_suffix(".provenance.json"),
            repository_root=ROOT,
            expected_packet_sha256="0" * 64,
            expected_source_sha256=DEEPMIND_SOURCE_HASH,
            schema_path=SCHEMA,
        )


@pytest.mark.parametrize(
    ("packet_bytes", "error"),
    [
        (b"[]", "must be a JSON object"),
        (b'{"contract":"first_principles_mml_packet.v1","contract":"other"}', "duplicate JSON property"),
        (b'{"contract":NaN}', "non-JSON numeric constant"),
    ],
)
def test_berkeley_mml_adapter_rejects_ambiguous_or_wrong_shaped_json(tmp_path, packet_bytes, error):
    packet_path = tmp_path / "mml" / "malformed.json"
    packet_path.parent.mkdir()
    packet_path.write_bytes(packet_bytes)
    with pytest.raises(EvidenceAdapterError, match=error):
        adapt_berkeley_mml_packet(
            packet_path.relative_to(tmp_path),
            repository_root=tmp_path,
            revision=REVISION,
            schema_path=SCHEMA,
        )


def test_mlsys_mml_packet_preserves_selected_source_scope_and_review_state():
    record = adapt_imported_mml_packet(
        MLSYS_PACKET,
        MLSYS_PACKET.with_suffix(".provenance.json"),
        MLSYS_SOURCE,
        MLSYS_SOURCE.with_suffix(".provenance.json"),
        repository_root=ROOT,
        expected_packet_sha256=MLSYS_PACKET_HASH,
        expected_source_sha256=MLSYS_SOURCE_HASH,
        schema_path=SCHEMA,
    )
    assert record["origin"]["repository"] == "https://github.com/mehtama1234/mlsys-2026-systems-concepts-research"
    assert record["origin"]["revision"] == MLSYS_REVISION
    assert record["source"]["inspection_scope"] == "selected_sections_read"
    assert record["source"]["sha256"] == MLSYS_SOURCE_HASH
    assert record["review"] == {
        "review_status": "draft_awaiting_meaning_review",
        "claims_allowed": False,
    }


def test_berkeley_mml_adapter_rejects_symlinked_packet(tmp_path):
    link = tmp_path / "mml" / PACKET.name
    link.parent.mkdir()
    link.symlink_to(PACKET)
    with pytest.raises(EvidenceAdapterError, match="existing file inside the repository"):
        adapt_berkeley_mml_packet(
            Path("mml") / PACKET.name,
            repository_root=tmp_path,
            revision=REVISION,
            schema_path=SCHEMA,
        )


def test_berkeley_mml_adapter_rejects_symlinked_source_parent(tmp_path):
    packet = json.loads(PACKET.read_bytes())
    external_dir = tmp_path / "outside"
    external_dir.mkdir()
    external = external_dir / "source.md"
    external.write_bytes(b"outside source")
    packet["evidence"]["source"] = "evidence/source.md"
    packet["evidence"]["source_sha256"] = hashlib.sha256(external.read_bytes()).hexdigest()
    packet_path = tmp_path / "mml" / PACKET.name
    packet_path.parent.mkdir(parents=True)
    packet_path.write_text(json.dumps(packet), encoding="utf-8")
    (tmp_path / "evidence").symlink_to(external_dir, target_is_directory=True)

    with pytest.raises(EvidenceAdapterError, match="source is missing or outside"):
        adapt_berkeley_mml_packet(
            Path("mml") / PACKET.name,
            repository_root=tmp_path,
            revision=REVISION,
            schema_path=SCHEMA,
        )
    assert external.read_bytes() == b"outside source"


def test_signaldesk_adapter_round_trips_pinned_signal_conservatively():
    receipt = SIGNAL_LEDGER.with_suffix(".provenance.json")
    record = adapt_signaldesk_signal(
        SIGNAL_LEDGER,
        receipt,
        SIGNAL_ID,
        repository_root=ROOT,
        source_revision=REVISION,
        expected_ledger_sha256=SIGNAL_LEDGER_HASH,
        schema_path=SCHEMA,
    )
    encoded = json.loads(json.dumps(record))
    Draft202012Validator(
        json.loads(SCHEMA.read_text()), format_checker=FormatChecker()
    ).validate(encoded)

    assert encoded["origin"] == {
        "repository": "https://github.com/mehtama1234/frontier-signal-atlas",
        "revision": "60bcc692c1b73c6300dd03eba4656aad107523da",
        "path": "data/signal-ledger.json",
    }
    assert encoded["source"]["sha256"] == "146c76d0fdd8d5ba59b78404a4b694dbefce643dcd7b00e227ad09036bf334fa"
    assert encoded["review"] == {
        "review_status": "draft_awaiting_meaning_review",
        "claims_allowed": False,
    }
    assert encoded["classification"]["evidence_class"] == "proposed"
    assert "Signal Desk direction: baseline" in encoded["boundaries"][0]


def test_signaldesk_lineage_binds_imported_ledger_and_local_source():
    record, lineage = adapt_signaldesk_signal(
        SIGNAL_LEDGER,
        SIGNAL_LEDGER.with_suffix(".provenance.json"),
        SIGNAL_ID,
        repository_root=ROOT,
        source_revision=REVISION,
        expected_ledger_sha256=SIGNAL_LEDGER_HASH,
        schema_path=SCHEMA,
        return_lineage=True,
    )
    receipt = build_adapter_lineage_receipt(
        record, lineage, adapter_name="signaldesk_signal", repository_root=ROOT,
    )
    assert {item["role"] for item in receipt["inputs"]} == {"signaldesk_ledger", "cited_source"}
    assert receipt["record_id"] == record["record_id"]
    assert receipt["inputs"][0]["receipt_sha256"]


def test_signaldesk_adapter_rejects_wrong_pinned_ledger_hash():
    with pytest.raises(EvidenceAdapterError, match="expected SHA-256"):
        adapt_signaldesk_signal(
            SIGNAL_LEDGER,
            SIGNAL_LEDGER.with_suffix(".provenance.json"),
            SIGNAL_ID,
            repository_root=ROOT,
            source_revision=REVISION,
            expected_ledger_sha256="0" * 64,
            schema_path=SCHEMA,
        )


def test_exported_signaldesk_round_trip_fixture_preserves_all_hashes_and_claim_gate():
    output = ROOT / "data/exports/federated-evidence/signaldesk-inference-aware-test-time-scaling.json"
    record = json.loads(output.read_text())
    Draft202012Validator(
        json.loads(SCHEMA.read_text()), format_checker=FormatChecker()
    ).validate(record)
    ledger_hash = hashlib.sha256(SIGNAL_LEDGER.read_bytes()).hexdigest()
    source_path = ROOT / "raw-material/frontier-sources/03-beyond-chinchilla-t2-scaling.md"
    source_hash = hashlib.sha256(source_path.read_bytes()).hexdigest()

    assert ledger_hash == SIGNAL_LEDGER_HASH
    assert record["source"]["sha256"] == source_hash
    assert any(ledger_hash in boundary for boundary in record["boundaries"])
    assert record["review"]["review_status"] == "draft_awaiting_meaning_review"
    assert record["review"]["claims_allowed"] is False
