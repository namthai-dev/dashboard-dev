from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from services.hdl_service.apps.errors import WorkspaceNameConflict
from services.hdl_service.domains.entities import (
    FileKind,
    RevisionSummary,
    Workspace,
    WorkspaceDetail,
)
from services.hdl_service.infras.models import (
    FileModel,
    WorkspaceModel,
    WorkspaceRevisionModel,
)


def _file_count_subquery():
    return (
        select(func.count(FileModel.id))
        .where(
            FileModel.workspace_id == WorkspaceModel.id,
            FileModel.kind == FileKind.FILE.value,
        )
        .correlate(WorkspaceModel)
        .scalar_subquery()
    )


def _revision_count_subquery():
    return (
        select(func.count(WorkspaceRevisionModel.id))
        .where(WorkspaceRevisionModel.workspace_id == WorkspaceModel.id)
        .correlate(WorkspaceModel)
        .scalar_subquery()
    )


def _workspace_fields(model: WorkspaceModel) -> dict:
    return {
        "id": model.id,
        "project_id": model.project_id,
        "name": model.name,
        "description": model.description,
        "top_module": model.top_module,
        "simulation_top_module": model.simulation_top_module,
        "created_by_user_id": model.created_by_user_id,
        "created_at": model.created_at,
        "updated_at": model.updated_at,
    }


def _revision_summary(model: WorkspaceRevisionModel) -> RevisionSummary:
    return RevisionSummary(
        id=model.id,
        workspace_id=model.workspace_id,
        sequence=model.sequence,
        message=model.message,
        top_module=model.top_module,
        simulation_top_module=model.simulation_top_module,
        file_count=sum(
            1
            for entry in model.manifest["files"]
            if entry["kind"] == FileKind.FILE.value
        ),
        created_by_user_id=model.created_by_user_id,
        created_at=model.created_at,
    )


class SqlAlchemyHdlRepository:
    """PostgreSQL-backed implementation of the HDL repository port."""

    def __init__(
        self,
        session: AsyncSession,
        max_files: int,
        max_workspace_bytes: int,
    ) -> None:
        self._session = session
        self._max_files = max_files
        self._max_workspace_bytes = max_workspace_bytes

    async def add_workspace(
        self,
        project_id: UUID,
        name: str,
        description: str | None,
        created_by_user_id: UUID,
    ) -> Workspace:
        model = WorkspaceModel(
            project_id=project_id,
            name=name,
            description=description,
            created_by_user_id=created_by_user_id,
        )
        self._session.add(model)

        try:
            await self._session.commit()
        except IntegrityError as error:
            await self._session.rollback()
            raise WorkspaceNameConflict from error

        await self._session.refresh(model)
        return Workspace(**_workspace_fields(model))

    async def list_workspaces(self, project_id: UUID) -> list[Workspace]:
        models = await self._session.scalars(
            select(WorkspaceModel)
            .where(WorkspaceModel.project_id == project_id)
            .order_by(WorkspaceModel.created_at.desc(), WorkspaceModel.id.desc())
        )
        return [Workspace(**_workspace_fields(model)) for model in models]

    async def get_workspace(self, workspace_id: UUID) -> WorkspaceDetail | None:
        row = (
            await self._session.execute(
                select(
                    WorkspaceModel,
                    _file_count_subquery(),
                    _revision_count_subquery(),
                ).where(WorkspaceModel.id == workspace_id)
            )
        ).first()
        if row is None:
            return None

        model, file_count, revision_count = row
        latest = await self._session.scalar(
            select(WorkspaceRevisionModel)
            .where(WorkspaceRevisionModel.workspace_id == workspace_id)
            .order_by(WorkspaceRevisionModel.sequence.desc())
            .limit(1)
        )
        return WorkspaceDetail(
            **_workspace_fields(model),
            file_count=file_count,
            revision_count=revision_count,
            latest_revision=_revision_summary(latest) if latest is not None else None,
        )

    async def update_workspace(
        self,
        workspace_id: UUID,
        name: str,
        description: str | None,
        top_module: str | None,
        simulation_top_module: str | None,
    ) -> WorkspaceDetail | None:
        model = await self._session.get(WorkspaceModel, workspace_id)
        if model is None:
            return None

        model.name = name
        model.description = description
        model.top_module = top_module
        model.simulation_top_module = simulation_top_module

        try:
            await self._session.commit()
        except IntegrityError as error:
            await self._session.rollback()
            raise WorkspaceNameConflict from error

        await self._session.refresh(model)
        return await self.get_workspace(workspace_id)
