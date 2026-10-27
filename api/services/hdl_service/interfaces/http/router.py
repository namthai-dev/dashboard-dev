from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from services.hdl_service.apps.errors import (
    WorkspaceNameConflict,
    WorkspaceNotFound,
)
from services.hdl_service.apps.workspaces import (
    create_workspace as create_workspace_use_case,
)
from services.hdl_service.apps.workspaces import (
    get_workspace as get_workspace_use_case,
)
from services.hdl_service.apps.workspaces import (
    list_workspaces as list_workspaces_use_case,
)
from services.hdl_service.apps.workspaces import (
    update_workspace as update_workspace_use_case,
)
from services.hdl_service.domains.paths import InvalidIdentifier, validate_identifier
from services.hdl_service.interfaces.http.dependencies import (
    CurrentUserId,
    HdlRepositoryDep,
)
from services.hdl_service.interfaces.http.schemas import (
    WorkspaceCreate,
    WorkspaceDetailResponse,
    WorkspaceResponse,
    WorkspaceUpdate,
)

router = APIRouter(prefix="/api/v1", tags=["hdl"])


def _validated_top_module(value: str | None) -> str | None:
    """Validate an HDL identifier, leaving a null top module untouched."""
    if value is None:
        return None
    try:
        return validate_identifier(value)
    except InvalidIdentifier as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid top module",
        ) from error


@router.post(
    "/projects/{project_id}/workspaces",
    status_code=status.HTTP_201_CREATED,
    response_model=WorkspaceResponse,
)
async def create_workspace(
    project_id: UUID,
    payload: WorkspaceCreate,
    repository: HdlRepositoryDep,
    current_user_id: CurrentUserId,
) -> WorkspaceResponse:
    """Create a workspace in a project owned by the signed-in user."""
    try:
        workspace = await create_workspace_use_case(
            repository,
            project_id,
            payload.name,
            payload.description,
            current_user_id,
        )
    except WorkspaceNameConflict as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Workspace name already exists",
        ) from error
    return WorkspaceResponse.model_validate(workspace)


@router.get(
    "/projects/{project_id}/workspaces", response_model=list[WorkspaceResponse]
)
async def list_project_workspaces(
    project_id: UUID,
    repository: HdlRepositoryDep,
    current_user_id: CurrentUserId,
) -> list[WorkspaceResponse]:
    """Return a project's workspaces newest-first."""
    workspaces = await list_workspaces_use_case(repository, project_id)
    return [WorkspaceResponse.model_validate(workspace) for workspace in workspaces]


@router.get("/workspaces/{workspace_id}", response_model=WorkspaceDetailResponse)
async def get_workspace(
    workspace_id: UUID,
    repository: HdlRepositoryDep,
    current_user_id: CurrentUserId,
) -> WorkspaceDetailResponse:
    """Return a workspace with its counts and latest revision, or 404."""
    try:
        workspace = await get_workspace_use_case(repository, workspace_id)
    except WorkspaceNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found"
        ) from error
    return WorkspaceDetailResponse.model_validate(workspace)


@router.patch("/workspaces/{workspace_id}", response_model=WorkspaceDetailResponse)
async def update_workspace(
    workspace_id: UUID,
    payload: WorkspaceUpdate,
    repository: HdlRepositoryDep,
    current_user_id: CurrentUserId,
) -> WorkspaceDetailResponse:
    """Update the supplied workspace fields; explicit nulls clear values."""
    try:
        current = await get_workspace_use_case(repository, workspace_id)
    except WorkspaceNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found"
        ) from error

    provided = payload.model_fields_set
    if "name" in provided and payload.name is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Workspace name cannot be null",
        )

    name = payload.name if "name" in provided else current.name
    description = (
        payload.description if "description" in provided else current.description
    )
    top_module = (
        payload.top_module if "top_module" in provided else current.top_module
    )
    simulation_top_module = (
        payload.simulation_top_module
        if "simulation_top_module" in provided
        else current.simulation_top_module
    )

    try:
        workspace = await update_workspace_use_case(
            repository,
            workspace_id,
            name,
            description,
            _validated_top_module(top_module),
            _validated_top_module(simulation_top_module),
        )
    except WorkspaceNameConflict as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Workspace name already exists",
        ) from error
    return WorkspaceDetailResponse.model_validate(workspace)
