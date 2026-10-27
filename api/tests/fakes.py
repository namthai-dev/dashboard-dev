import hashlib
import io
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import BinaryIO
from uuid import UUID, uuid4

from services.rtl_service.apps.errors import DuplicateCommitId, DuplicateModuleName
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
        self._tick = 0
        if module is not None:
            self.modules[module.id] = module
        if revision is not None:
            self.revisions[revision.id] = revision

    def _now(self) -> datetime:
        """Return a strictly increasing timestamp so ordering is deterministic."""
        self._tick += 1
        return datetime.now(UTC) + timedelta(microseconds=self._tick)

    def _with_revision_count(self, module: ModuleSummary) -> ModuleSummary:
        count = sum(
            1 for revision in self.revisions.values() if revision.module_id == module.id
        )
        return replace(module, revision_count=count)

    def seed_module(
        self,
        project_id: UUID | None = None,
        owner_user_id: UUID | None = None,
        name: str | None = None,
        description: str | None = None,
        status: ModuleStatus = ModuleStatus.ACTIVE,
    ) -> ModuleSummary:
        """Insert a module directly and return it."""
        now = self._now()
        module = ModuleSummary(
            id=uuid4(),
            project_id=project_id or uuid4(),
            name=name or f"module-{self._tick}",
            description=description,
            owner_user_id=owner_user_id or uuid4(),
            status=status,
            revision_count=0,
            created_at=now,
            updated_at=now,
        )
        self.modules[module.id] = module
        return module

    def seed_revision(
        self,
        module: ModuleSummary,
        commit_id: str | None = None,
        branch: str = "main",
        source_files: list[str] | None = None,
        notes: str | None = None,
        status: RevisionStatus = RevisionStatus.OPEN,
        created_by_user_id: UUID | None = None,
    ) -> RevisionDetail:
        """Insert a revision directly and return it."""
        now = self._now()
        creator = created_by_user_id or module.owner_user_id
        sealed = status is RevisionStatus.SEALED
        revision = RevisionDetail(
            id=uuid4(),
            module_id=module.id,
            module_name=module.name,
            module_owner_user_id=module.owner_user_id,
            project_id=module.project_id,
            commit_id=commit_id or f"commit-{self._tick}",
            branch=branch,
            source_files=source_files or [],
            notes=notes,
            status=status,
            created_by_user_id=creator,
            created_at=now,
            sealed_at=now if sealed else None,
            sealed_by_user_id=creator if sealed else None,
            artifact_count=0,
        )
        self.revisions[revision.id] = revision
        return revision

    def seed_revisions(
        self,
        count: int,
        module: ModuleSummary | None = None,
        created_by_user_id: UUID | None = None,
    ) -> list[UUID]:
        """Insert count open revisions into a module and return their ids."""
        module = module or self.seed_module()
        return [
            self.seed_revision(module, created_by_user_id=created_by_user_id).id
            for _ in range(count)
        ]

    def seed_open_revision(self) -> UUID:
        """Insert an OPEN revision under a fresh module and return its id."""
        module = self.seed_module()
        return self.seed_revision(module).id

    def seed_ready_artifact(
        self,
        content: bytes,
        filename: str = "design.zip",
        content_type: str = "application/zip",
    ) -> Artifact:
        """Insert an artifact row for the given content and return it."""
        revision_id = self.seed_open_revision()
        artifact = Artifact(
            id=uuid4(),
            revision_id=revision_id,
            filename=filename,
            content_type=content_type,
            size_bytes=len(content),
            sha256=hashlib.sha256(content).hexdigest(),
            object_key=f"rtl/artifacts/{uuid4()}",
            uploaded_by_user_id=uuid4(),
            created_at=self._now(),
        )
        self.artifacts[artifact.id] = artifact
        return artifact

    async def add_module(
        self,
        project_id: UUID,
        name: str,
        description: str | None,
        owner_user_id: UUID,
    ) -> ModuleSummary:
        if any(
            module.project_id == project_id and module.name == name
            for module in self.modules.values()
        ):
            raise DuplicateModuleName
        now = self._now()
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
        modules = [
            self._with_revision_count(module)
            for module in self.modules.values()
            if module.project_id == project_id
        ]
        return sorted(modules, key=lambda module: module.created_at, reverse=True)

    async def get_module(self, module_id: UUID) -> ModuleSummary | None:
        module = self.modules.get(module_id)
        return self._with_revision_count(module) if module is not None else None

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
            updated_at=self._now(),
        )
        self.modules[module_id] = module
        return self._with_revision_count(module)

    async def add_revision(
        self,
        module_id: UUID,
        commit_id: str,
        branch: str,
        source_files: list[str],
        notes: str | None,
        created_by_user_id: UUID,
    ) -> RevisionDetail:
        if any(
            revision.module_id == module_id and revision.commit_id == commit_id
            for revision in self.revisions.values()
        ):
            raise DuplicateCommitId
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
            created_at=self._now(),
            sealed_at=None,
            sealed_by_user_id=None,
            artifact_count=0,
        )
        self.revisions[revision.id] = revision
        return revision

    async def list_revisions(self, module_id: UUID) -> list[RevisionSummary]:
        revisions = [
            revision
            for revision in self.revisions.values()
            if revision.module_id == module_id
        ]
        return sorted(revisions, key=lambda revision: revision.created_at, reverse=True)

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
            sealed_at=self._now(),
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
            created_at=self._now(),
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

    def __init__(
        self,
        put_error: Exception | None = None,
        open_error: Exception | None = None,
    ) -> None:
        self.puts: list[tuple[str, bytes, int, str]] = []
        self.removes: list[str] = []
        self.objects: dict[str, bytes] = {}
        self.put_error = put_error
        self.open_error = open_error

    def put(
        self, key: str, data: BinaryIO, length: int, content_type: str
    ) -> None:
        if self.put_error is not None:
            raise self.put_error
        payload = data.read()
        self.puts.append((key, payload, length, content_type))
        self.objects[key] = payload

    def open(self, key: str) -> BinaryIO:
        if self.open_error is not None:
            raise self.open_error
        return io.BytesIO(self.objects[key])

    def remove(self, key: str) -> None:
        self.removes.append(key)
        self.objects.pop(key, None)
