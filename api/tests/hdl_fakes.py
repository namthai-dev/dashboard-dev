import io
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import BinaryIO
from uuid import UUID, uuid4

from services.hdl_service.apps.errors import (
    DirectoryImmutable,
    DuplicatePath,
    EmptyWorkspace,
    PathConflict,
    WorkspaceNameConflict,
    WorkspaceNotFound,
    WorkspaceTooLarge,
)
from services.hdl_service.domains.entities import (
    DeleteOutcome,
    FileKind,
    FileLanguage,
    FileRecord,
    RevisionDetail,
    RevisionFile,
    RevisionSummary,
    Workspace,
    WorkspaceDetail,
)

_EPOCH = datetime(2026, 1, 1, tzinfo=UTC)


def _parent_paths(path: str) -> list[str]:
    """Return every ancestor path of a workspace path, outermost first."""
    segments = path.split("/")
    return ["/".join(segments[:index]) for index in range(1, len(segments))]


class FakeHdlRepository:
    """In-memory HDL repository implementing the workspace methods."""

    def __init__(self, max_workspace_bytes: int = 10485760) -> None:
        self.workspaces: dict[UUID, Workspace] = {}
        self.files: dict[UUID, FileRecord] = {}
        self.revisions: dict[UUID, RevisionDetail] = {}
        self.max_workspace_bytes = max_workspace_bytes
        self.update_file_error: Exception | None = None
        self._tick = 0

    def _now(self) -> datetime:
        """Return a strictly increasing timestamp so ordering is deterministic."""
        self._tick += 1
        return _EPOCH + timedelta(seconds=self._tick)

    def _detail(self, workspace: Workspace) -> WorkspaceDetail:
        file_count = sum(
            1
            for file in self.files.values()
            if file.workspace_id == workspace.id and file.kind == FileKind.FILE
        )
        revisions = sorted(
            (
                revision
                for revision in self.revisions.values()
                if revision.workspace_id == workspace.id
            ),
            key=lambda revision: revision.sequence,
            reverse=True,
        )
        return WorkspaceDetail(
            id=workspace.id,
            project_id=workspace.project_id,
            name=workspace.name,
            description=workspace.description,
            top_module=workspace.top_module,
            simulation_top_module=workspace.simulation_top_module,
            created_by_user_id=workspace.created_by_user_id,
            created_at=workspace.created_at,
            updated_at=workspace.updated_at,
            file_count=file_count,
            revision_count=len(revisions),
            latest_revision=revisions[0] if revisions else None,
        )

    def seed_workspace(
        self,
        project_id: UUID | None = None,
        name: str | None = None,
        description: str | None = None,
        created_by_user_id: UUID | None = None,
        top_module: str | None = None,
        simulation_top_module: str | None = None,
    ) -> WorkspaceDetail:
        """Insert a workspace directly and return its detail."""
        now = self._now()
        workspace = Workspace(
            id=uuid4(),
            project_id=project_id or uuid4(),
            name=name or f"workspace-{self._tick}",
            description=description,
            top_module=top_module,
            simulation_top_module=simulation_top_module,
            created_by_user_id=created_by_user_id or uuid4(),
            created_at=now,
            updated_at=now,
        )
        self.workspaces[workspace.id] = workspace
        return self._detail(workspace)

    def _name_taken(
        self, project_id: UUID, name: str, *, excluding: UUID | None = None
    ) -> bool:
        return any(
            workspace.id != excluding
            and workspace.project_id == project_id
            and workspace.name == name
            for workspace in self.workspaces.values()
        )

    async def add_workspace(
        self,
        project_id: UUID,
        name: str,
        description: str | None,
        created_by_user_id: UUID,
    ) -> Workspace:
        if self._name_taken(project_id, name):
            raise WorkspaceNameConflict
        now = self._now()
        workspace = Workspace(
            id=uuid4(),
            project_id=project_id,
            name=name,
            description=description,
            top_module=None,
            simulation_top_module=None,
            created_by_user_id=created_by_user_id,
            created_at=now,
            updated_at=now,
        )
        self.workspaces[workspace.id] = workspace
        return workspace

    async def list_workspaces(self, project_id: UUID) -> list[Workspace]:
        workspaces = [
            workspace
            for workspace in self.workspaces.values()
            if workspace.project_id == project_id
        ]
        return sorted(
            workspaces,
            key=lambda workspace: (workspace.created_at, workspace.id),
            reverse=True,
        )

    async def get_workspace(self, workspace_id: UUID) -> WorkspaceDetail | None:
        workspace = self.workspaces.get(workspace_id)
        return self._detail(workspace) if workspace is not None else None

    async def update_workspace(
        self,
        workspace_id: UUID,
        name: str,
        description: str | None,
        top_module: str | None,
        simulation_top_module: str | None,
    ) -> WorkspaceDetail | None:
        workspace = self.workspaces.get(workspace_id)
        if workspace is None:
            return None
        if self._name_taken(workspace.project_id, name, excluding=workspace_id):
            raise WorkspaceNameConflict
        updated = replace(
            workspace,
            name=name,
            description=description,
            top_module=top_module,
            simulation_top_module=simulation_top_module,
            updated_at=self._now(),
        )
        self.workspaces[workspace_id] = updated
        return self._detail(updated)

    def _workspace_files(self, workspace_id: UUID) -> list[FileRecord]:
        return [
            file
            for file in self.files.values()
            if file.workspace_id == workspace_id
        ]

    async def add_file(
        self,
        file_id: UUID,
        workspace_id: UUID,
        path: str,
        kind: FileKind,
        language: FileLanguage | None,
        content_sha256: str | None,
        size_bytes: int,
        updated_by_user_id: UUID,
    ) -> FileRecord:
        if workspace_id not in self.workspaces:
            raise WorkspaceNotFound
        existing = {file.path: file for file in self._workspace_files(workspace_id)}
        if path in existing:
            raise DuplicatePath

        for parent in _parent_paths(path):
            row = existing.get(parent)
            if row is not None:
                if row.kind == FileKind.FILE:
                    raise PathConflict
                continue
            now = self._now()
            directory = FileRecord(
                id=uuid4(),
                workspace_id=workspace_id,
                path=parent,
                kind=FileKind.DIR,
                language=None,
                content_sha256=None,
                size_bytes=0,
                version=1,
                created_at=now,
                updated_at=now,
                updated_by_user_id=updated_by_user_id,
            )
            self.files[directory.id] = directory
            existing[parent] = directory

        now = self._now()
        record = FileRecord(
            id=file_id,
            workspace_id=workspace_id,
            path=path,
            kind=kind,
            language=language,
            content_sha256=content_sha256,
            size_bytes=size_bytes,
            version=1,
            created_at=now,
            updated_at=now,
            updated_by_user_id=updated_by_user_id,
        )
        self.files[file_id] = record
        return record

    async def list_files(self, workspace_id: UUID) -> list[FileRecord]:
        if workspace_id not in self.workspaces:
            raise WorkspaceNotFound
        return sorted(
            self._workspace_files(workspace_id), key=lambda file: file.path
        )

    async def get_file(
        self, workspace_id: UUID, file_id: UUID
    ) -> FileRecord | None:
        record = self.files.get(file_id)
        if record is None or record.workspace_id != workspace_id:
            return None
        return record

    async def update_file(
        self,
        workspace_id: UUID,
        file_id: UUID,
        path: str,
        content_sha256: str,
        size_bytes: int,
        language: FileLanguage,
        expected_version: int,
        updated_by_user_id: UUID,
    ) -> FileRecord | None:
        if self.update_file_error is not None:
            raise self.update_file_error

        record = await self.get_file(workspace_id, file_id)
        if record is None:
            return None
        if record.kind == FileKind.DIR:
            raise DirectoryImmutable
        if record.version != expected_version:
            return None

        existing = {
            file.path: file
            for file in self.files.values()
            if file.workspace_id == workspace_id
        }
        new_parents = []
        for parent in _parent_paths(path):
            row = existing.get(parent)
            if row is None:
                new_parents.append(parent)
            elif row.kind == FileKind.FILE:
                raise PathConflict

        if any(
            file.workspace_id == workspace_id
            and file.path == path
            and file.id != file_id
            for file in self.files.values()
        ):
            raise DuplicatePath

        now = self._now()
        for parent in new_parents:
            directory = FileRecord(
                id=uuid4(),
                workspace_id=workspace_id,
                path=parent,
                kind=FileKind.DIR,
                language=None,
                content_sha256=None,
                size_bytes=0,
                version=1,
                created_at=now,
                updated_at=now,
                updated_by_user_id=updated_by_user_id,
            )
            self.files[directory.id] = directory

        updated = replace(
            record,
            path=path,
            content_sha256=content_sha256,
            size_bytes=size_bytes,
            language=language,
            version=record.version + 1,
            updated_at=self._now(),
            updated_by_user_id=updated_by_user_id,
        )
        self.files[file_id] = updated
        return updated

    async def delete_file(
        self, workspace_id: UUID, file_id: UUID
    ) -> DeleteOutcome:
        record = await self.get_file(workspace_id, file_id)
        if record is None:
            return DeleteOutcome.NOT_FOUND
        if record.kind == FileKind.DIR and any(
            file.workspace_id == workspace_id
            and file.path.startswith(f"{record.path}/")
            for file in self.files.values()
        ):
            return DeleteOutcome.NOT_EMPTY
        del self.files[file_id]
        return DeleteOutcome.DELETED

    async def create_revision(
        self,
        revision_id: UUID,
        workspace_id: UUID,
        message: str | None,
        created_by_user_id: UUID,
    ) -> RevisionDetail:
        workspace = self.workspaces.get(workspace_id)
        if workspace is None:
            raise WorkspaceNotFound

        records = await self.list_files(workspace_id)
        file_records = [record for record in records if record.kind == FileKind.FILE]
        if not file_records:
            raise EmptyWorkspace
        if sum(record.size_bytes for record in file_records) > (
            self.max_workspace_bytes
        ):
            raise WorkspaceTooLarge

        sequence = 1 + max(
            (
                revision.sequence
                for revision in self.revisions.values()
                if revision.workspace_id == workspace_id
            ),
            default=0,
        )
        files = [
            RevisionFile(
                path=record.path,
                kind=record.kind,
                language=record.language,
                size_bytes=record.size_bytes,
                sha256=record.content_sha256,
            )
            for record in records
        ]
        revision = RevisionDetail(
            id=revision_id,
            workspace_id=workspace_id,
            sequence=sequence,
            message=message,
            top_module=workspace.top_module,
            simulation_top_module=workspace.simulation_top_module,
            file_count=len(file_records),
            created_by_user_id=created_by_user_id,
            created_at=self._now(),
            files=files,
        )
        self.revisions[revision_id] = revision
        return revision

    async def list_revisions(
        self, workspace_id: UUID
    ) -> list[RevisionSummary]:
        if workspace_id not in self.workspaces:
            raise WorkspaceNotFound
        revisions = sorted(
            (
                revision
                for revision in self.revisions.values()
                if revision.workspace_id == workspace_id
            ),
            key=lambda revision: revision.sequence,
            reverse=True,
        )
        return [
            RevisionSummary(
                id=revision.id,
                workspace_id=revision.workspace_id,
                sequence=revision.sequence,
                message=revision.message,
                top_module=revision.top_module,
                simulation_top_module=revision.simulation_top_module,
                file_count=revision.file_count,
                created_by_user_id=revision.created_by_user_id,
                created_at=revision.created_at,
            )
            for revision in revisions
        ]

    async def get_revision(
        self, workspace_id: UUID, revision_id: UUID
    ) -> RevisionDetail | None:
        revision = self.revisions.get(revision_id)
        if revision is None or revision.workspace_id != workspace_id:
            return None
        return revision


class FakeHdlStorage:
    """In-memory workspace storage implementing the HdlStorage protocol."""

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

    def put(self, key: str, data: BinaryIO, length: int, content_type: str) -> None:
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
