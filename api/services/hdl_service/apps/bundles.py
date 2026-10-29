import hashlib
import json
import zipfile
from tempfile import SpooledTemporaryFile
from typing import BinaryIO
from uuid import UUID

from services.hdl_service.apps.errors import BundleTooLarge
from services.hdl_service.apps.ports import HdlStorage
from services.hdl_service.domains.entities import (
    FileKind,
    JobArtifact,
    RevisionDetail,
)
from services.hdl_service.domains.paths import validate_path

_BLOB_KEY = "hdl/workspaces/{workspace_id}/blobs/{sha256}"
_CHUNK = 1024 * 1024


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_object(storage: HdlStorage, key: str) -> bytes:
    stream = storage.open(key)
    try:
        return stream.read()
    finally:
        stream.close()


def _sha256_stream(stream: BinaryIO) -> str:
    """Hash a stream from its current position and seek back to the start."""
    digest = hashlib.sha256()
    stream.seek(0)
    while chunk := stream.read(_CHUNK):
        digest.update(chunk)
    stream.seek(0)
    return digest.hexdigest()


def build_release_bundle(
    storage: HdlStorage,
    workspace_id: UUID,
    revision: RevisionDetail,
    manifest_yaml: str,
    envelope: dict,
    artifacts: list[tuple[str, JobArtifact]],
    max_bytes: int,
) -> tuple[BinaryIO, str, int]:
    """Build the immutable deliverable ZIP and return it with its SHA-256 and size.

    ``envelope`` is the envelope as embedded in ``deliverable.json``. Its bundle
    section omits the hash and size of the ZIP that contains it; those are added
    by the caller once the archive is built.
    """
    # The open stream is handed to the caller, so it cannot be closed here.
    archive_file = SpooledTemporaryFile()  # noqa: SIM115
    digests: dict[str, str] = {}
    written = 0

    def add_file(name: str, data: bytes) -> None:
        nonlocal written
        written += len(data)
        if written > max_bytes:
            raise BundleTooLarge
        archive.writestr(name, data)
        digests[name] = _digest(data)

    with zipfile.ZipFile(archive_file, "w", zipfile.ZIP_DEFLATED) as archive:
        add_file("project.yaml", manifest_yaml.encode("utf-8"))

        for entry in revision.files:
            if entry.kind != FileKind.FILE:
                continue
            validate_path(entry.path)
            key = _BLOB_KEY.format(workspace_id=workspace_id, sha256=entry.sha256)
            add_file(f"src/{entry.path}", _read_object(storage, key))

        for job_type, artifact in artifacts:
            add_file(
                f"artifacts/{job_type}/{artifact.id}/{artifact.filename}",
                _read_object(storage, artifact.object_key),
            )

        add_file(
            "deliverable.json",
            json.dumps(envelope, indent=2, sort_keys=True).encode("utf-8"),
        )
        sums = "".join(f"{digests[name]}  {name}\n" for name in sorted(digests))
        archive.writestr("SHA256SUMS", sums.encode("utf-8"))

    bundle_sha256 = _sha256_stream(archive_file)
    archive_file.seek(0, 2)
    size_bytes = archive_file.tell()
    archive_file.seek(0)
    return archive_file, bundle_sha256, size_bytes
