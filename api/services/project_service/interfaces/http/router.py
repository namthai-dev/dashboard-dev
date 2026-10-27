from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from services.project_service.apps.errors import (
    ProjectNameAlreadyExists,
    ProjectNotFound,
)
from services.project_service.apps.get_greeting import get_greeting
from services.project_service.apps.projects import (
    create_project as create_project_use_case,
)
from services.project_service.apps.projects import get_project, list_projects
from services.project_service.domains.project import Project
from services.project_service.interfaces.http.dependencies import (
    CurrentUserId,
    ProjectRepositoryDep,
)
from services.project_service.interfaces.http.schemas import (
    GreetingResponse,
    ProjectCreate,
    ProjectResponse,
)

router = APIRouter()


def _project_response(project: Project) -> ProjectResponse:
    """Convert a project domain object into its HTTP representation."""
    return ProjectResponse.model_validate(project, from_attributes=True)


@router.get("/health")
def health() -> dict[str, str]:
    """Report service liveness."""
    return {"status": "ok"}


@router.get("/api/v1/hello", response_model=GreetingResponse)
def hello() -> GreetingResponse:
    """Return the greeting displayed on the dashboard home page."""
    greeting = get_greeting()
    return GreetingResponse(message=greeting.message)


@router.post(
    "/api/v1/projects",
    status_code=status.HTTP_201_CREATED,
    response_model=ProjectResponse,
)
async def create_project(
    payload: ProjectCreate,
    repository: ProjectRepositoryDep,
    current_user_id: CurrentUserId,
) -> ProjectResponse:
    """Create a project owned by the signed-in user."""
    try:
        project = await create_project_use_case(
            repository, payload.name, payload.description, current_user_id
        )
    except ProjectNameAlreadyExists as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Project name already exists",
        ) from error
    return _project_response(project)


@router.get("/api/v1/projects", response_model=list[ProjectResponse])
async def list_all_projects(
    repository: ProjectRepositoryDep,
    current_user_id: CurrentUserId,
) -> list[ProjectResponse]:
    """Return every project, newest-first."""
    projects = await list_projects(repository)
    return [_project_response(project) for project in projects]


@router.get("/api/v1/projects/{project_id}", response_model=ProjectResponse)
async def get_project_by_id(
    repository: ProjectRepositoryDep,
    current_user_id: CurrentUserId,
    project_id: UUID,
) -> ProjectResponse:
    """Return the project with the id, or 404."""
    try:
        project = await get_project(repository, project_id)
    except ProjectNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Project not found"
        ) from error
    return _project_response(project)
