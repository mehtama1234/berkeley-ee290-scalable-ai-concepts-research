"""Load independently pinned, tenant-scoped feedback-anchor observer config."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from jsonschema import Draft202012Validator, FormatChecker

from scripts.decision_review_registry_checkpoint import read_file, MAX_BYTES, MAX_KEY_BYTES
from services.audit_retention.registry import ProviderAdapterRegistry
from services.common.strict_json import decode_unique_json

ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = ROOT / "vision/schemas/provider-feedback-anchor-observer-config-v1.schema.json"
SHA256 = re.compile(r"^[0-9a-f]{64}$")
MAX_CONFIG_BYTES = 256 * 1024


@dataclass(frozen=True)
class FeedbackAnchorObserver:
    tenant_namespace: str
    provider_id: str
    registry: ProviderAdapterRegistry
    custodian_public_key_path: Path
    custodian_public_key_sha256: str
    expected_latest_anchor_sha256: str
    provider_receipt_public_key_path: Path
    transition_key_inputs: dict | None

    def observe(self, actor_id: str, provider_id: str, anchor_json: str,
                previous_anchor_json: str | None, key_transition_json: str | None,
                *, now=None) -> dict:
        import json
        import os
        import tempfile

        if provider_id != self.provider_id:
            raise PermissionError("provider_id_not_configured_for_tenant")
        values = {"anchor.json": anchor_json}
        if previous_anchor_json is not None:
            values["previous-anchor.json"] = previous_anchor_json
        if key_transition_json is not None:
            values["key-transition.json"] = key_transition_json
        for value in values.values():
            if not isinstance(value, str) or len(value.encode("utf-8")) > 16 * 1024 * 1024:
                raise ValueError("feedback_anchor_observation_artifact_too_large")
            parsed = decode_unique_json(value)
            if not isinstance(parsed, dict):
                raise ValueError("feedback_anchor_observation_artifact_must_be_object")
        with tempfile.TemporaryDirectory(prefix="aetherstack-feedback-anchor-observe-") as directory:
            os.chmod(directory, 0o700)
            paths = {}
            for name, value in values.items():
                path = Path(directory) / name
                path.write_text(value, encoding="utf-8")
                os.chmod(path, 0o600)
                paths[name] = path
            return self.registry.observe_feedback_anchor(
                provider_id, paths["anchor.json"], self.custodian_public_key_path,
                self.custodian_public_key_sha256, self.expected_latest_anchor_sha256,
                self.provider_receipt_public_key_path,
                previous_anchor_path=paths.get("previous-anchor.json"),
                key_transition_path=paths.get("key-transition.json"),
                transition_key_inputs=self.transition_key_inputs,
                actor_id=actor_id, now=now,
            )


def _safe_file(root: Path, reference: str, max_bytes: int) -> tuple[Path, bytes]:
    relative = PurePosixPath(reference)
    if (not reference or "\\" in reference or relative.is_absolute()
            or any(part in ("", ".", "..") for part in relative.parts)):
        raise ValueError("provider_observer_config_path_invalid")
    path = root
    for part in relative.parts:
        path = path / part
        if path.is_symlink():
            raise ValueError("provider_observer_config_symlink_rejected")
    raw = read_file(path, max_bytes)
    return path, raw


def load_feedback_anchor_observers(config_path: Path, expected_config_sha256: str,
                                   provider_registries: dict[str, ProviderAdapterRegistry]) -> dict[str, FeedbackAnchorObserver]:
    config_raw = read_file(config_path, MAX_CONFIG_BYTES)
    if not SHA256.fullmatch(expected_config_sha256) or hashlib.sha256(config_raw).hexdigest() != expected_config_sha256:
        raise ValueError("provider_observer_config_pin_mismatch")
    config = decode_unique_json(config_raw.decode("utf-8"))
    schema = decode_unique_json(SCHEMA_PATH.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(config)
    root = Path(config_path).parent.resolve(strict=True)
    observers: dict[str, FeedbackAnchorObserver] = {}
    for item in config["tenants"]:
        namespace = item["tenant_namespace"]
        if namespace in observers:
            raise ValueError("provider_observer_tenant_duplicate")
        registry = provider_registries.get(item["provider_id"])
        if registry is None or not registry.enabled or not registry.has_provider(item["provider_id"]):
            raise ValueError("provider_observer_adapter_not_registered")
        if registry.acceptance_sha256 != item["acceptance_sha256"]:
            raise ValueError("provider_observer_acceptance_pin_mismatch")
        custodian_path, custodian_raw = _safe_file(root, item["custodian_public_key"], MAX_KEY_BYTES)
        if hashlib.sha256(custodian_raw).hexdigest() != item["custodian_public_key_sha256"]:
            raise ValueError("provider_observer_custodian_key_pin_mismatch")
        provider_path, _ = _safe_file(root, item["provider_receipt_public_key"], MAX_KEY_BYTES)
        registry.verify_provider_receipt_public_key(item["provider_id"], provider_path)
        transition_inputs = None
        if item.get("transition_keys") is not None:
            previous_path, previous_raw = _safe_file(root, item["transition_keys"]["previous_public_key"], MAX_KEY_BYTES)
            reviewer_path, reviewer_raw = _safe_file(root, item["transition_keys"]["reviewer_public_key"], MAX_KEY_BYTES)
            if hashlib.sha256(previous_raw).hexdigest() != item["transition_keys"]["previous_public_key_sha256"]:
                raise ValueError("provider_observer_previous_key_pin_mismatch")
            if hashlib.sha256(reviewer_raw).hexdigest() != item["transition_keys"]["reviewer_public_key_sha256"]:
                raise ValueError("provider_observer_reviewer_key_pin_mismatch")
            transition_inputs = {
                "previous_public_key_path": previous_path,
                "previous_public_key_sha256": item["transition_keys"]["previous_public_key_sha256"],
                "successor_public_key_path": custodian_path,
                "successor_public_key_sha256": item["custodian_public_key_sha256"],
                "reviewer_public_key_path": reviewer_path,
                "reviewer_public_key_sha256": item["transition_keys"]["reviewer_public_key_sha256"],
                "expected_transition_sha256": item["transition_keys"]["expected_transition_sha256"],
            }
        observers[namespace] = FeedbackAnchorObserver(
            tenant_namespace=namespace, provider_id=item["provider_id"], registry=registry,
            custodian_public_key_path=custodian_path,
            custodian_public_key_sha256=item["custodian_public_key_sha256"],
            expected_latest_anchor_sha256=item["expected_latest_anchor_sha256"],
            provider_receipt_public_key_path=provider_path,
            transition_key_inputs=transition_inputs,
        )
    return observers


def configure_feedback_anchor_observers(app, config_path: Path, expected_config_sha256: str,
                                        provider_registries: dict[str, ProviderAdapterRegistry]) -> None:
    """Explicit startup hook for a deployment-owned adapter integration."""
    if getattr(getattr(app, "state", None), "feedback_anchor_observers", None) != {}:
        raise ValueError("provider_observer_runtime_not_empty")
    app.state.feedback_anchor_observers = load_feedback_anchor_observers(
        config_path, expected_config_sha256, provider_registries)
