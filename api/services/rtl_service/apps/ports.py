from dataclasses import dataclass
from typing import BinaryIO, Protocol
from uuid import UUID

from services.rtl_service.domains.entities import (
    Artifact,
    ModuleStatus,
    ModuleSummary,
    RevisionDetail,
    RevisionSummary,
)


@dataclass(frozen=True)
class UploadedFile:
    """An uploaded file's metadata and open stream."""

    filename: str
    content_type: str
    stream: BinaryIO


class RtlRepository(Protocol):
    """Persistence port. List methods return newest-first."""

    async def add_module(
        self,
        project_id: UUID,
        name: str,
        description: str | None,
        owner_user_id: UUID,
    ) -> ModuleSummary: ...

    async def list_modules(self, project_id: UUID) -> list[ModuleSummary]: ...

    async def get_module(self, module_id: UUID) -> ModuleSummary | None: ...

    async def update_module(
        self,
        module_id: UUID,
        description: str | None,
        status: ModuleStatus,
    ) -> ModuleSummary: ...

    async def add_revision(
        self,
        module_id: UUID,
        commit_id: str,
        branch: str,
        source_files: list[str],
        notes: str | None,
        created_by_user_id: UUID,
    ) -> RevisionDetail: ...

    async def list_revisions(self, module_id: UUID) -> list[RevisionSummary]: ...

    async def get_revision(self, revision_id: UUID) -> RevisionDetail | None: ...

    async def get_revisions(self, revision_ids: list[UUID]) -> list[RevisionSummary]: ...

    async def seal_revision(
        self, revision_id: UUID, sealed_by_user_id: UUID
    ) -> RevisionDetail: ...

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
    ) -> Artifact: ...

    async def list_artifacts(self, revision_id: UUID) -> list[Artifact]: ...

    async def get_artifact(self, artifact_id: UUID) -> Artifact | None: ...


class ArtifactStorage(Protocol):
    """Object storage port for artifact content."""

    def put(self, key: str, data: BinaryIO, length: int, content_type: str) -> None: ...

    def open(self, key: str) -> BinaryIO: ...

    def remove(self, key: str) -> None: ...
