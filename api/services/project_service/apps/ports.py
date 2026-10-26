from typing import Protocol
from uuid import UUID

from services.project_service.domains.project import Project


class ProjectRepository(Protocol):
    """Persistence port for projects."""

    async def add(
        self, name: str, description: str | None, created_by_user_id: UUID
    ) -> Project: ...

    async def list_all(self) -> list[Project]: ...

    async def get_by_id(self, project_id: UUID) -> Project | None: ...

    async def get_by_name(self, name: str) -> Project | None: ...
