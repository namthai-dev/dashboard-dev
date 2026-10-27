import hashlib
from dataclasses import asdict
from io import BytesIO
from typing import BinaryIO
from uuid import UUID, uuid4

from starlette.concurrency import run_in_threadpool

from services.hdl_service.apps.errors import (
    DirectoryImmutable,
    DirectoryNotEmpty,
    FileNotFound,
    FileTooLarge,
    FileVersionConflict,
)
from services.hdl_service.apps.ports import HdlRepository, HdlStorage
from services.hdl_service.domains.entities import (
    DeleteOutcome,
    FileDetail,
    FileKind,
    FileRecord,
)
from services.hdl_service.domains.paths import (
    language_for_path,
    validate_path,
)

_BLOB_KEY = "hdl/workspaces/{workspace_id}/blobs/{sha256}"
_CONTENT_TYPE = "text/plain; charset=utf-8"


def _blob_key(workspace_id: UUID, sha256: str) -> str:
    return _BLOB_KEY.format(workspace_id=workspace_id, sha256=sha256)


def _detail(record: FileRecord, content: str) -> FileDetail:
    return FileDetail(**asdict(record), content=content)


def _read_content(storage: HdlStorage, key: str) -> str:
    stream: BinaryIO = storage.open(key)
    return stream.read().decode("utf-8")


async def create_file(
    repository: HdlRepository,
    storage: HdlStorage,
    workspace_id: UUID,
    path: str,
    kind: FileKind,
    content: str | None,
    updated_by_user_id: UUID,
    max_source_bytes: int,
) -> FileDetail:
    """Create a file or directory, storing content for files."""
    validate_path(path)

    if kind == FileKind.DIR:
        if content is not None:
            raise DirectoryImmutable
        record = await repository.add_file(
            uuid4(),
            workspace_id,
            path,
            FileKind.DIR,
            None,
            None,
            0,
            updated_by_user_id,
        )
        return _detail(record, "")

    text = content or ""
    data = text.encode("utf-8")
    if len(data) > max_source_bytes:
        raise FileTooLarge

    language = language_for_path(path)
    sha256 = hashlib.sha256(data).hexdigest()
    key = _blob_key(workspace_id, sha256)
    await run_in_threadpool(
        storage.put, key, BytesIO(data), len(data), _CONTENT_TYPE
    )

    record = await repository.add_file(
        uuid4(),
        workspace_id,
        path,
        FileKind.FILE,
        language,
        sha256,
        len(data),
        updated_by_user_id,
    )
    return _detail(record, text)


async def list_files(
    repository: HdlRepository, workspace_id: UUID
) -> list[FileRecord]:
    """Return every entry in a workspace in path order."""
    return await repository.list_files(workspace_id)


async def get_file(
    repository: HdlRepository,
    storage: HdlStorage,
    workspace_id: UUID,
    file_id: UUID,
) -> FileDetail:
    """Return a file or directory with its content, or raise FileNotFound."""
    record = await repository.get_file(workspace_id, file_id)
    if record is None:
        raise FileNotFound
    if record.kind == FileKind.DIR:
        return _detail(record, "")
    key = _blob_key(workspace_id, record.content_sha256)
    return _detail(record, await run_in_threadpool(_read_content, storage, key))


async def update_file(
    repository: HdlRepository,
    storage: HdlStorage,
    workspace_id: UUID,
    file_id: UUID,
    path: str | None,
    content: str | None,
    expected_version: int,
    updated_by_user_id: UUID,
    max_source_bytes: int,
) -> FileDetail:
    """Replace a file's path and/or content under an optimistic version check."""
    current = await repository.get_file(workspace_id, file_id)
    if current is None:
        raise FileNotFound

    if current.kind == FileKind.DIR:
        if path is not None or content is not None:
            raise DirectoryImmutable
        if current.version != expected_version:
            raise FileVersionConflict
        return _detail(current, "")

    new_path = current.path if path is None else path
    validate_path(new_path)
    language = language_for_path(new_path)

    if content is None:
        text = await run_in_threadpool(
            _read_content, storage, _blob_key(workspace_id, current.content_sha256)
        )
        sha256 = current.content_sha256
        size_bytes = current.size_bytes
    else:
        text = content
        data = text.encode("utf-8")
        if len(data) > max_source_bytes:
            raise FileTooLarge
        sha256 = hashlib.sha256(data).hexdigest()
        size_bytes = len(data)
        key = _blob_key(workspace_id, sha256)
        await run_in_threadpool(
            storage.put, key, BytesIO(data), len(data), _CONTENT_TYPE
        )

    record = await repository.update_file(
        workspace_id,
        file_id,
        new_path,
        sha256,
        size_bytes,
        language,
        expected_version,
        updated_by_user_id,
    )
    if record is None:
        raise FileVersionConflict
    return _detail(record, text)


async def delete_file(
    repository: HdlRepository, workspace_id: UUID, file_id: UUID
) -> None:
    """Delete a file or empty directory, raising on a missing or non-empty entry."""
    outcome = await repository.delete_file(workspace_id, file_id)
    if outcome == DeleteOutcome.NOT_FOUND:
        raise FileNotFound
    if outcome == DeleteOutcome.NOT_EMPTY:
        raise DirectoryNotEmpty
