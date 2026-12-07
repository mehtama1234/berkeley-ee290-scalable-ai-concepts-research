"""Producer adapters for the versioned federated evidence envelope."""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path
from urllib.parse import quote

from jsonschema import Draft202012Validator, FormatChecker
from services.common.private_files import FileTooLargeError, hash_file_no_follow
try:  # Support both package imports and direct script/test imports.
    from github_evidence import parse_pinned_github_source
except ModuleNotFoundError:  # pragma: no cover - package import fallback
    from .github_evidence import parse_pinned_github_source


class EvidenceAdapterError(ValueError):
    """Invalid producer input or envelope that fails the pinned contract."""


MAX_ADAPTER_JSON_BYTES = 32 * 1024 * 1024
MAX_ADAPTER_RECEIPT_BYTES = 1024 * 1024
MAX_ADAPTER_SCHEMA_BYTES = 4 * 1024 * 1024
ADAPTER_SOURCE_PATHS = {
    "berkeley_mml_packet": (
        "scripts/adapt_berkeley_mml.py",
        "app/backend/evidence_adapters.py",
    ),
    "imported_mml_packet": (
        "scripts/adapt_imported_mml.py",
        "app/backend/evidence_adapters.py",
        "app/backend/github_evidence.py",
    ),
    "signaldesk_signal": (
        "scripts/adapt_signaldesk_signal.py",
        "app/backend/evidence_adapters.py",
        "app/backend/github_evidence.py",
    ),
}


def build_adapter_lineage_receipt(
    record: dict,
    lineage: dict,
    *,
    adapter_name: str,
    repository_root: Path,
) -> dict:
    """Bind exact adapter output bytes to verified input refs and adapter code."""
    root = Path(repository_root).resolve()
    if adapter_name not in ADAPTER_SOURCE_PATHS:
        raise EvidenceAdapterError("unknown adapter lineage identity")
    encoded_record = (json.dumps(record, indent=2, sort_keys=True) + "\n").encode("utf-8")
    inputs = lineage.get("inputs") if isinstance(lineage, dict) else None
    if not isinstance(inputs, list) or not inputs:
        raise EvidenceAdapterError("adapter lineage must include at least one input")
    verified_inputs = []
    for item in inputs:
        if not isinstance(item, dict) or not isinstance(item.get("sha256"), str):
            raise EvidenceAdapterError("adapter lineage input is malformed")
        reference = item.get("reference")
        if not isinstance(reference, str):
            raise EvidenceAdapterError("adapter lineage input reference is malformed")
        source_file, relative = _repository_file(root, Path(reference), label="adapter lineage input")
        observed, _, _ = hash_file_no_follow(source_file, max_bytes=MAX_ADAPTER_JSON_BYTES)
        if observed != item["sha256"]:
            raise EvidenceAdapterError("adapter lineage input changed after adaptation")
        normalized = {key: item[key] for key in ("role", "kind", "reference", "sha256") if key in item}
        normalized["reference"] = relative
        if item.get("kind") == "imported_github":
            receipt_reference = item.get("receipt_reference")
            receipt_sha256 = item.get("receipt_sha256")
            expected_object = f"data/evidence/imported-github/{observed[:2]}/sha256-{observed}.blob"
            expected_receipt = f"data/evidence/imported-github/{observed[:2]}/sha256-{observed}.provenance.json"
            if relative != expected_object or receipt_reference != expected_receipt or not isinstance(receipt_sha256, str):
                raise EvidenceAdapterError("adapter lineage import references are not canonical")
            receipt_path, receipt_relative = _repository_file(root, Path(receipt_reference), label="adapter lineage receipt")
            observed_receipt, _, _ = hash_file_no_follow(receipt_path, max_bytes=MAX_ADAPTER_RECEIPT_BYTES)
            if observed_receipt != receipt_sha256:
                raise EvidenceAdapterError("adapter lineage receipt changed after adaptation")
            normalized.update({"receipt_reference": receipt_relative, "receipt_sha256": observed_receipt})
        elif item.get("kind") == "repository_source":
            revision = item.get("revision")
            if item.get("role") not in {"cited_source", "berkeley_mml_packet"}:
                raise EvidenceAdapterError("adapter lineage repository-source role is unsupported")
            if not isinstance(revision, str) or not re.fullmatch(r"[0-9a-f]{40,64}", revision):
                raise EvidenceAdapterError("adapter lineage source revision is invalid")
            normalized["revision"] = revision
        else:
            raise EvidenceAdapterError("adapter lineage input kind is unsupported")
        verified_inputs.append(normalized)

    adapter_sources = []
    for relative in ADAPTER_SOURCE_PATHS[adapter_name]:
        source_path = root / relative
        digest, _, _ = hash_file_no_follow(source_path, max_bytes=16 * 1024 * 1024)
        adapter_sources.append({"path": relative, "sha256": digest})
    return {
        "schema": "aetherstack.evidence-adapter-lineage/1",
        "status": "inputs_verified_at_adaptation",
        "adapter": adapter_name,
        "adapter_sources": adapter_sources,
        "record_id": record.get("record_id"),
        "record_sha256": hashlib.sha256(encoded_record).hexdigest(),
        "inputs": verified_inputs,
    }


def _read_stable_file(path: Path, *, max_bytes: int, label: str) -> bytes:
    try:
        _, _, raw = hash_file_no_follow(path, max_bytes=max_bytes, collect_bytes=True)
    except FileTooLargeError as exc:
        raise EvidenceAdapterError(f"{label} exceeds the {max_bytes}-byte import limit") from exc
    except (OSError, ValueError) as exc:
        raise EvidenceAdapterError(f"{label} cannot be read safely: {exc}") from None
    if raw is None:
        raise EvidenceAdapterError(f"{label} cannot be read safely")
    return raw


def _repository_file(root: Path, reference: Path, *, label: str) -> tuple[Path, str]:
    reference = Path(reference)
    if ".." in reference.parts or "\x00" in str(reference):
        raise EvidenceAdapterError(f"{label} path is unsafe")
    absolute = Path(os.path.abspath(reference if reference.is_absolute() else root / reference))
    try:
        relative = absolute.relative_to(root).as_posix()
    except ValueError:
        raise EvidenceAdapterError(f"{label} must stay inside the repository") from None
    if not relative or relative == ".":
        raise EvidenceAdapterError(f"{label} must name a file")
    return absolute, relative


def _load_contract(schema_path: Path) -> dict:
    try:
        contract = json.loads(_read_stable_file(
            schema_path, max_bytes=MAX_ADAPTER_SCHEMA_BYTES, label="evidence contract",
        ).decode("utf-8"))
        if not isinstance(contract, dict):
            raise ValueError("evidence contract must be a JSON object")
        Draft202012Validator.check_schema(contract)
        return contract
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise EvidenceAdapterError(f"cannot load evidence contract: {exc}") from None


def _unique_json_object(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON property: {key}")
        result[key] = value
    return result


def _reject_json_constant(value: str):
    raise ValueError(f"non-JSON numeric constant: {value}")


def _decode_json_object(raw: bytes, label: str, *, limit: int = MAX_ADAPTER_JSON_BYTES) -> dict:
    """Parse bounded UTF-8 JSON deterministically and require an object at the root."""
    if len(raw) > limit:
        raise EvidenceAdapterError(f"{label} exceeds the {limit}-byte import limit")
    try:
        value = json.loads(
            raw.decode("utf-8"),
            object_pairs_hook=_unique_json_object,
            parse_constant=_reject_json_constant,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise EvidenceAdapterError(f"{label} must be unambiguous UTF-8 JSON: {exc}") from None
    if not isinstance(value, dict):
        raise EvidenceAdapterError(f"{label} must be a JSON object")
    return value


def adapt_berkeley_mml_packet(
    packet_path: Path,
    *,
    repository_root: Path,
    revision: str,
    schema_path: Path | None = None,
    return_lineage: bool = False,
) -> dict | tuple[dict, dict]:
    """Map one Berkeley MML packet to v1 without upgrading its evidence status."""
    root = repository_root.resolve()
    packet, relative = _repository_file(root, Path(packet_path), label="MML packet")
    try:
        raw = _read_stable_file(packet, max_bytes=4 * 1024 * 1024, label="MML packet")
    except EvidenceAdapterError:
        raise EvidenceAdapterError("MML packet must be an existing file inside the repository") from None
    if not relative.startswith("mml/"):
        raise EvidenceAdapterError("Berkeley adapter accepts only repository mml/*.json packets")
    if not re.fullmatch(r"[0-9a-fA-F]{40,64}", revision):
        raise EvidenceAdapterError("revision must be a full 40- or 64-character Git commit SHA")

    packet_data = _decode_json_object(raw, "MML packet", limit=4 * 1024 * 1024)
    if packet_data.get("contract") != "first_principles_mml_packet.v1":
        raise EvidenceAdapterError("unsupported Berkeley MML packet contract")
    evidence = packet_data.get("evidence")
    if not isinstance(evidence, dict):
        raise EvidenceAdapterError("MML packet has no evidence provenance")
    source_path = evidence.get("source")
    source_hash = evidence.get("source_sha256")
    if not isinstance(source_path, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", str(source_hash)):
        raise EvidenceAdapterError("MML evidence must declare a source path and SHA-256")
    try:
        source_file, source_relative = _repository_file(root, Path(source_path), label="MML evidence source")
        source_bytes = _read_stable_file(
            source_file, max_bytes=MAX_ADAPTER_JSON_BYTES, label="MML evidence source",
        )
    except (EvidenceAdapterError, OSError, ValueError):
        raise EvidenceAdapterError("MML evidence source is missing or outside the repository") from None
    observed_source_hash = hashlib.sha256(source_bytes).hexdigest()
    if observed_source_hash != source_hash.lower():
        raise EvidenceAdapterError("MML evidence source hash does not match the packet")

    review = packet_data.get("revision_data", {})
    if not isinstance(review, dict):
        raise EvidenceAdapterError("MML packet revision_data must be an object")
    review_status = review.get("review_status")
    claims_allowed = review.get("claims_allowed")
    if not isinstance(review_status, str) or not isinstance(claims_allowed, bool):
        raise EvidenceAdapterError("MML packet is missing its review status or claims_allowed flag")

    slug = packet.stem
    source_uri = f"https://github.com/mehtama1234/berkeley-ee290-scalable-ai-concepts-research/blob/{revision}/{quote(source_path, safe='/')}"
    packet_hash = hashlib.sha256(raw).hexdigest()
    record = {
        "schema_version": "aetherstack.evidence/1.0",
        "record_id": f"berkeley:mml:{slug}",
        "origin": {
            "repository": "https://github.com/mehtama1234/berkeley-ee290-scalable-ai-concepts-research",
            "revision": revision.lower(),
            "path": relative,
        },
        "source": {
            "uri": source_uri,
            "sha256": observed_source_hash,
            "inspection_scope": evidence.get("inspection_scope"),
        },
        "classification": {
            "evidence_class": "proposed",
            "scope_note": "Conceptual MML synthesis. This adapter does not promote its explanation into a measured workload result; human meaning review remains authoritative.",
        },
        "claim": {
            "statement": f"Draft concept: {packet_data.get('title', slug)}. {packet_data.get('question_and_purpose', '')}".strip(),
            "metrics": [],
        },
        "evaluation": {
            "workload": "Not applicable: conceptual MML packet; no matched policy trial is represented.",
            "population": {"submitted": 0, "qualified": None, "description": "No evaluation population recorded."},
            "acceptance_rule": "Not applicable to this conceptual teaching packet.",
            "deadline": {"value": None, "unit": "not_applicable"},
            "cost_attribution": "Not reported; the packet is not a cost measurement.",
        },
        "uncertainty": {
            "method": "not_estimated_for_conceptual_packet",
            "summary": evidence.get("what_proof_does_not_establish", "No quantitative uncertainty estimate is provided."),
            "confidence_level": None,
            "interval": None,
        },
        "decision": {
            "rule": "Not applicable: no policy decision is made by this conceptual packet.",
            "outcome": "not_applicable",
            "reversal_condition": "Not applicable; the packet makes no operational recommendation.",
        },
        "review": {"review_status": review_status, "claims_allowed": claims_allowed},
        "boundaries": [
            f"Adapter input packet SHA-256: {packet_hash}",
            "The MML packet's review state and claims permission are copied without promotion.",
        ],
    }

    contract_path = schema_path or root / "vision/schemas/evidence-record-v1.schema.json"
    try:
        contract = _load_contract(contract_path)
        errors = sorted(
            Draft202012Validator(contract, format_checker=FormatChecker()).iter_errors(record),
            key=lambda error: list(error.absolute_path),
        )
    except EvidenceAdapterError:
        raise
    if errors:
        summary = "; ".join(f"/{'/'.join(map(str, error.absolute_path))}: {error.message}" for error in errors)
        raise EvidenceAdapterError(f"generated record fails pinned schema: {summary}")
    if return_lineage:
        return record, {"inputs": [
            {
                "role": "berkeley_mml_packet",
                "kind": "repository_source",
                "reference": relative,
                "sha256": hashlib.sha256(raw).hexdigest(),
                "revision": revision.lower(),
            },
            {
                "role": "cited_source",
                "kind": "repository_source",
                "reference": source_relative,
                "sha256": observed_source_hash,
                "revision": revision.lower(),
            },
        ]}
    return record


def adapt_signaldesk_signal(
    ledger_path: Path,
    receipt_path: Path,
    signal_id: str,
    *,
    repository_root: Path,
    source_revision: str,
    expected_ledger_sha256: str,
    schema_path: Path | None = None,
    return_lineage: bool = False,
) -> dict | tuple[dict, dict]:
    """Export one imported, hash-pinned Signal Desk signal as a conservative v1 record."""
    root = repository_root.resolve()
    try:
        ledger_file, ledger_relative = _repository_file(root, Path(ledger_path), label="Signal Desk ledger")
        receipt_file, receipt_relative = _repository_file(root, Path(receipt_path), label="Signal Desk receipt")
        ledger_bytes = _read_stable_file(
            ledger_file, max_bytes=MAX_ADAPTER_JSON_BYTES, label="Signal Desk ledger",
        )
        receipt_bytes = _read_stable_file(
            receipt_file, max_bytes=MAX_ADAPTER_RECEIPT_BYTES, label="Signal Desk receipt",
        )
    except (OSError, ValueError, EvidenceAdapterError) as exc:
        raise EvidenceAdapterError(f"cannot read imported Signal Desk ledger and receipt: {exc}") from None
    if len(ledger_bytes) > 32 * 1024 * 1024:
        raise EvidenceAdapterError("Signal Desk ledger exceeds the 32 MiB import limit")
    receipt = _decode_json_object(receipt_bytes, "Signal Desk import receipt", limit=MAX_ADAPTER_RECEIPT_BYTES)
    ledger = _decode_json_object(ledger_bytes, "Signal Desk ledger")
    ledger_hash = hashlib.sha256(ledger_bytes).hexdigest()
    if not re.fullmatch(r"[0-9a-fA-F]{64}", expected_ledger_sha256):
        raise EvidenceAdapterError("expected_ledger_sha256 must contain exactly 64 hexadecimal characters")
    if ledger_hash != expected_ledger_sha256.lower():
        raise EvidenceAdapterError("Signal Desk ledger bytes do not match the pinned expected SHA-256")
    if (
        receipt.get("schema") != "aetherstack.github-evidence-import/1"
        or receipt.get("status") != "content_hash_verified"
        or receipt.get("repository") != "mehtama1234/frontier-signal-atlas"
        or receipt.get("source_path") != "data/signal-ledger.json"
        or receipt.get("local_reference") != ledger_relative
        or receipt.get("sha256") != ledger_hash
    ):
        raise EvidenceAdapterError("Signal Desk ledger does not match its pinned GitHub import receipt")
    try:
        pinned_ledger = parse_pinned_github_source(receipt["source_uri"])
    except (KeyError, EvidenceAdapterError) as exc:
        raise EvidenceAdapterError(f"Signal Desk receipt is not pinned: {exc}") from None
    if pinned_ledger.repository != receipt["repository"] or pinned_ledger.commit != receipt.get("commit"):
        raise EvidenceAdapterError("Signal Desk receipt URI and commit metadata do not agree")
    if not re.fullmatch(r"[0-9a-fA-F]{40,64}", source_revision):
        raise EvidenceAdapterError("source_revision must be a full 40- or 64-character Git commit SHA")
    if ledger.get("version") != "1.0" or not isinstance(ledger.get("signals"), list):
        raise EvidenceAdapterError("unsupported Signal Desk signal-ledger contract")
    if not all(isinstance(item, dict) for item in ledger["signals"]):
        raise EvidenceAdapterError("Signal Desk ledger signals must be objects")
    matches = [item for item in ledger["signals"] if item.get("signal_id") == signal_id]
    if len(matches) != 1:
        raise EvidenceAdapterError("signal ID must identify exactly one Signal Desk entry")
    signal = matches[0]
    reference = signal.get("source")
    declared_hash = signal.get("source_sha256")
    if not isinstance(reference, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", str(declared_hash)):
        raise EvidenceAdapterError("selected Signal Desk entry lacks an exact local source path and SHA-256")
    prefix = "berkeley-ee290-scalable-ai-concepts-research/"
    source_relative = reference[len(prefix):] if reference.startswith(prefix) else reference
    source_path = Path(source_relative)
    if (
        source_path.is_absolute()
        or ".." in source_path.parts
        or not source_path.parts
        or source_relative.startswith(("http://", "https://"))
    ):
        raise EvidenceAdapterError("this adapter currently supports only safe local AetherStack source paths")
    cursor = root
    for part in source_path.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise EvidenceAdapterError("selected Signal Desk source path cannot contain symlinks")
    try:
        source_file, _ = _repository_file(root, source_path, label="Signal Desk cited source")
        source_bytes = _read_stable_file(
            source_file, max_bytes=MAX_ADAPTER_JSON_BYTES, label="Signal Desk cited source",
        )
    except (OSError, ValueError, EvidenceAdapterError):
        raise EvidenceAdapterError("selected Signal Desk source is missing, oversized, or outside the repository") from None
    source_hash = hashlib.sha256(source_bytes).hexdigest()
    if source_hash != declared_hash.lower():
        raise EvidenceAdapterError("Signal Desk selected source hash does not match local source bytes")
    source_uri = (
        "https://github.com/mehtama1234/berkeley-ee290-scalable-ai-concepts-research/blob/"
        f"{source_revision.lower()}/{quote(source_path.as_posix(), safe='/')}"
    )
    direction = signal.get("direction")
    if direction not in {"baseline", "strengthens", "weakens", "triggers_disproof"}:
        raise EvidenceAdapterError("Signal Desk direction is unsupported")
    summary = signal.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        raise EvidenceAdapterError("Signal Desk entry is missing its claim summary")

    record = {
        "schema_version": "aetherstack.evidence/1.0",
        "record_id": f"signaldesk:{signal_id}",
        "origin": {
            "repository": "https://github.com/mehtama1234/frontier-signal-atlas",
            "revision": pinned_ledger.commit,
            "path": pinned_ledger.source_path,
        },
        "source": {
            "uri": source_uri,
            "sha256": source_hash,
            "inspection_scope": "selected_sections_read",
        },
        "classification": {
            "evidence_class": "proposed",
            "scope_note": "Signal Desk direction is not an evidence-class label. The claim remains proposed until the cited source has meaning review; the adapter makes no workload-level measurement claim.",
        },
        "claim": {"statement": summary.strip(), "metrics": []},
        "evaluation": {
            "workload": "Not applicable: this is an evidence signal, not a matched policy trial.",
            "population": {"submitted": 0, "qualified": None, "description": "No decision workload is recorded in this signal."},
            "acceptance_rule": "Not supplied by the signal ledger.",
            "deadline": {"value": None, "unit": "not_reported"},
            "cost_attribution": "Not supplied by the signal ledger.",
        },
        "uncertainty": {
            "method": "not_supplied_by_signal_ledger",
            "summary": "Signal Desk records a direction and falsification note but no uncertainty estimate; the adapter does not calculate one.",
            "confidence_level": None,
            "interval": None,
        },
        "decision": {
            "rule": "Not applicable: the signal direction does not make an AetherStack policy recommendation.",
            "outcome": "not_applicable",
            "reversal_condition": "No operational decision is made; preserve the source falsification note as the next review prompt.",
        },
        "review": {"review_status": "draft_awaiting_meaning_review", "claims_allowed": False},
        "boundaries": [
            f"Signal Desk direction: {direction}; this is not an evidence-class label.",
            f"Signal Desk ledger SHA-256: {ledger_hash}.",
            f"Signal Desk falsification note: {signal.get('falsification_note', 'not supplied')}",
            "Signal Desk signals do not contain Meaning Review status; the adapter conservatively defaults to draft and disables claims.",
        ],
    }
    contract_path = schema_path or root / "vision/schemas/evidence-record-v1.schema.json"
    try:
        contract = _load_contract(contract_path)
        errors = sorted(
            Draft202012Validator(contract, format_checker=FormatChecker()).iter_errors(record),
            key=lambda error: list(error.absolute_path),
        )
    except EvidenceAdapterError:
        raise
    if errors:
        summary = "; ".join(f"/{'/'.join(map(str, error.absolute_path))}: {error.message}" for error in errors)
        raise EvidenceAdapterError(f"generated record fails pinned schema: {summary}")
    if return_lineage:
        return record, {"inputs": [
            {
                "role": "signaldesk_ledger",
                "kind": "imported_github",
                "reference": ledger_relative,
                "sha256": ledger_hash,
                "receipt_reference": receipt_relative,
                "receipt_sha256": hashlib.sha256(receipt_bytes).hexdigest(),
            },
            {
                "role": "cited_source",
                "kind": "repository_source",
                "reference": source_path.as_posix(),
                "sha256": source_hash,
                "revision": source_revision.lower(),
            },
        ]}
    return record


def adapt_imported_mml_packet(
    packet_path: Path,
    packet_receipt_path: Path,
    cited_source_path: Path,
    source_receipt_path: Path,
    *,
    repository_root: Path,
    expected_packet_sha256: str,
    expected_source_sha256: str,
    schema_path: Path | None = None,
    return_lineage: bool = False,
) -> dict | tuple[dict, dict]:
    """Adapt an MML packet from a remote producer using two explicit GitHub receipts."""
    root = repository_root.resolve()

    def read_import(reference: Path, receipt_reference: Path, expected_hash: str, role: str):
        try:
            import_file, relative = _repository_file(root, Path(reference), label="MML import")
            receipt_file, receipt_relative = _repository_file(root, Path(receipt_reference), label="MML receipt")
            content = _read_stable_file(
                import_file, max_bytes=MAX_ADAPTER_JSON_BYTES, label="MML import",
            )
            receipt_bytes = _read_stable_file(
                receipt_file, max_bytes=MAX_ADAPTER_RECEIPT_BYTES, label="MML receipt",
            )
        except (OSError, ValueError, EvidenceAdapterError) as exc:
            raise EvidenceAdapterError(f"cannot read pinned MML import and receipt: {exc}") from None
        receipt = _decode_json_object(receipt_bytes, "MML import receipt", limit=MAX_ADAPTER_RECEIPT_BYTES)
        observed = hashlib.sha256(content).hexdigest()
        if not re.fullmatch(r"[0-9a-fA-F]{64}", expected_hash) or observed != expected_hash.lower():
            raise EvidenceAdapterError("imported MML bytes do not match the expected SHA-256")
        if (
            receipt.get("schema") != "aetherstack.github-evidence-import/1"
            or receipt.get("status") != "content_hash_verified"
            or receipt.get("sha256") != observed
            or receipt.get("local_reference") != relative
        ):
            raise EvidenceAdapterError("MML input does not match its pinned GitHub import receipt")
        try:
            pinned = parse_pinned_github_source(receipt["source_uri"])
        except (KeyError, EvidenceAdapterError) as exc:
            raise EvidenceAdapterError(f"MML import receipt is not pinned: {exc}") from None
        if (
            pinned.repository != receipt.get("repository")
            or pinned.commit != receipt.get("commit")
            or pinned.source_path != receipt.get("source_path")
        ):
            raise EvidenceAdapterError("MML receipt URI and commit metadata do not agree")
        return content, receipt, pinned, {
            "role": role,
            "kind": "imported_github",
            "reference": relative,
            "sha256": observed,
            "receipt_reference": receipt_relative,
            "receipt_sha256": hashlib.sha256(receipt_bytes).hexdigest(),
        }

    packet_bytes, packet_receipt, packet_source, packet_lineage = read_import(
        packet_path, packet_receipt_path, expected_packet_sha256, "mml_packet"
    )
    cited_bytes, cited_receipt, cited_source, cited_lineage = read_import(
        cited_source_path, source_receipt_path, expected_source_sha256, "cited_source"
    )
    if packet_source.repository != cited_source.repository or packet_source.commit != cited_source.commit:
        raise EvidenceAdapterError("MML packet and cited source must come from the same repository commit")
    if packet_source.source_path != packet_receipt.get("source_path"):
        raise EvidenceAdapterError("MML packet receipt path is inconsistent")
    packet = _decode_json_object(packet_bytes, "imported MML packet")
    if packet.get("contract") != "first_principles_mml_packet.v1":
        raise EvidenceAdapterError("unsupported imported MML packet contract")
    evidence = packet.get("evidence")
    if not isinstance(evidence, dict):
        raise EvidenceAdapterError("imported MML packet has no evidence provenance")
    if evidence.get("source") != cited_source.source_path:
        raise EvidenceAdapterError("imported cited source path does not match the packet")
    declared_source_hash = evidence.get("source_sha256")
    if not isinstance(declared_source_hash, str) or not re.fullmatch(r"[0-9a-fA-F]{64}", declared_source_hash):
        raise EvidenceAdapterError("MML packet cited source hash is malformed")
    if declared_source_hash.lower() != expected_source_sha256.lower():
        raise EvidenceAdapterError("imported cited source hash does not match the packet")
    review = packet.get("revision_data", {})
    if not isinstance(review, dict) or not isinstance(review.get("review_status"), str) or not isinstance(review.get("claims_allowed"), bool):
        raise EvidenceAdapterError("imported MML packet is missing its review status or claims_allowed flag")
    repo_url = f"https://github.com/{packet_source.repository}"
    slug = packet_source.repository.split("/")[-1]
    packet_hash = hashlib.sha256(packet_bytes).hexdigest()
    record = {
        "schema_version": "aetherstack.evidence/1.0",
        "record_id": f"{slug}:mml:{Path(packet_source.source_path).stem}",
        "origin": {
            "repository": repo_url,
            "revision": packet_source.commit,
            "path": packet_source.source_path,
        },
        "source": {
            "uri": cited_source.source_uri,
            "sha256": hashlib.sha256(cited_bytes).hexdigest(),
            "inspection_scope": evidence.get("inspection_scope"),
        },
        "classification": {
            "evidence_class": "proposed",
            "scope_note": "Conceptual MML synthesis. The producer's MML review gate remains authoritative; this adapter does not turn the explanation into a measured workload result.",
        },
        "claim": {
            "statement": f"Draft concept: {packet.get('title', Path(packet_source.source_path).stem)}. {packet.get('question_and_purpose', '')}".strip(),
            "metrics": [],
        },
        "evaluation": {
            "workload": "Not applicable: conceptual MML packet; no matched policy trial is represented.",
            "population": {"submitted": 0, "qualified": None, "description": "No evaluation population recorded."},
            "acceptance_rule": "Not applicable to this conceptual teaching packet.",
            "deadline": {"value": None, "unit": "not_applicable"},
            "cost_attribution": "Not reported; the packet is not a cost measurement.",
        },
        "uncertainty": {
            "method": "not_estimated_for_conceptual_packet",
            "summary": evidence.get("what_proof_does_not_establish", "No quantitative uncertainty estimate is provided."),
            "confidence_level": None,
            "interval": None,
        },
        "decision": {
            "rule": "Not applicable: no policy decision is made by this conceptual packet.",
            "outcome": "not_applicable",
            "reversal_condition": "Not applicable; the packet makes no operational recommendation.",
        },
        "review": {
            "review_status": review["review_status"],
            "claims_allowed": review["claims_allowed"],
        },
        "boundaries": [
            f"MML packet SHA-256: {packet_hash}.",
            "The cited source bytes and both imported inputs are SHA-256 verified; the adapter does not independently re-evaluate the source claim.",
            "MML review_status and claims_allowed are copied without promotion.",
        ],
    }
    contract_path = schema_path or root / "vision/schemas/evidence-record-v1.schema.json"
    try:
        contract = _load_contract(contract_path)
        errors = sorted(
            Draft202012Validator(contract, format_checker=FormatChecker()).iter_errors(record),
            key=lambda error: list(error.absolute_path),
        )
    except EvidenceAdapterError:
        raise
    if errors:
        summary = "; ".join(f"/{'/'.join(map(str, error.absolute_path))}: {error.message}" for error in errors)
        raise EvidenceAdapterError(f"generated record fails pinned schema: {summary}")
    if return_lineage:
        return record, {"inputs": [packet_lineage, cited_lineage]}
    return record
