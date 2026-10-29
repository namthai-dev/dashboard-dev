import hashlib
from contextlib import suppress
from typing import BinaryIO
from uuid import UUID, uuid4

from starlette.concurrency import run_in_threadpool

from services.dft_service.apps.errors import (
    ArtifactNotFound,
    ArtifactTooLarge,
    DftRunLocked,
    EmptyArtifact,
    InvalidArtifactKind,
    StorageFailure,
)
from services.dft_service.apps.ports import DftRepository, DftStorage, UploadedFile
from services.dft_service.apps.runs import get_run
from services.dft_service.domains.entities import ARTIFACT_KINDS, DftArtifact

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
    repository: DftRepository,
    storage: DftStorage,
    run_id: UUID,
    kind: str,
    upload: UploadedFile,
    uploaded_by_user_id: UUID,
    max_bytes: int,
) -> DftArtifact:
    """Store an evidence upload against a run that is still editable."""
    run = await get_run(repository, run_id)
    if not run.can_edit:
        raise DftRunLocked
    if kind not in ARTIFACT_KINDS:
        raise InvalidArtifactKind

    sha256, size_bytes = await run_in_threadpool(
        _hash_and_size, upload.stream, max_bytes
    )
    if size_bytes == 0:
        raise EmptyArtifact

    upload.stream.seek(0)
    artifact_id = uuid4()
    filename = _sanitize_filename(upload.filename)
    object_key = f"dft/runs/{run_id}/artifacts/{artifact_id}/{filename}"

    try:
        await run_in_threadpool(
            storage.put, object_key, upload.stream, size_bytes, upload.content_type
        )
    except Exception as error:
        raise StorageFailure from error

    try:
        return await repository.add_artifact(
            artifact_id,
            run_id,
            kind,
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
    repository: DftRepository, run_id: UUID
) -> list[DftArtifact]:
    """Return every evidence artifact attached to a run."""
    await get_run(repository, run_id)
    return await repository.list_artifacts(run_id)


async def open_artifact(
    repository: DftRepository, storage: DftStorage, artifact_id: UUID
) -> tuple[DftArtifact, BinaryIO]:
    """Return an artifact and an open stream of its stored content."""
    artifact = await repository.get_artifact(artifact_id)
    if artifact is None:
        raise ArtifactNotFound
    stream = await run_in_threadpool(storage.open, artifact.object_key)
    return artifact, stream
