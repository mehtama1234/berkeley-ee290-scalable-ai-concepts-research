import hashlib
import json
import os

import pytest

from scripts.external_audit_pin_source_capture import MAX_SOURCE_BYTES, capture_sources


def _write(path, value):
    path.write_text(json.dumps(value, sort_keys=True), encoding="utf-8")
    return path


def test_capture_preserves_exact_pin_source_bytes_and_comparison_results(tmp_path):
    source_root = tmp_path / "source"
    source_root.mkdir()
    names = ("checkpoint_public_key", "provider_public_key", "attestor_public_key", "custody_trust_manifest")
    sources = []
    exact = {}
    for index, name in enumerate(names, 1):
        data = f"synthetic-source-{index}\n".encode()
        path = source_root / f"{name}.pem"
        path.write_bytes(data)
        exact[name] = data
        sources.append({
            "pin_name": name,
            "expected_sha256": hashlib.sha256(data).hexdigest() if index < 4 else "f" * 64,
            "source_reference": f"controlled-export://{name}/record-17",
            "source_owner": f"Synthetic {name} owner",
            "path": path.name,
        })
    input_path = _write(tmp_path / "capture-input.json", {
        "schema": "aetherstack.external-audit-pin-source-capture-input/1",
        "capture_id": "capture-001", "inventory_sha256": "a" * 64, "sources": sources,
    })

    result = capture_sources(input_path=input_path, source_root=source_root,
        output_root=tmp_path / "private-captures", retrieved_by="synthetic-operator")
    report = result["report"]
    assert report["all_pin_digests_match"] is False
    assert report["source_origin_independently_verified"] is False
    assert len(report["sources"]) == 4
    assert next(item for item in report["sources"]
        if item["pin_name"] == "custody_trust_manifest")["pin_digest_matches"] is False
    for item in report["sources"]:
        captured = result["manifest_path"].parent / item["capture_path"]
        assert captured.read_bytes() == exact[item["pin_name"]]
        assert os.stat(captured).st_mode & 0o777 == 0o600
    assert os.stat(result["manifest_path"].parent).st_mode & 0o777 == 0o700


def test_capture_rejects_symlink_sources_and_bounded_oversize(tmp_path):
    source_root = tmp_path / "source"
    source_root.mkdir()
    names = ("checkpoint_public_key", "provider_public_key", "attestor_public_key", "custody_trust_manifest")
    sources = []
    for index, name in enumerate(names):
        target = source_root / f"target-{index}"
        target.write_bytes(b"x")
        link = source_root / f"source-{index}"
        link.symlink_to(target.name)
        sources.append({"pin_name": name, "expected_sha256": hashlib.sha256(b"x").hexdigest(),
            "source_reference": f"controlled-export://{name}", "source_owner": "Owner", "path": link.name})
    input_path = _write(tmp_path / "capture-input.json", {
        "schema": "aetherstack.external-audit-pin-source-capture-input/1",
        "capture_id": "capture-symlink", "inventory_sha256": "b" * 64, "sources": sources,
    })
    with pytest.raises((OSError, ValueError)):
        capture_sources(input_path=input_path, source_root=source_root,
            output_root=tmp_path / "captures", retrieved_by="operator")

    oversized = source_root / "too-large"
    oversized.write_bytes(b"x" * (MAX_SOURCE_BYTES + 1))
    sources[0]["path"] = oversized.name
    for index in range(1, len(sources)):
        sources[index]["path"] = f"target-{index}"
    input_path = _write(tmp_path / "oversize-input.json", {
        "schema": "aetherstack.external-audit-pin-source-capture-input/1",
        "capture_id": "capture-oversize", "inventory_sha256": "c" * 64, "sources": sources,
    })
    with pytest.raises(ValueError, match="exceeds the 2097152-byte limit"):
        capture_sources(input_path=input_path, source_root=source_root,
            output_root=tmp_path / "captures", retrieved_by="operator")
