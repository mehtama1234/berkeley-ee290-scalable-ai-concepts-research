import hashlib
import json
from pathlib import Path

import pytest

from github_evidence import (
    GitHubEvidenceError,
    import_pinned_github_source,
    parse_pinned_github_source,
)
import github_evidence as github_evidence_module
from decision_records import DecisionRecordCreate, MatchedBlock, PolicyOutcomes, verify_source_references


COMMIT = "0123456789abcdef0123456789abcdef01234567"


def test_parse_pinned_blob_and_raw_urls():
    blob = parse_pinned_github_source(f"https://github.com/acme/project/blob/{COMMIT}/docs/a%20b.md")
    raw = parse_pinned_github_source(f"https://raw.githubusercontent.com/acme/project/{COMMIT}/docs/a%20b.md")
    assert blob.raw_url == raw.raw_url
    assert blob.raw_url.endswith("/docs/a%20b.md")
    assert blob.commit == COMMIT


@pytest.mark.parametrize("uri", [
    "https://github.com/acme/project/blob/main/README.md",
    f"https://github.com/acme/project/blob/{COMMIT}/../secret",
    f"https://example.com/acme/project/blob/{COMMIT}/README.md",
    f"https://github.com/acme/project/blob/{COMMIT}/README.md?raw=1",
])
def test_rejects_unpinned_or_unsafe_source(uri):
    with pytest.raises(GitHubEvidenceError):
        parse_pinned_github_source(uri)


def test_import_verifies_bytes_and_writes_receipt(tmp_path):
    content = b"pinned evidence\n"
    digest = hashlib.sha256(content).hexdigest()
    requested = []
    receipt = import_pinned_github_source(
        f"https://github.com/acme/project/blob/{COMMIT}/README.md",
        digest,
        repository_root=tmp_path,
        token="secret-token",
        fetcher=lambda url, token: (requested.append((url, token)) or content),
    )
    assert requested == [(f"https://raw.githubusercontent.com/acme/project/{COMMIT}/README.md", "secret-token")]
    assert (tmp_path / receipt["local_reference"]).read_bytes() == content
    provenance = json.loads((tmp_path / receipt["receipt_reference"]).read_text())
    assert provenance["source_uri"].endswith(f"/{COMMIT}/README.md")
    assert provenance["sha256"] == digest


def test_authenticated_import_emits_source_contract_receipt_with_rights_pending(tmp_path):
    from scripts.source_evidence_contract import verify_receipt

    content = b"private repository source captured through an authenticated adapter\n"
    digest = hashlib.sha256(content).hexdigest()
    result = github_evidence_module.import_pinned_github_source_evidence(
        f"https://github.com/acme/project/blob/{COMMIT}/design.md", digest,
        repository_root=tmp_path, retrieved_by="oidc:tenant-a:github-app",
        token="synthetic-token", fetcher=lambda _url, _token: content,
    )
    receipt = json.loads((tmp_path / result["source_evidence_receipt_reference"]).read_text())
    checked = verify_receipt(receipt=receipt, content=content, required_use="internal_evaluation")

    assert receipt["source_class"] == "private"
    assert receipt["retrieved_by"] == "oidc:tenant-a:github-app"
    assert receipt["retrieval_method"] == "authenticated_adapter"
    assert receipt["data_rights"]["status"] == "pending"
    assert checked["use_declared_permitted"] is False
    assert checked["data_rights_cryptographically_verified"] is False
    assert checked["held_out_execution_authorized"] is False
    assert result["source_evidence_receipt_sha256"] == receipt["receipt_sha256"]


def test_authenticated_import_requires_explicit_adapter_principal(tmp_path):
    with pytest.raises(GitHubEvidenceError, match="authenticated adapter principal"):
        github_evidence_module.import_pinned_github_source_evidence(
            f"https://github.com/acme/project/blob/{COMMIT}/design.md",
            hashlib.sha256(b"unused").hexdigest(), repository_root=tmp_path,
            retrieved_by=" ", fetcher=lambda _url, _token: b"unused",
        )


def test_authenticated_import_can_emit_capture_signature_but_requires_tenant_binding(tmp_path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    private = Ed25519PrivateKey.generate()
    key_path = tmp_path / "capture-key.pem"
    key_path.write_bytes(private.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ))
    content = b"adapter captured source\n"
    result = github_evidence_module.import_pinned_github_source_evidence(
        f"https://github.com/acme/project/blob/{COMMIT}/design.md",
        hashlib.sha256(content).hexdigest(), repository_root=tmp_path,
        retrieved_by="oidc:tenant-a:github-app", source_class="private",
        fetcher=lambda _url, _token: content, capture_private_key_path=key_path,
        capture_trust_manifest_sha256="a" * 64, capture_system_id="fixture-adapter",
    )
    attestation = json.loads((tmp_path / result["capture_attestation_reference"]).read_text())
    signature = json.loads((tmp_path / result["capture_signature_reference"]).read_text())

    assert attestation["source_evidence_receipt_sha256"] == result["source_evidence_receipt_sha256"]
    assert signature["artifact_sha256"] == result["capture_attestation_sha256"]
    assert result["tenant_identity_binding_required"] is True
    assert not result.get("production_access_granted", False)


def test_reimport_of_same_source_preserves_original_receipt(tmp_path):
    content = b"same pinned bytes"
    digest = hashlib.sha256(content).hexdigest()
    uri = f"https://github.com/acme/project/blob/{COMMIT}/README.md"
    first = import_pinned_github_source(
        uri, digest, repository_root=tmp_path, fetcher=lambda _url, _token: content,
    )
    receipt_path = tmp_path / first["receipt_reference"]
    original_bytes = receipt_path.read_bytes()

    second = import_pinned_github_source(
        uri, digest, repository_root=tmp_path, fetcher=lambda _url, _token: content,
    )

    assert second["imported_at"] == first["imported_at"]
    assert receipt_path.read_bytes() == original_bytes


def test_reimport_of_different_source_cannot_replace_existing_provenance(tmp_path):
    content = b"identical bytes from different source"
    digest = hashlib.sha256(content).hexdigest()
    original_uri = f"https://github.com/acme/project/blob/{COMMIT}/README.md"
    original = import_pinned_github_source(
        original_uri, digest, repository_root=tmp_path, fetcher=lambda _url, _token: content,
    )
    receipt_path = tmp_path / original["receipt_reference"]
    original_bytes = receipt_path.read_bytes()
    other_commit = "abcdef0123456789abcdef0123456789abcdef01"

    with pytest.raises(GitHubEvidenceError, match="different source"):
        import_pinned_github_source(
            f"https://github.com/acme/project/blob/{other_commit}/README.md",
            digest, repository_root=tmp_path, fetcher=lambda _url, _token: content,
        )

    assert receipt_path.read_bytes() == original_bytes


def test_mismatch_does_not_write_evidence(tmp_path):
    with pytest.raises(GitHubEvidenceError, match="hash mismatch"):
        import_pinned_github_source(
            f"https://github.com/acme/project/blob/{COMMIT}/README.md",
            "0" * 64,
            repository_root=tmp_path,
            fetcher=lambda _url, _token: b"different bytes",
        )
    assert not list((tmp_path / "data/evidence").rglob("*.blob"))


def test_import_requires_destination_inside_evidence_root(tmp_path):
    with pytest.raises(GitHubEvidenceError, match="inside data/evidence"):
        import_pinned_github_source(
            f"https://github.com/acme/project/blob/{COMMIT}/README.md",
            "0" * 64,
            repository_root=tmp_path,
            evidence_root=tmp_path / "elsewhere",
            fetcher=lambda _url, _token: b"unused",
        )


def test_import_refuses_existing_object_symlink_and_preserves_target(tmp_path):
    content = b"pinned evidence\n"
    digest = hashlib.sha256(content).hexdigest()
    shard = tmp_path / "data/evidence/imported-github" / digest[:2]
    shard.mkdir(parents=True)
    outside = tmp_path / "outside.blob"
    outside.write_bytes(content)
    (shard / f"sha256-{digest}.blob").symlink_to(outside)

    with pytest.raises(GitHubEvidenceError, match="unsafe or unreadable"):
        import_pinned_github_source(
            f"https://github.com/acme/project/blob/{COMMIT}/README.md", digest,
            repository_root=tmp_path, fetcher=lambda _url, _token: content,
        )
    assert outside.read_bytes() == content


def test_import_refuses_receipt_symlink_and_preserves_target(tmp_path):
    content = b"pinned evidence\n"
    digest = hashlib.sha256(content).hexdigest()
    receipt = import_pinned_github_source(
        f"https://github.com/acme/project/blob/{COMMIT}/README.md", digest,
        repository_root=tmp_path, fetcher=lambda _url, _token: content,
    )
    receipt_path = tmp_path / receipt["receipt_reference"]
    outside = tmp_path / "outside-receipt.json"
    outside.write_bytes(b"preserve")
    receipt_path.unlink()
    receipt_path.symlink_to(outside)

    with pytest.raises(GitHubEvidenceError, match="unsafe or unreadable"):
        import_pinned_github_source(
            f"https://github.com/acme/project/blob/{COMMIT}/README.md", digest,
            repository_root=tmp_path, fetcher=lambda _url, _token: content,
        )
    assert outside.read_bytes() == b"preserve"


def test_import_pins_shard_directory_across_visible_namespace_swap(tmp_path, monkeypatch):
    content = b"pinned evidence\n"
    digest = hashlib.sha256(content).hexdigest()
    shard = tmp_path / "data/evidence/imported-github" / digest[:2]
    outside = tmp_path / "outside"
    outside.mkdir()
    saved = shard.with_name(shard.name + "-saved")
    real_open_directory = github_evidence_module.open_private_directory
    swapped = False

    def swap_after_open(path, *, create=False):
        nonlocal swapped
        descriptor = real_open_directory(path, create=create)
        if Path(path) == shard and create and not swapped:
            swapped = True
            shard.rename(saved)
            shard.symlink_to(outside, target_is_directory=True)
        return descriptor

    monkeypatch.setattr(github_evidence_module, "open_private_directory", swap_after_open)
    with pytest.raises(GitHubEvidenceError, match="namespace changed"):
        import_pinned_github_source(
            f"https://github.com/acme/project/blob/{COMMIT}/README.md", digest,
            repository_root=tmp_path, fetcher=lambda _url, _token: content,
        )

    assert list(outside.iterdir()) == []
    assert (saved / f"sha256-{digest}.blob").read_bytes() == content
    assert (saved / f"sha256-{digest}.provenance.json").exists()


def test_imported_reference_is_rehashed_by_decision_verifier(tmp_path):
    content = b"source bytes for a decision record\n"
    digest = hashlib.sha256(content).hexdigest()
    receipt = import_pinned_github_source(
        f"https://github.com/acme/project/blob/{COMMIT}/evidence.json",
        digest,
        repository_root=tmp_path,
        fetcher=lambda _url, _token: content,
    )
    outcome = PolicyOutcomes(
        total_spend_usd=1.0,
        submitted=1,
        accepted=1,
        on_time=1,
        accepted_on_time=1,
        human_interventions=0,
    )
    policies = {name: outcome for name in ("incumbent", "servingPlanner", "aetherstack")}
    record = DecisionRecordCreate(
        evidence_status="measured",
        workload="fixture only",
        acceptance_rule="fixture rule",
        deadline_rule="fixture deadline",
        reversal_condition="fixture condition",
        policies=policies,
        matched_blocks=[MatchedBlock(
            block_id="b1",
            source_reference=receipt["local_reference"],
            source_sha256=digest,
            policies=policies,
        )],
    )
    result = verify_source_references(record, tmp_path)
    assert result["status"] == "verified"
    assert result["source_bytes_verified"] is True
    assert result["verified_count"] == 1
