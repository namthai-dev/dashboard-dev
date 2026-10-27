from dataclasses import replace
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

from services.hdl_service.apps.errors import WorkspaceNameConflict
from services.hdl_service.domains.entities import (
    FileKind,
    FileRecord,
    RevisionDetail,
    Workspace,
    WorkspaceDetail,
)

_EPOCH = datetime(2026, 1, 1, tzinfo=UTC)


class FakeHdlRepository:
    """In-memory HDL repository implementing the workspace methods."""

    def __init__(self) -> None:
        self.workspaces: dict[UUID, Workspace] = {}
        self.files: dict[UUID, FileRecord] = {}
        self.revisions: dict[UUID, RevisionDetail] = {}
        self._tick = 0

    def _now(self) -> datetime:
        """Return a strictly increasing timestamp so ordering is deterministic."""
        self._tick += 1
        return _EPOCH + timedelta(seconds=self._tick)

    def _detail(self, workspace: Workspace) -> WorkspaceDetail:
        file_count = sum(
            1
            for file in self.files.values()
            if file.workspace_id == workspace.id and file.kind is FileKind.FILE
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
