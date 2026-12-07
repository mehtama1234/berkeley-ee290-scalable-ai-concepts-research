import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.verify_operator_preflight_trust_root_pin import verify_pin_file


def _fixture(tmp_path: Path, *, expires_at="2099-01-01T00:00:00Z", ro=True):
    root = tmp_path / "pin-mount"
    root.mkdir(mode=0o700)
    pin = root / "pin.json"
    pin.write_text(json.dumps({
        "schema": "aetherstack.operator-preflight-trust-root-pin/1",
        "purpose": "preflight_report_signature_approval_trust_root",
        "trust_manifest_id": "synthetic-test-only", "trust_manifest_sha256": "a" * 64,
        "approved_by": "Synthetic Operator", "approved_at": "2026-12-01T00:00:00Z",
        "expires_at": expires_at, "approval_reference": "synthetic fixture",
    }))
    pin.chmod(0o400)
    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_text(f"36 25 0:32 / {root} {'ro' if ro else 'rw'},relatime - tmpfs tmpfs ro\n")
    statvfs = lambda _path: SimpleNamespace(f_flag=getattr(os, "ST_RDONLY", 1) if ro else 0)
    return pin, mountinfo, statvfs


def test_verifies_operator_pin_from_read_only_mount(tmp_path):
    pin, mountinfo, statvfs = _fixture(tmp_path)
    result = verify_pin_file(pin, "a" * 64, mountinfo_path=mountinfo, statvfs_fn=statvfs)
    assert result["status"] == "verified_read_only_runtime_pin"
    assert result["mount"]["runtime_read_only"] is True
    assert result["pin_origin_independently_authenticated"] is False


def test_rejects_writable_mount_even_with_matching_pin(tmp_path):
    pin, mountinfo, statvfs = _fixture(tmp_path, ro=False)
    with pytest.raises(ValueError, match="governance_mount_is_writable"):
        verify_pin_file(pin, "a" * 64, mountinfo_path=mountinfo, statvfs_fn=statvfs)


def test_rejects_pin_digest_mismatch_and_expired_pin(tmp_path):
    pin, mountinfo, statvfs = _fixture(tmp_path)
    with pytest.raises(ValueError, match="runtime_preflight_trust_pin_value_mismatch"):
        verify_pin_file(pin, "b" * 64, mountinfo_path=mountinfo, statvfs_fn=statvfs)
    expired_dir = tmp_path / "expired"
    expired_dir.mkdir()
    expired_pin, expired_mountinfo, expired_statvfs = _fixture(
        expired_dir, expires_at="2026-12-05T00:00:00Z",
    )
    with pytest.raises(ValueError, match="preflight_pin_expired"):
        verify_pin_file(expired_pin, "a" * 64, mountinfo_path=expired_mountinfo,
                        statvfs_fn=expired_statvfs)


def test_rejects_symlinked_pin_file(tmp_path):
    pin, mountinfo, statvfs = _fixture(tmp_path)
    link = pin.parent / "linked-pin.json"
    link.symlink_to(pin)
    with pytest.raises(ValueError, match="preflight_pin_symlink_rejected"):
        verify_pin_file(link, "a" * 64, mountinfo_path=mountinfo, statvfs_fn=statvfs)
