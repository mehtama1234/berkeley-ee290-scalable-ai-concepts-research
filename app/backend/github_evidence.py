"""Import immutable GitHub file references into the local evidence store."""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from services.common.private_files import open_private_directory

MAX_SOURCE_BYTES = 32 * 1024 * 1024
_COMMIT = re.compile(r"^(?:[0-9a-fA-F]{40}|[0-9a-fA-F]{64})$")
_REPOSITORY_PART = re.compile(r"^[A-Za-z0-9_.-]{1,100}$")


class GitHubEvidenceError(ValueError):
    """Safe, user-facing failure while validating or importing a pinned source."""


@dataclass(frozen=True)
class PinnedGitHubSource:
    source_uri: str
    repository: str
    commit: str
    source_path: str
    raw_url: str


def parse_pinned_github_source(source_uri: str) -> PinnedGitHubSource:
    """Accept only HTTPS blob/raw URLs with a full immutable commit ID."""
    parts = urlsplit(source_uri)
    if (
        parts.scheme != "https"
        or parts.username
        or parts.password
        or parts.port is not None
        or parts.query
        or parts.fragment
    ):
        raise GitHubEvidenceError("source must be a credential-free HTTPS pinned GitHub file URL")

    segments = [unquote(segment) for segment in parts.path.split("/") if segment]
    if parts.hostname == "github.com":
        if len(segments) < 5 or segments[2] != "blob":
            raise GitHubEvidenceError("expected https://github.com/OWNER/REPO/blob/FULL_COMMIT/PATH")
        owner, repository, _, commit, *path_segments = segments
    elif parts.hostname == "raw.githubusercontent.com":
        if len(segments) < 4:
            raise GitHubEvidenceError("expected a pinned raw.githubusercontent.com file URL")
        owner, repository, commit, *path_segments = segments
    else:
        raise GitHubEvidenceError("only github.com blob and raw.githubusercontent.com sources are supported")

    if not _REPOSITORY_PART.fullmatch(owner) or not _REPOSITORY_PART.fullmatch(repository):
        raise GitHubEvidenceError("GitHub owner and repository names contain unsupported characters")
    if not _COMMIT.fullmatch(commit):
        raise GitHubEvidenceError("branch names and tags are not immutable; provide the full commit SHA")
    if not path_segments or any(segment in {".", ".."} or "\\" in segment for segment in path_segments):
        raise GitHubEvidenceError("source path must be a safe repository-relative file path")

    commit = commit.lower()
    source_path = "/".join(path_segments)
    encoded_path = "/".join(quote(segment, safe="-._~") for segment in path_segments)
    repository_id = f"{owner}/{repository}"
    raw_url = f"https://raw.githubusercontent.com/{repository_id}/{commit}/{encoded_path}"
    return PinnedGitHubSource(source_uri, repository_id, commit, source_path, raw_url)


class _RestrictedGitHubRedirects(HTTPRedirectHandler):
    """Follow redirects only within the fixed raw GitHub host."""

    def redirect_request(self, request, fp, code, message, headers, new_url):
        parts = urlsplit(new_url)
        if parts.scheme != "https" or parts.hostname != "raw.githubusercontent.com" or parts.port is not None:
            return None
        return super().redirect_request(request, fp, code, message, headers, new_url)


def _fetch_github_bytes(raw_url: str, token: str | None = None, timeout: float = 5.0) -> bytes:
    request = Request(raw_url, headers={"User-Agent": "AetherStack-Evidence-Importer/1.0"})
    if token:
        request.add_header("Authorization", f"Bearer {token}")
    opener = build_opener(_RestrictedGitHubRedirects())
    try:
        with opener.open(request, timeout=timeout) as response:
            data = response.read(MAX_SOURCE_BYTES + 1)
    except HTTPError as exc:
        raise GitHubEvidenceError(f"GitHub source unavailable (HTTP {exc.code})") from None
    except (URLError, TimeoutError, OSError):
        raise GitHubEvidenceError("GitHub source unavailable or request timed out") from None
    if len(data) > MAX_SOURCE_BYTES:
        raise GitHubEvidenceError("source exceeds the 32 MiB import limit")
    return data


def _read_at(directory_fd: int, name: str, *, max_bytes: int) -> bytes | None:
    try:
        descriptor = os.open(
            name, os.O_RDONLY | os.O_NOFOLLOW | getattr(os, "O_NONBLOCK", 0), dir_fd=directory_fd,
        )
    except FileNotFoundError:
        return None
    except OSError as exc:
        raise GitHubEvidenceError("existing evidence-store entry is unsafe or unreadable") from exc
    try:
        before = os.fstat(descriptor)
        if not stat.S_ISREG(before.st_mode):
            raise GitHubEvidenceError("existing evidence-store entry is not a regular file")
        if before.st_size > max_bytes:
            raise GitHubEvidenceError("existing evidence-store entry exceeds the source size limit")
        content = bytearray()
        while len(content) <= max_bytes:
            chunk = os.read(descriptor, min(1024 * 1024, max_bytes + 1 - len(content)))
            if not chunk:
                break
            content.extend(chunk)
        after = os.fstat(descriptor)
        if len(content) > max_bytes:
            raise GitHubEvidenceError("existing evidence-store entry exceeds the source size limit")
        if (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (
            after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns
        ) or len(content) != after.st_size:
            raise GitHubEvidenceError("existing evidence-store entry changed while being read")
        return bytes(content)
    finally:
        os.close(descriptor)


def _write_temp_at(directory_fd: int, name: str, data: bytes) -> str:
    temporary_name = f".evidence-import-{uuid.uuid4().hex}.tmp"
    descriptor = os.open(
        temporary_name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
        0o600, dir_fd=directory_fd,
    )
    try:
        with os.fdopen(descriptor, "wb") as temp:
            os.fchmod(temp.fileno(), 0o600)
            temp.write(data)
            temp.flush()
            os.fsync(temp.fileno())
    except BaseException:
        try:
            os.unlink(temporary_name, dir_fd=directory_fd)
        except OSError:
            pass
        raise
    return temporary_name


def _atomic_create_at(directory_fd: int, name: str, data: bytes) -> None:
    temporary_name = _write_temp_at(directory_fd, name, data)
    try:
        os.link(
            temporary_name, name, src_dir_fd=directory_fd, dst_dir_fd=directory_fd,
            follow_symlinks=False,
        )
        os.fsync(directory_fd)
    finally:
        try:
            os.unlink(temporary_name, dir_fd=directory_fd)
        except FileNotFoundError:
            pass


def import_pinned_github_source(
    source_uri: str,
    expected_sha256: str,
    *,
    repository_root: Path,
    evidence_root: Path | None = None,
    token: str | None = None,
    fetcher: Callable[[str, str | None], bytes] | None = None,
) -> dict:
    source = parse_pinned_github_source(source_uri)
    expected = expected_sha256.lower()
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        raise GitHubEvidenceError("expected_sha256 must contain exactly 64 hexadecimal characters")

    root = Path(repository_root).resolve()
    requested_evidence_root = Path(evidence_root) if evidence_root is not None else root / "data/evidence/imported-github"
    if ".." in requested_evidence_root.parts:
        raise GitHubEvidenceError("destination must stay inside data/evidence")
    requested_evidence_root = Path(os.path.abspath(
        requested_evidence_root if requested_evidence_root.is_absolute() else root / requested_evidence_root
    ))
    allowed_root = root / "data/evidence"
    try:
        requested_evidence_root.relative_to(allowed_root)
    except ValueError:
        raise GitHubEvidenceError("destination must stay inside data/evidence") from None

    fetch = fetcher or (lambda url, auth: _fetch_github_bytes(url, auth))
    content = fetch(source.raw_url, token)
    observed = hashlib.sha256(content).hexdigest()
    if observed != expected:
        raise GitHubEvidenceError(f"source hash mismatch (observed SHA-256 {observed})")

    shard = requested_evidence_root / expected[:2]
    object_name = f"sha256-{expected}.blob"
    receipt_name = f"sha256-{expected}.provenance.json"
    try:
        shard_fd = open_private_directory(shard, create=True)
    except (OSError, ValueError) as exc:
        raise GitHubEvidenceError("destination path cannot contain symlinks or unsafe directories") from exc
    try:
        existing = _read_at(shard_fd, object_name, max_bytes=MAX_SOURCE_BYTES)
        if existing is not None:
            if hashlib.sha256(existing).hexdigest() != expected:
                raise GitHubEvidenceError("existing evidence file is corrupt; refusing to overwrite it")
        else:
            try:
                _atomic_create_at(shard_fd, object_name, content)
            except FileExistsError:
                existing = _read_at(shard_fd, object_name, max_bytes=MAX_SOURCE_BYTES)
                if existing is None or hashlib.sha256(existing).hexdigest() != expected:
                    raise GitHubEvidenceError("evidence object changed during publication") from None

        relative_path = (shard / object_name).relative_to(root).as_posix()
        receipt = {
            "schema": "aetherstack.github-evidence-import/1",
            "status": "content_hash_verified",
            "source_uri": source.source_uri,
            "repository": source.repository,
            "commit": source.commit,
            "source_path": source.source_path,
            "sha256": observed,
            "local_reference": relative_path,
            "imported_at": datetime.now(timezone.utc).isoformat(),
        }
        existing_receipt = _read_at(shard_fd, receipt_name, max_bytes=1024 * 1024)
        if existing_receipt is not None:
            try:
                prior = json.loads(existing_receipt.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                raise GitHubEvidenceError("existing evidence receipt is invalid; refusing to replace provenance") from None
            identity_fields = (
                "schema", "status", "source_uri", "repository", "commit", "source_path", "sha256", "local_reference",
            )
            if not isinstance(prior, dict) or any(prior.get(key) != receipt[key] for key in identity_fields):
                raise GitHubEvidenceError(
                    "existing evidence receipt describes a different source; refusing to replace provenance"
                )
            # A repeat import of the same pinned source is idempotent. Keep its
            # original receipt and timestamp so a content-address collision cannot
            # silently erase which source was first recorded for these bytes.
            receipt = prior
        else:
            receipt_bytes = (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode()
            try:
                _atomic_create_at(shard_fd, receipt_name, receipt_bytes)
            except FileExistsError:
                prior_bytes = _read_at(shard_fd, receipt_name, max_bytes=1024 * 1024)
                try:
                    prior = json.loads(prior_bytes.decode("utf-8")) if prior_bytes is not None else None
                except (UnicodeDecodeError, json.JSONDecodeError):
                    prior = None
                identity_fields = (
                    "schema", "status", "source_uri", "repository", "commit", "source_path", "sha256", "local_reference",
                )
                if not isinstance(prior, dict) or any(prior.get(key) != receipt[key] for key in identity_fields):
                    raise GitHubEvidenceError(
                        "concurrent evidence receipt describes a different source; refusing to replace provenance"
                    ) from None
                receipt = prior
        # Refuse to return a reference if the visible namespace changed after pinning.
        try:
            check_fd = open_private_directory(shard)
        except (OSError, ValueError):
            raise GitHubEvidenceError("evidence-store namespace changed during import") from None
        try:
            opened, checked = os.fstat(shard_fd), os.fstat(check_fd)
            if (opened.st_dev, opened.st_ino) != (checked.st_dev, checked.st_ino):
                raise GitHubEvidenceError("evidence-store namespace changed during import")
        finally:
            os.close(check_fd)
        receipt["receipt_reference"] = (shard / receipt_name).relative_to(root).as_posix()
        return receipt
    except GitHubEvidenceError:
        raise
    except OSError as exc:
        raise GitHubEvidenceError("evidence store could not be updated safely") from exc
    finally:
        os.close(shard_fd)


def import_pinned_github_source_evidence(
    source_uri: str,
    expected_sha256: str,
    *,
    repository_root: Path,
    retrieved_by: str,
    source_class: str = "private",
    evidence_root: Path | None = None,
    token: str | None = None,
    fetcher: Callable[[str, str | None], bytes] | None = None,
    capture_private_key_path: Path | None = None,
    capture_trust_manifest_sha256: str | None = None,
    capture_system_id: str | None = None,
) -> dict:
    """Import pinned bytes and emit a source-contract receipt with rights pending.

    This binds the receipt to the exact imported bytes. It deliberately does not
    mint a capture signature or infer data-use authorization from GitHub access.
    """
    if not isinstance(retrieved_by, str) or not retrieved_by.strip() or len(retrieved_by) > 200:
        raise GitHubEvidenceError("retrieved_by must identify the authenticated adapter principal")
    if source_class not in {"public", "private", "restricted"}:
        raise GitHubEvidenceError("source_class must be public, private, or restricted")

    imported = import_pinned_github_source(
        source_uri, expected_sha256, repository_root=repository_root,
        evidence_root=evidence_root, token=token, fetcher=fetcher,
    )
    root = Path(repository_root).resolve()
    blob_path = root / imported["local_reference"]
    try:
        blob_fd = open_private_directory(blob_path.parent)
        try:
            content = _read_at(blob_fd, blob_path.name, max_bytes=MAX_SOURCE_BYTES)
        finally:
            os.close(blob_fd)
    except (OSError, ValueError, GitHubEvidenceError) as exc:
        raise GitHubEvidenceError("imported source object could not be reopened safely") from exc
    if content is None or hashlib.sha256(content).hexdigest() != expected_sha256.lower():
        raise GitHubEvidenceError("imported source object changed before receipt creation")
    from scripts.source_evidence_contract import build_receipt
    source = parse_pinned_github_source(source_uri)
    receipt = build_receipt(metadata={
        "evidence_id": f"github:{source.repository}@{source.commit}:{source.source_path}",
        "source_reference": source.source_uri,
        "source_class": source_class,
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "retrieved_by": retrieved_by.strip(),
        "retrieval_method": "authenticated_adapter",
        "inspection_scope": "complete_source_read",
        "data_rights": {
            "status": "pending", "authorized_uses": [], "basis_reference": None,
            "decision_owner": None, "decided_at": None, "authority_sha256": None,
        },
    }, content=content)
    receipt_path = root / imported["local_reference"].replace(".blob", ".source-evidence.json")
    from scripts.safe_artifact import atomic_create_artifact
    try:
        atomic_create_artifact(receipt_path, (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
    except FileExistsError:
        try:
            existing = json.loads(receipt_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            raise GitHubEvidenceError("existing source evidence receipt is invalid") from None
        if existing != receipt:
            # Retrieval timestamps differ on repeat imports; preserve the original
            # receipt only when its immutable source and content claims match.
            fields = ("schema", "evidence_id", "source_reference", "source_class", "retrieved_by",
                      "retrieval_method", "inspection_scope", "content_sha256", "content_size_bytes")
            if any(existing.get(field) != receipt.get(field) for field in fields):
                raise GitHubEvidenceError("existing source evidence receipt conflicts with this retrieval")
            receipt = existing
    imported["source_evidence_receipt_reference"] = receipt_path.relative_to(root).as_posix()
    imported["source_evidence_receipt_sha256"] = receipt["receipt_sha256"]
    imported["data_rights_status"] = "pending"
    if capture_private_key_path is not None:
        if not capture_trust_manifest_sha256 or not capture_system_id:
            raise GitHubEvidenceError("capture signing requires a trust-manifest pin and capture-system ID")
        from cryptography.hazmat.primitives import serialization
        from scripts.source_evidence_capture_attestation import create_attestation, sign_attestation
        import tempfile

        attestation = create_attestation(
            source_receipt=receipt, attestation_id=f"github-import:{uuid.uuid4().hex}",
            retrieved_by=receipt["retrieved_by"], capture_system_id=capture_system_id,
            signer_trust_manifest_sha256=capture_trust_manifest_sha256,
        )
        attestation_path = receipt_path.with_name(f"{blob_path.stem}.{attestation['attestation_sha256'][:16]}.capture.json")
        signature_path = attestation_path.with_suffix(".signature.json")
        key_path = Path(capture_private_key_path)
        try:
            with tempfile.TemporaryDirectory(prefix="aether-capture-") as temp_dir:
                temp_attestation = Path(temp_dir) / "attestation.json"
                temp_attestation.write_text(json.dumps(attestation, sort_keys=True), encoding="utf-8")
                signature = sign_attestation(attestation_path=temp_attestation, private_key_path=key_path)
            private_key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
            public_bytes = private_key.public_key().public_bytes(
                serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            from scripts.safe_artifact import atomic_create_artifact
            atomic_create_artifact(attestation_path, (json.dumps(attestation, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            atomic_create_artifact(signature_path, (json.dumps(signature, sort_keys=True, indent=2) + "\n").encode(), mode=0o600)
            public_path = attestation_path.with_suffix(".public.pem")
            atomic_create_artifact(public_path, public_bytes, mode=0o644)
        except (OSError, ValueError) as exc:
            raise GitHubEvidenceError("capture attestation could not be safely created") from exc
        imported.update({
            "capture_attestation_reference": attestation_path.relative_to(root).as_posix(),
            "capture_signature_reference": signature_path.relative_to(root).as_posix(),
            "capture_public_key_reference": public_path.relative_to(root).as_posix(),
            "capture_attestation_sha256": attestation["attestation_sha256"],
            "tenant_identity_binding_required": True,
        })
    return imported
