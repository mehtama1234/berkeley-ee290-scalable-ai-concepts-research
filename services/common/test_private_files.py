import hashlib
import os

import pytest

from services.common.private_files import (
    FileTooLargeError, hash_file_no_follow, prepare_private_directory,
    list_directory_no_follow,
    open_private_append, prepare_private_file, private_file_exists_no_follow,
    unlink_private_file, write_file_once_no_follow,
)


def test_hash_file_no_follow_returns_digest_and_optional_bytes(tmp_path):
    source = tmp_path / "source.json"
    raw = b'{"evidence":"source-pinned"}\n'
    source.write_bytes(raw)

    digest, size, payload = hash_file_no_follow(source, max_bytes=len(raw), collect_bytes=True)

    assert digest == hashlib.sha256(raw).hexdigest()
    assert size == len(raw)
    assert payload == raw
    assert hash_file_no_follow(source, max_bytes=len(raw))[2] is None


def test_hash_file_no_follow_rejects_symlinked_parent_and_final_file(tmp_path):
    real_directory = tmp_path / "real"
    real_directory.mkdir()
    source = real_directory / "source.json"
    source.write_text("{}")
    outside_file = tmp_path / "outside.json"
    outside_file.write_text("{}")
    parent_link = tmp_path / "parent-link"
    parent_link.symlink_to(real_directory, target_is_directory=True)
    final_link = real_directory / "final-link.json"
    final_link.symlink_to(outside_file)

    with pytest.raises(OSError):
        hash_file_no_follow(parent_link / "source.json", max_bytes=10)
    with pytest.raises(OSError):
        hash_file_no_follow(final_link, max_bytes=10)


def test_hash_file_no_follow_enforces_byte_limit(tmp_path):
    source = tmp_path / "large.json"
    source.write_bytes(b"too large")

    with pytest.raises(FileTooLargeError):
        hash_file_no_follow(source, max_bytes=4)


def test_private_directory_creation_rejects_symlinked_parent(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(real, target_is_directory=True)

    with pytest.raises(OSError):
        prepare_private_directory(alias / "new")
    assert not (real / "new").exists()
    with pytest.raises(ValueError, match="filesystem root"):
        prepare_private_directory(tmp_path.anchor)


def test_directory_listing_is_descriptor_pinned_and_bounded(tmp_path):
    directory = tmp_path / "state"
    directory.mkdir()
    (directory / "one").write_text("one")
    (directory / "two").write_text("two")

    listed = dict(list_directory_no_follow(directory, max_entries=2))
    assert set(listed) == {"one", "two"}
    with pytest.raises(ValueError, match="entry limit"):
        list_directory_no_follow(directory, max_entries=1)
    alias = tmp_path / "alias"
    alias.symlink_to(directory, target_is_directory=True)
    with pytest.raises(OSError):
        list_directory_no_follow(alias, max_entries=2)


def test_exclusive_private_write_is_durable_and_preserves_existing_file(tmp_path):
    target = tmp_path / "private" / "object.json"
    write_file_once_no_follow(target, b"original")

    with pytest.raises(FileExistsError):
        write_file_once_no_follow(target, b"replacement")
    assert target.read_bytes() == b"original"
    assert target.stat().st_mode & 0o777 == 0o600


def test_exclusive_private_write_rejects_symlinked_parent(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(real, target_is_directory=True)

    with pytest.raises(OSError):
        write_file_once_no_follow(alias / "object.json", b"private")
    assert not (real / "object.json").exists()


def test_private_unlink_rejects_symlinks_and_only_removes_pinned_regular_file(tmp_path):
    parent = tmp_path / "private"
    parent.mkdir()
    target = parent / "object.json"
    target.write_bytes(b"private")
    outside = tmp_path / "outside.json"
    outside.write_bytes(b"preserve")
    link = parent / "link.json"
    link.symlink_to(outside)

    assert private_file_exists_no_follow(target)
    assert unlink_private_file(target)
    assert not private_file_exists_no_follow(target)
    with pytest.raises(OSError):
        unlink_private_file(link)
    assert outside.read_bytes() == b"preserve"


def test_private_append_uses_no_follow_parent_descriptors(tmp_path):
    real = tmp_path / "real"
    real.mkdir()
    alias = tmp_path / "alias"
    alias.symlink_to(real, target_is_directory=True)

    with pytest.raises(OSError):
        open_private_append(alias / "trace.log")
    with pytest.raises(OSError):
        prepare_private_file(alias / "trace.log", create=True)
    assert not (real / "trace.log").exists()


@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="FIFO creation is unavailable")
def test_private_append_rejects_non_regular_final_entry(tmp_path):
    queue = tmp_path / "queue"
    queue.mkdir()
    fifo = queue / "queue.jsonl"
    os.mkfifo(fifo)

    with pytest.raises(OSError):
        open_private_append(fifo)
    with pytest.raises(ValueError, match="not a regular file"):
        prepare_private_file(fifo, create=False)
