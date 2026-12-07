import json
from datetime import datetime, timedelta, timezone

import pytest

from services.audit_retention.external_sink import (
    prepare_sink_write_intent,
    submit_sink_write_intent,
)
from test_external_audit_sink import _fixture, _receipt
from services.audit_retention.provider_adapter_checkpoint import verify_provider_adapter_audit_export_bytes


class _ResponseLossSink:
    sink_id = "synthetic-archive"

    def __init__(self, key, checkpoint_sha, now):
        self.key = key
        self.checkpoint_sha = checkpoint_sha
        self.now = now
        self.responses = {}
        self.calls = 0
        self.remote_commits = 0
        self.lose_next_response = True
        self.objects = {}

    def store(self, export_bytes, write_challenge):
        self.calls += 1
        if write_challenge not in self.responses:
            self.remote_commits += 1
            self.objects["archive://synthetic/audit/receipt-001"] = export_bytes
            self.responses[write_challenge] = _receipt(self.key, challenge=write_challenge,
                export=export_bytes, checkpoint_sha256=self.checkpoint_sha, now=self.now)
        if self.lose_next_response:
            self.lose_next_response = False
            raise TimeoutError("remote commit succeeded; response was lost")
        return self.responses[write_challenge]

    def readback(self, object_identity):
        return self.objects[object_identity]


def _submit(intent_path, receipt_path, sink, cp_public, cp_pin, receipt_public, receipt_pin, now,
            max_retry_age=timedelta(days=7)):
    return submit_sink_write_intent(intent_path, receipt_path, sink,
        expected_sink_id="synthetic-archive", checkpoint_public_key_path=cp_public,
        expected_checkpoint_public_key_sha256=cp_pin, receipt_public_key_path=receipt_public,
        expected_receipt_public_key_sha256=receipt_pin,
        minimum_retention=timedelta(days=30), maximum_retry_age=max_retry_age, now=now)


def test_prepared_intent_retries_same_challenge_after_lost_response(tmp_path):
    now = datetime.now(timezone.utc)
    export, cp_public, cp_pin, receipt_key, receipt_public, receipt_pin = _fixture(tmp_path, now=now)
    cp_sha = verify_provider_adapter_audit_export_bytes(export, cp_public, cp_pin)["checkpoint_sha256"]
    sink = _ResponseLossSink(receipt_key, cp_sha, now)
    intent_path = tmp_path / "private" / "pending-write.json"
    receipt_path = tmp_path / "private" / "write-receipt.json"
    prepared = prepare_sink_write_intent(intent_path, export, sink_id=sink.sink_id,
        checkpoint_public_key_path=cp_public, expected_checkpoint_public_key_sha256=cp_pin,
        now=now - timedelta(seconds=3))
    assert prepared["write_intent_created"] is True and prepared["network_called"] is False
    assert intent_path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(ValueError, match="retry_same_intent"):
        _submit(intent_path, receipt_path, sink, cp_public, cp_pin, receipt_public, receipt_pin,
            now + timedelta(minutes=15))
    result = _submit(intent_path, receipt_path, sink, cp_public, cp_pin, receipt_public, receipt_pin,
        now + timedelta(minutes=15))
    assert result["sink_write_receipt_verified"] is True
    assert result["receipt_evidence_saved"] is True
    assert result["exact_readback_bytes_match"] is True
    assert result["external_durability_verified"] is False
    assert result["receipt_acknowledgement_fresh_at_verification"] is False
    assert sink.calls == 2 and sink.remote_commits == 1
    assert receipt_path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(ValueError, match="receipt_output_already_exists"):
        _submit(intent_path, receipt_path, sink, cp_public, cp_pin, receipt_public, receipt_pin,
            now + timedelta(minutes=15))
    assert sink.calls == 2


def test_tampered_intent_is_rejected_before_sink_io(tmp_path):
    now = datetime.now(timezone.utc)
    export, cp_public, cp_pin, receipt_key, receipt_public, receipt_pin = _fixture(tmp_path, now=now)
    cp_sha = verify_provider_adapter_audit_export_bytes(export, cp_public, cp_pin)["checkpoint_sha256"]
    sink = _ResponseLossSink(receipt_key, cp_sha, now)
    intent_path = tmp_path / "private" / "pending-write.json"
    receipt_path = tmp_path / "private" / "write-receipt.json"
    prepare_sink_write_intent(intent_path, export, sink_id=sink.sink_id,
        checkpoint_public_key_path=cp_public, expected_checkpoint_public_key_sha256=cp_pin, now=now)
    intent = json.loads(intent_path.read_text())
    intent["sink_id"] = "other-sink"
    intent_path.write_text(json.dumps(intent))
    with pytest.raises(ValueError, match="intent_digest_mismatch"):
        _submit(intent_path, receipt_path, sink, cp_public, cp_pin, receipt_public, receipt_pin, now)
    assert sink.calls == 0 and sink.remote_commits == 0


def test_expired_retry_window_fails_before_sink_io(tmp_path):
    now = datetime.now(timezone.utc)
    export, cp_public, cp_pin, receipt_key, receipt_public, receipt_pin = _fixture(tmp_path, now=now)
    cp_sha = verify_provider_adapter_audit_export_bytes(export, cp_public, cp_pin)["checkpoint_sha256"]
    sink = _ResponseLossSink(receipt_key, cp_sha, now)
    intent_path = tmp_path / "private" / "pending-write.json"
    receipt_path = tmp_path / "private" / "write-receipt.json"
    prepare_sink_write_intent(intent_path, export, sink_id=sink.sink_id,
        checkpoint_public_key_path=cp_public, expected_checkpoint_public_key_sha256=cp_pin, now=now)
    with pytest.raises(ValueError, match="intent_retry_window_expired"):
        _submit(intent_path, receipt_path, sink, cp_public, cp_pin, receipt_public, receipt_pin,
            now + timedelta(hours=2), max_retry_age=timedelta(hours=1))
    assert sink.calls == 0 and sink.remote_commits == 0
