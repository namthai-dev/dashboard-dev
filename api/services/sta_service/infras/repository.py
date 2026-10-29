from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from services.sta_service.domains.entities import RunStatus, StaRun
from services.sta_service.infras.models import StaRunModel


def _to_domain(model: StaRunModel) -> StaRun:
    return StaRun(
        id=model.id,
        project_id=model.project_id,
        handoff_id=model.handoff_id,
        deliverable_id=model.deliverable_id,
        netlist_artifact_id=model.netlist_artifact_id,
        constraints_artifact_id=model.constraints_artifact_id,
        corner=model.corner,
        status=RunStatus(model.status),
        metrics=model.metrics,
        error_message=model.error_message,
        version=model.version,
        created_by_user_id=model.created_by_user_id,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


class SqlAlchemyStaRunRepository:
    """PostgreSQL-backed implementation of the STA run repository port."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(
        self,
        run_id: UUID,
        project_id: UUID,
        handoff_id: UUID,
        deliverable_id: UUID,
        netlist_artifact_id: UUID,
        constraints_artifact_id: UUID,
        corner: str,
        created_by_user_id: UUID,
    ) -> StaRun:
        model = StaRunModel(
            id=run_id,
            project_id=project_id,
            handoff_id=handoff_id,
            deliverable_id=deliverable_id,
            netlist_artifact_id=netlist_artifact_id,
            constraints_artifact_id=constraints_artifact_id,
            corner=corner,
            status=RunStatus.QUEUED.value,
            created_by_user_id=created_by_user_id,
        )
        self._session.add(model)
        await self._session.commit()
        await self._session.refresh(model)
        return _to_domain(model)

    async def get(self, run_id: UUID) -> StaRun | None:
        model = await self._session.get(StaRunModel, run_id)
        return _to_domain(model) if model is not None else None

    async def list_for_project(self, project_id: UUID) -> list[StaRun]:
        models = await self._session.scalars(
            select(StaRunModel)
            .where(StaRunModel.project_id == project_id)
            .order_by(StaRunModel.created_at.desc(), StaRunModel.id.desc())
        )
        return [_to_domain(model) for model in models]

    async def cancel_queued(self, run_id: UUID) -> StaRun | None:
        result = await self._session.execute(
            update(StaRunModel)
            .where(
                StaRunModel.id == run_id,
                StaRunModel.status == RunStatus.QUEUED.value,
            )
            .values(
                status=RunStatus.CANCELLED.value,
                version=StaRunModel.version + 1,
            )
            .returning(StaRunModel)
            .execution_options(synchronize_session=False)
        )
        model = result.scalar_one_or_none()
        if model is None:
            await self._session.rollback()
            return None
        await self._session.commit()
        return _to_domain(model)
