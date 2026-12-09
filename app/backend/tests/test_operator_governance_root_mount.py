import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.check_operator_governance_root_mount import inspect_root


def test_team_startup_root_mount_preflight_requires_private_readonly_directory(tmp_path):
    root = tmp_path / "operator-governance"
    root.mkdir(mode=0o700)
    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_text(f"36 25 0:32 / {root} ro,nosuid - tmpfs tmpfs ro\n")
    result = inspect_root(root, mountinfo_path=mountinfo,
                          statvfs_fn=lambda _path: SimpleNamespace(f_flag=os.ST_RDONLY))
    assert result["mount_verified_read_only"] is True
    assert result["production_readiness"] is False
    with pytest.raises(ValueError, match="runtime_filesystem_reports_writable"):
        inspect_root(root, mountinfo_path=mountinfo,
                     statvfs_fn=lambda _path: SimpleNamespace(f_flag=0))


def test_team_startup_root_mount_preflight_rejects_public_permissions(tmp_path):
    root = tmp_path / "operator-governance"
    root.mkdir(mode=0o755)
    root.chmod(0o755)
    mountinfo = tmp_path / "mountinfo"
    mountinfo.write_text(f"36 25 0:32 / {root} ro,nosuid - tmpfs tmpfs ro\n")
    with pytest.raises(ValueError, match="permissions_too_open"):
        inspect_root(root, mountinfo_path=mountinfo,
                     statvfs_fn=lambda _path: SimpleNamespace(f_flag=os.ST_RDONLY))
