import os
from pathlib import Path

from scripts.check_private_evidence_root import inspect_private_evidence_root, main as preflight_main
from app.backend.main import require_private_evidence_root_ready


def _private_root(path: Path) -> Path:
    path.mkdir(parents=True)
    path.chmod(0o700)
    return path


def _mountinfo(path: Path, options: str = "rw,relatime", super_options: str = "rw") -> Path:
    mountinfo = path.parent / "mountinfo"
    mountinfo.write_text(
        f"41 25 8:1 / {path} {options} - ext4 /dev/fake {super_options}\n",
        encoding="utf-8",
    )
    return mountinfo


def test_preflight_checks_owner_only_root_and_removes_write_probe(tmp_path):
    root = _private_root(tmp_path / "private-evidence")
    result = inspect_private_evidence_root(root, mountinfo_path=_mountinfo(root))

    assert result["status"] == "ready"
    assert result["checks"]["no_follow_directory"]["status"] == "passed"
    assert result["checks"]["owner_matches_process"] == {
        "status": "passed", "uid": os.geteuid(),
    }
    assert result["checks"]["owner_only_permissions"]["mode"] == "0700"
    assert result["checks"]["write_probe"] == {"status": "passed", "cleanup_verified": True}
    assert result["checks"]["mount"]["is_mount_point"] is True
    assert list(root.iterdir()) == []


def test_preflight_blocks_broad_permissions_without_writing(tmp_path):
    root = _private_root(tmp_path / "private-evidence")
    root.chmod(0o750)

    result = inspect_private_evidence_root(root, mountinfo_path=_mountinfo(root))

    assert result["status"] == "blocked"
    assert result["checks"]["owner_only_permissions"]["status"] == "blocked"
    assert result["checks"]["write_probe"]["status"] == "not_run_permissions_blocked"
    assert list(root.iterdir()) == []


def test_preflight_blocks_symlinked_and_missing_roots(tmp_path):
    target = _private_root(tmp_path / "target")
    alias = tmp_path / "private-evidence-link"
    alias.symlink_to(target, target_is_directory=True)

    linked = inspect_private_evidence_root(alias)
    missing = inspect_private_evidence_root(tmp_path / "missing")

    assert linked["status"] == "blocked"
    assert linked["checks"]["no_follow_directory"]["status"] == "blocked"
    assert missing["status"] == "blocked"
    assert missing["checks"]["no_follow_directory"]["status"] == "blocked"
    assert list(target.iterdir()) == []


def test_preflight_blocks_read_only_mount_before_probe(tmp_path):
    root = _private_root(tmp_path / "private-evidence")
    result = inspect_private_evidence_root(
        root, mountinfo_path=_mountinfo(root, options="ro,relatime", super_options="ro"),
    )

    assert result["status"] == "blocked"
    assert result["checks"]["mount"]["read_only"] is True
    assert result["checks"]["write_probe"]["status"] == "blocked_read_only_mount"
    assert list(root.iterdir()) == []


def test_preflight_blocks_root_owned_by_another_uid(tmp_path, monkeypatch):
    root = _private_root(tmp_path / "private-evidence")
    uid = os.geteuid()
    monkeypatch.setattr(os, "geteuid", lambda: uid + 1)

    result = inspect_private_evidence_root(root, mountinfo_path=_mountinfo(root))

    assert result["status"] == "blocked"
    assert result["checks"]["owner_matches_process"]["status"] == "blocked"
    assert result["checks"]["write_probe"]["status"] == "not_run_permissions_blocked"
    assert list(root.iterdir()) == []


def test_preflight_blocks_group_writable_parent_without_probe(tmp_path):
    parent = tmp_path / "unsafe-parent"
    parent.mkdir(mode=0o700)
    parent.chmod(0o770)
    root = _private_root(parent / "private-evidence")

    result = inspect_private_evidence_root(root, mountinfo_path=_mountinfo(root))

    assert result["status"] == "blocked"
    assert result["checks"]["parent_directories"]["status"] == "blocked"
    assert str(parent) in result["checks"]["parent_directories"]["unsafe_paths"]
    assert result["checks"]["write_probe"]["status"] == "not_run_permissions_blocked"
    assert list(root.iterdir()) == []


def test_team_mode_startup_requires_ready_private_root(tmp_path):
    root = _private_root(tmp_path / "private-evidence")
    require_private_evidence_root_ready("oidc_api", root)

    root.chmod(0o750)
    try:
        require_private_evidence_root_ready("oidc_api", root)
    except RuntimeError as exc:
        assert "private evidence root preflight blocked" in str(exc)
        assert "owner_only_permissions" in str(exc)
    else:
        raise AssertionError("team-mode startup accepted an unsafe private root")


def test_local_startup_does_not_require_team_private_root(tmp_path):
    require_private_evidence_root_ready("local", tmp_path / "missing")


def test_summary_output_omits_root_path_and_owner_ids(tmp_path, capsys):
    root = _private_root(tmp_path / "private-evidence")
    assert preflight_main(["--root", str(root), "--summary"]) == 0
    output = capsys.readouterr().out
    assert str(root) not in output
    assert "uid" not in output
    assert '"status": "ready"' in output
