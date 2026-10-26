import hashlib
import io
from dataclasses import replace
from datetime import UTC, datetime
from typing import BinaryIO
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
    Artifact,
    ModuleStatus,
    ModuleSummary,
    RevisionDetail,
    RevisionStatus,
    RevisionSummary,
)


class FakeRtlRepository:
    """In-memory RTL repository implementing the RtlRepository protocol."""

    def __init__(
        self,
        module: ModuleSummary | None = None,
        revision: RevisionDetail | None = None,
    ) -> None:
        self.modules: dict[UUID, ModuleSummary] = {}
        self.revisions: dict[UUID, RevisionDetail] = {}
        self.artifacts: dict[UUID, Artifact] = {}
        self.add_artifact_calls: list[UUID] = []
        self.add_artifact_error: Exception | None = None
        if module is not None:
            self.modules[module.id] = module
        if revision is not None:
            self.revisions[revision.id] = revision

    async def add_module(
        self,
        project_id: UUID,
        name: str,
        description: str | None,
        owner_user_id: UUID,
    ) -> ModuleSummary:
        now = datetime.now(UTC)
        module = ModuleSummary(
            id=uuid4(),
            project_id=project_id,
            name=name,
            description=description,
            owner_user_id=owner_user_id,
            status=ModuleStatus.ACTIVE,
            revision_count=0,
            created_at=now,
            updated_at=now,
        )
        self.modules[module.id] = module
        return module

    async def list_modules(self, project_id: UUID) -> list[ModuleSummary]:
        return [
            module for module in self.modules.values() if module.project_id == project_id
        ]

    async def get_module(self, module_id: UUID) -> ModuleSummary | None:
        return self.modules.get(module_id)

    async def update_module(
        self,
        module_id: UUID,
        description: str | None,
        status: ModuleStatus,
    ) -> ModuleSummary:
        module = replace(
            self.modules[module_id],
            description=description,
            status=status,
            updated_at=datetime.now(UTC),
        )
        self.modules[module_id] = module
        return module

    async def add_revision(
        self,
        module_id: UUID,
        commit_id: str,
        branch: str,
        source_files: list[str],
        notes: str | None,
        created_by_user_id: UUID,
    ) -> RevisionDetail:
        module = self.modules[module_id]
        revision = RevisionDetail(
            id=uuid4(),
            module_id=module_id,
            module_name=module.name,
            module_owner_user_id=module.owner_user_id,
            project_id=module.project_id,
            commit_id=commit_id,
            branch=branch,
            source_files=source_files,
            notes=notes,
            status=RevisionStatus.OPEN,
            created_by_user_id=created_by_user_id,
            created_at=datetime.now(UTC),
            sealed_at=None,
            sealed_by_user_id=None,
            artifact_count=0,
        )
        self.revisions[revision.id] = revision
        return revision

    async def list_revisions(self, module_id: UUID) -> list[RevisionSummary]:
        return [
            revision
            for revision in self.revisions.values()
            if revision.module_id == module_id
        ]

    async def get_revision(self, revision_id: UUID) -> RevisionDetail | None:
        return self.revisions.get(revision_id)

    async def get_revisions(self, revision_ids: list[UUID]) -> list[RevisionSummary]:
        return [self.revisions[i] for i in revision_ids if i in self.revisions]

    async def seal_revision(
        self, revision_id: UUID, sealed_by_user_id: UUID
    ) -> RevisionDetail:
        sealed = replace(
            self.revisions[revision_id],
            status=RevisionStatus.SEALED,
            sealed_at=datetime.now(UTC),
            sealed_by_user_id=sealed_by_user_id,
        )
        self.revisions[revision_id] = sealed
        return sealed

    async def add_artifact(
        self,
        artifact_id: UUID,
        revision_id: UUID,
        filename: str,
        content_type: str,
        size_bytes: int,
        sha256: str,
        object_key: str,
        uploaded_by_user_id: UUID,
    ) -> Artifact:
        if self.add_artifact_error is not None:
            raise self.add_artifact_error
        self.add_artifact_calls.append(artifact_id)
        artifact = Artifact(
            id=artifact_id,
            revision_id=revision_id,
            filename=filename,
            content_type=content_type,
            size_bytes=size_bytes,
            sha256=sha256,
            object_key=object_key,
            uploaded_by_user_id=uploaded_by_user_id,
            created_at=datetime.now(UTC),
        )
        self.artifacts[artifact.id] = artifact
        return artifact

    async def list_artifacts(self, revision_id: UUID) -> list[Artifact]:
        return [
            artifact
            for artifact in self.artifacts.values()
            if artifact.revision_id == revision_id
        ]

    async def get_artifact(self, artifact_id: UUID) -> Artifact | None:
        return self.artifacts.get(artifact_id)


class FakeArtifactStorage:
    """In-memory artifact storage implementing the ArtifactStorage protocol."""

    def __init__(self, put_error: Exception | None = None) -> None:
        self.puts: list[tuple[str, bytes, int, str]] = []
        self.removes: list[str] = []
        self.objects: dict[str, bytes] = {}
        self.put_error = put_error

    def put(
        self, key: str, data: BinaryIO, length: int, content_type: str
    ) -> None:
        if self.put_error is not None:
            raise self.put_error
        payload = data.read()
        self.puts.append((key, payload, length, content_type))
        self.objects[key] = payload

    def open(self, key: str) -> BinaryIO:
        return io.BytesIO(self.objects[key])

    def remove(self, key: str) -> None:
        self.removes.append(key)
        self.objects.pop(key, None)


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
