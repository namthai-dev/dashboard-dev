import hashlib
from contextlib import suppress
from typing import BinaryIO
from uuid import UUID, uuid4

from starlette.concurrency import run_in_threadpool

from services.rtl_service.apps.errors import (
    ArtifactNotFound,
    ArtifactTooLarge,
    EmptyArtifact,
    RevisionSealed,
    StorageFailure,
)
from services.rtl_service.apps.ports import (
    ArtifactStorage,
    RtlRepository,
    UploadedFile,
)
from services.rtl_service.apps.revisions import get_revision
from services.rtl_service.domains.entities import Artifact, RevisionStatus

_CHUNK_SIZE = 1024 * 1024
_MAX_FILENAME_LENGTH = 255


def _hash_and_size(stream: BinaryIO, max_bytes: int) -> tuple[str, int]:
    """Return the SHA-256 hex digest and size, raising ArtifactTooLarge past the limit."""
    digest = hashlib.sha256()
    size_bytes = 0
    while chunk := stream.read(_CHUNK_SIZE):
        size_bytes += len(chunk)
        if size_bytes > max_bytes:
            raise ArtifactTooLarge
        digest.update(chunk)
    return digest.hexdigest(), size_bytes


def _sanitize_filename(filename: str) -> str:
    """Reduce a client filename to its final path segment."""
    basename = filename.replace("\\", "/").rsplit("/", 1)[-1]
    return basename[:_MAX_FILENAME_LENGTH] or "artifact"


async def upload_artifact(
    repository: RtlRepository,
    storage: ArtifactStorage,
    revision_id: UUID,
    upload: UploadedFile,
    uploaded_by_user_id: UUID,
    max_bytes: int,
) -> Artifact:
    """Store an upload and record it against an open revision."""
    revision = await get_revision(repository, revision_id)
    if revision.status is RevisionStatus.SEALED:
        raise RevisionSealed

    sha256, size_bytes = await run_in_threadpool(
        _hash_and_size, upload.stream, max_bytes
    )
    if size_bytes == 0:
        raise EmptyArtifact

    upload.stream.seek(0)
    artifact_id = uuid4()
    object_key = f"rtl/artifacts/{artifact_id}"
    filename = _sanitize_filename(upload.filename)

    try:
        await run_in_threadpool(
            storage.put, object_key, upload.stream, size_bytes, upload.content_type
        )
    except Exception as error:
        raise StorageFailure from error

    try:
        return await repository.add_artifact(
            artifact_id,
            revision_id,
            filename,
            upload.content_type,
            size_bytes,
            sha256,
            object_key,
            uploaded_by_user_id,
        )
    except Exception:
        # The row was not written, so never leave the uploaded object orphaned.
        with suppress(Exception):
            await run_in_threadpool(storage.remove, object_key)
        raise


async def list_artifacts(
    repository: RtlRepository, revision_id: UUID
) -> list[Artifact]:
    """Return every artifact attached to a revision."""
    return await repository.list_artifacts(revision_id)


async def get_artifact(repository: RtlRepository, artifact_id: UUID) -> Artifact:
    """Return an artifact or raise ArtifactNotFound."""
    artifact = await repository.get_artifact(artifact_id)
    if artifact is None:
        raise ArtifactNotFound
    return artifact


async def open_artifact(
    repository: RtlRepository, storage: ArtifactStorage, artifact_id: UUID
) -> tuple[Artifact, BinaryIO]:
    """Return an artifact and an open stream of its stored content."""
    artifact = await get_artifact(repository, artifact_id)
    stream = await run_in_threadpool(storage.open, artifact.object_key)
    return artifact, stream
