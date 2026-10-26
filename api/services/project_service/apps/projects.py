from uuid import UUID

from services.project_service.apps.errors import (
    ProjectNameAlreadyExists,
    ProjectNotFound,
)
from services.project_service.apps.ports import ProjectRepository
from services.project_service.domains.project import Project


async def create_project(
    repository: ProjectRepository,
    name: str,
    description: str | None,
    created_by_user_id: UUID,
) -> Project:
    """Create a project with a unique, whitespace-trimmed name."""
    normalized_name = name.strip()

    if await repository.get_by_name(normalized_name) is not None:
        raise ProjectNameAlreadyExists

    return await repository.add(normalized_name, description, created_by_user_id)


async def list_projects(repository: ProjectRepository) -> list[Project]:
    """Return all projects newest-first."""
    projects = await repository.list_all()
    return sorted(projects, key=lambda project: project.created_at, reverse=True)


async def get_project(repository: ProjectRepository, project_id: UUID) -> Project:
    """Return the project with the id or raise ProjectNotFound."""
    project = await repository.get_by_id(project_id)
    if project is None:
        raise ProjectNotFound
    return project
