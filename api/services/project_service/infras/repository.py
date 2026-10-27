from uuid import UUID

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from services.project_service.apps.errors import ProjectNameAlreadyExists
from services.project_service.domains.project import Project
from services.project_service.infras.models import ProjectModel


def _to_domain(model: ProjectModel) -> Project:
    return Project(
        id=model.id,
        name=model.name,
        description=model.description,
        created_by_user_id=model.created_by_user_id,
        created_at=model.created_at,
    )


class SqlAlchemyProjectRepository:
    """PostgreSQL-backed implementation of the project repository port."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(
        self, name: str, description: str | None, created_by_user_id: UUID
    ) -> Project:
        model = ProjectModel(
            name=name,
            description=description,
            created_by_user_id=created_by_user_id,
        )
        self._session.add(model)

        try:
            await self._session.commit()
        except IntegrityError as error:
            await self._session.rollback()
            raise ProjectNameAlreadyExists from error

        await self._session.refresh(model)
        return _to_domain(model)

    async def list_all(self) -> list[Project]:
        models = await self._session.scalars(
            select(ProjectModel).order_by(
                ProjectModel.created_at.desc(), ProjectModel.id.desc()
            )
        )
        return [_to_domain(model) for model in models]

    async def get_by_id(self, project_id: UUID) -> Project | None:
        model = await self._session.get(ProjectModel, project_id)
        return _to_domain(model) if model is not None else None

    async def get_by_name(self, name: str) -> Project | None:
        model = await self._session.scalar(
            select(ProjectModel).where(ProjectModel.name == name)
        )
        return _to_domain(model) if model is not None else None
