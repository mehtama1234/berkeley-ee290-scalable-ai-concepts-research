from pathlib import Path

import pytest

from scripts.safe_artifact import atomic_write_artifact


def test_atomic_artifact_write_replaces_regular_file_and_rejects_symlink(tmp_path):
    destination = tmp_path / "nested/record.json"
    atomic_write_artifact(destination, b"first")
    atomic_write_artifact(destination, b"second")
    assert destination.read_bytes() == b"second"
    assert destination.stat().st_mode & 0o777 == 0o644

    external = tmp_path / "external.json"
    external.write_bytes(b"preserve")
    destination.unlink()
    destination.symlink_to(external)
    with pytest.raises(ValueError, match="symlink or non-regular"):
        atomic_write_artifact(destination, b"overwrite")
    assert external.read_bytes() == b"preserve"


def test_atomic_artifact_write_rejects_symlinked_parent(tmp_path):
    external = tmp_path / "external"
    external.mkdir()
    parent_link = tmp_path / "linked"
    parent_link.symlink_to(external, target_is_directory=True)

    with pytest.raises(OSError):
        atomic_write_artifact(parent_link / "record.json", b"data")
    assert list(external.iterdir()) == []
