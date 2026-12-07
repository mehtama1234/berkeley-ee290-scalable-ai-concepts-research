"""Generate the static snapshot and browser implementation from canonical sources."""
import json
import os
import stat
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from pscript import py2js
from app.backend import equations
from app.backend.loaders import ROOT, Repository
from app.backend.schemas import LABS
from app.backend.federated_report import build_federated_report
from services.common.private_files import hash_file_no_follow, open_private_directory


MAX_STATIC_SOURCE_BYTES = 64 * 1024 * 1024


def _read_source(path: Path, *, max_bytes: int = MAX_STATIC_SOURCE_BYTES) -> bytes:
    try:
        _, _, content = hash_file_no_follow(path, max_bytes=max_bytes, collect_bytes=True)
    except (OSError, ValueError) as exc:
        raise ValueError(f"static export source is unsafe, unstable, or oversized: {path}: {exc}") from None
    if content is None:
        raise ValueError(f"static export source could not be read: {path}")
    return content


def _atomic_write_at(directory_fd: int, name: str, content: bytes) -> None:
    if not name or name in {".", ".."} or "/" in name or "\x00" in name:
        raise ValueError("static export destination name is unsafe")
    try:
        existing = os.stat(name, dir_fd=directory_fd, follow_symlinks=False)
    except FileNotFoundError:
        existing = None
    if existing is not None and not stat.S_ISREG(existing.st_mode):
        raise ValueError(f"static export destination is a symlink or non-regular file: {name}")
    temporary_name = f".{name}.{uuid.uuid4().hex}.tmp"
    temporary_created = False
    try:
        descriptor = os.open(
            temporary_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
            0o644, dir_fd=directory_fd,
        )
        temporary_created = True
        with os.fdopen(descriptor, "wb") as handle:
            os.fchmod(handle.fileno(), 0o644)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, name, src_dir_fd=directory_fd, dst_dir_fd=directory_fd)
        temporary_created = False
        os.fsync(directory_fd)
    finally:
        if temporary_created:
            try:
                os.unlink(temporary_name, dir_fd=directory_fd)
            except FileNotFoundError:
                pass


def export(*, root: Path = ROOT, repository=None):
    repo = repository or Repository()
    if repo.errors:
        raise ValueError(f"Integrity failure: {repo.errors}")
    root = Path(root).resolve()
    frontend = root / "app/frontend"
    data = frontend / "public/static-data"
    bundles = {"health": repo.health, "papers": repo.papers_result(), "vision-planes": repo.vision,
               "findings-summary": repo.findings, "mml": {"packets": repo.summaries, "drive_url": repo.drive_url},
               "evidence-federated-report": build_federated_report(repository_root=root,
                                                                    records_dir=root / "data/exports/federated-evidence"),
               "labs": {key: {"report": repo.labs[key], "fields": cls.model_json_schema()["properties"]}
                        for key, cls in LABS.items()}}
    bundles.update({"mml-" + slug: packet for slug, packet in repo.packets.items()})
    descriptors = []
    try:
        data_fd = open_private_directory(data, create=True)
        descriptors.append(data_fd)
        documents_fd = open_private_directory(data / "documents", create=True)
        descriptors.append(documents_fd)
        api_fd = open_private_directory(frontend / "src/api", create=True)
        descriptors.append(api_fd)
    except BaseException:
        for descriptor in reversed(descriptors):
            os.close(descriptor)
        raise
    try:
        for name, value in bundles.items():
            _atomic_write_at(
                data_fd, name + ".json",
                json.dumps(value, ensure_ascii=False).encode("utf-8"),
            )
        for name, path in repo.documents.items():
            _atomic_write_at(documents_fd, name, _read_source(path))
        equations_source = _read_source(Path(equations.__file__), max_bytes=4 * 1024 * 1024)
        compiled = py2js(equations_source.decode("utf-8"))
        javascript = "\n".join(line.rstrip() for line in str(compiled).splitlines())
        _atomic_write_at(
            api_fd, "equations.js",
            (javascript + "\nexport { scenario, flywheel };\n").encode("utf-8"),
        )
    finally:
        for descriptor in reversed(descriptors):
            os.close(descriptor)


if __name__ == "__main__":
    export()
