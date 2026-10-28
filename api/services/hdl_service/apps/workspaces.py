from uuid import UUID

from services.hdl_service.apps.errors import WorkspaceNotFound
from services.hdl_service.apps.ports import HdlRepository
from services.hdl_service.domains.entities import Workspace, WorkspaceDetail


async def create_workspace(
    repository: HdlRepository,
    project_id: UUID,
    name: str,
    description: str | None,
    created_by_user_id: UUID,
) -> Workspace:
    """Create a workspace in a project for the given user."""
    return await repository.add_workspace(
        project_id, name, description, created_by_user_id
    )


async def list_workspaces(
    repository: HdlRepository, project_id: UUID
) -> list[Workspace]:
    """Return every workspace in a project, newest first."""
    return await repository.list_workspaces(project_id)


async def get_workspace(
    repository: HdlRepository, workspace_id: UUID
) -> WorkspaceDetail:
    """Return a workspace's detail or raise WorkspaceNotFound."""
    workspace = await repository.get_workspace(workspace_id)
    if workspace is None:
        raise WorkspaceNotFound
    return workspace


async def update_workspace(
    repository: HdlRepository,
    workspace_id: UUID,
    name: str,
    description: str | None,
    top_module: str | None,
    simulation_top_module: str | None,
) -> WorkspaceDetail:
    """Replace a workspace's editable fields or raise WorkspaceNotFound."""
    workspace = await repository.update_workspace(
        workspace_id, name, description, top_module, simulation_top_module
    )
    if workspace is None:
        raise WorkspaceNotFound
    return workspace
