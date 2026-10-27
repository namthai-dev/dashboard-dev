import hashlib
import io
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from services.rtl_service.apps.artifacts import upload_artifact
from services.rtl_service.apps.errors import (
    ArtifactTooLarge,
    EmptyArtifact,
    ModuleArchived,
    NotSealAuthorized,
    RevisionSealed,
    StorageFailure,
)
from services.rtl_service.apps.ports import UploadedFile
from services.rtl_service.apps.revisions import create_revision, seal_revision
from services.rtl_service.domains.entities import (
    ModuleStatus,
    ModuleSummary,
    RevisionDetail,
    RevisionStatus,
)
from tests.fakes import FakeArtifactStorage, FakeRtlRepository


def make_revision(status: RevisionStatus) -> RevisionDetail:
    return RevisionDetail(
        id=uuid4(),
        module_id=uuid4(),
        module_name="alu",
        module_owner_user_id=uuid4(),
        project_id=uuid4(),
        commit_id="abc123",
        branch="main",
        source_files=[],
        notes=None,
        status=status,
        created_by_user_id=uuid4(),
        created_at=datetime.now(UTC),
        sealed_at=datetime.now(UTC) if status is RevisionStatus.SEALED else None,
        sealed_by_user_id=uuid4() if status is RevisionStatus.SEALED else None,
        artifact_count=0,
    )


def make_module(status: ModuleStatus, owner_user_id: UUID | None = None) -> ModuleSummary:
    now = datetime.now(UTC)
    return ModuleSummary(
        id=uuid4(),
        project_id=uuid4(),
        name="alu",
        description=None,
        owner_user_id=owner_user_id or uuid4(),
        status=status,
        revision_count=0,
        created_at=now,
        updated_at=now,
    )


@pytest.mark.anyio
async def test_upload_hashes_content_and_generates_object_key() -> None:
    revision = make_revision(RevisionStatus.OPEN)
    repository = FakeRtlRepository(revision=revision)
    storage = FakeArtifactStorage()
    upload = UploadedFile("design.zip", "application/zip", io.BytesIO(b"hello"))

    artifact = await upload_artifact(
        repository, storage, revision.id, upload, uuid4(), max_bytes=1024
    )

    assert artifact.sha256 == hashlib.sha256(b"hello").hexdigest()
    assert artifact.size_bytes == 5
    assert artifact.filename == "design.zip"
    assert repository.add_artifact_calls == [artifact.id]
    assert artifact.object_key == f"rtl/artifacts/{artifact.id}"
    assert storage.puts == [(f"rtl/artifacts/{artifact.id}", b"hello", 5, "application/zip")]


@pytest.mark.anyio
async def test_upload_rejects_oversized_and_empty_files() -> None:
    revision = make_revision(RevisionStatus.OPEN)
    repository = FakeRtlRepository(revision=revision)
    storage = FakeArtifactStorage()

    with pytest.raises(ArtifactTooLarge):
        await upload_artifact(
            repository,
            storage,
            revision.id,
            UploadedFile("big.bin", "application/octet-stream", io.BytesIO(b"12345")),
            uuid4(),
            max_bytes=4,
        )
    with pytest.raises(EmptyArtifact):
        await upload_artifact(
            repository,
            storage,
            revision.id,
            UploadedFile("empty.bin", "application/octet-stream", io.BytesIO(b"")),
            uuid4(),
            max_bytes=4,
        )


@pytest.mark.anyio
async def test_sealed_revision_rejects_upload() -> None:
    revision = make_revision(RevisionStatus.SEALED)
    with pytest.raises(RevisionSealed):
        await upload_artifact(
            FakeRtlRepository(revision=revision),
            FakeArtifactStorage(),
            revision.id,
            UploadedFile("a.bin", "application/octet-stream", io.BytesIO(b"hello")),
            uuid4(),
            max_bytes=1024,
        )


@pytest.mark.anyio
async def test_seal_requires_creator_or_module_owner() -> None:
    revision = make_revision(RevisionStatus.OPEN)
    with pytest.raises(NotSealAuthorized):
        await seal_revision(
            FakeRtlRepository(revision=revision), revision.id, uuid4()
        )


@pytest.mark.anyio
async def test_module_owner_can_seal() -> None:
    revision = make_revision(RevisionStatus.OPEN)
    sealed = await seal_revision(
        FakeRtlRepository(revision=revision),
        revision.id,
        revision.module_owner_user_id,
    )
    assert sealed.status is RevisionStatus.SEALED


@pytest.mark.anyio
async def test_revision_rejected_on_archived_module() -> None:
    module = make_module(ModuleStatus.ARCHIVED)
    with pytest.raises(ModuleArchived):
        await create_revision(
            FakeRtlRepository(module=module),
            module.id,
            "abc123",
            "main",
            [],
            None,
            uuid4(),
        )


@pytest.mark.anyio
async def test_storage_failure_leaves_no_artifact_row() -> None:
    revision = make_revision(RevisionStatus.OPEN)
    repository = FakeRtlRepository(revision=revision)
    storage = FakeArtifactStorage(put_error=OSError("disk full"))

    with pytest.raises(StorageFailure):
        await upload_artifact(
            repository,
            storage,
            revision.id,
            UploadedFile("design.zip", "application/zip", io.BytesIO(b"hello")),
            uuid4(),
            max_bytes=1024,
        )

    assert storage.puts == []
    assert repository.artifacts == {}


@pytest.mark.anyio
async def test_insert_failure_removes_stored_object() -> None:
    revision = make_revision(RevisionStatus.OPEN)
    repository = FakeRtlRepository(revision=revision)
    repository.add_artifact_error = RuntimeError("insert failed")
    storage = FakeArtifactStorage()

    with pytest.raises(RuntimeError, match="insert failed"):
        await upload_artifact(
            repository,
            storage,
            revision.id,
            UploadedFile("design.zip", "application/zip", io.BytesIO(b"hello")),
            uuid4(),
            max_bytes=1024,
        )

    assert len(storage.puts) == 1
    assert storage.removes == [storage.puts[0][0]]
    assert storage.objects == {}
    assert repository.artifacts == {}


@pytest.mark.anyio
async def test_second_seal_raises_revision_sealed() -> None:
    revision = make_revision(RevisionStatus.OPEN)
    repository = FakeRtlRepository(revision=revision)
    await seal_revision(repository, revision.id, revision.created_by_user_id)

    with pytest.raises(RevisionSealed):
        await seal_revision(repository, revision.id, revision.created_by_user_id)


@pytest.mark.anyio
async def test_module_owner_can_seal_another_users_revision() -> None:
    revision = make_revision(RevisionStatus.OPEN)
    assert revision.created_by_user_id != revision.module_owner_user_id

    sealed = await seal_revision(
        FakeRtlRepository(revision=revision),
        revision.id,
        revision.module_owner_user_id,
    )

    assert sealed.sealed_by_user_id == revision.module_owner_user_id
