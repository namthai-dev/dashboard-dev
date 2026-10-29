from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from services.pnr_service.domains.entities import PnrRun, RunStatus
from services.pnr_service.infras.models import PnrRunModel


def _to_domain(model: PnrRunModel) -> PnrRun:
    return PnrRun(
        id=model.id,
        project_id=model.project_id,
        handoff_id=model.handoff_id,
        deliverable_id=model.deliverable_id,
        status=RunStatus(model.status),
        metrics=model.metrics,
        error_message=model.error_message,
        version=model.version,
        created_by_user_id=model.created_by_user_id,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


class SqlAlchemyPnrRunRepository:
    """PostgreSQL-backed implementation of the PnR run repository port."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(
        self,
        run_id: UUID,
        project_id: UUID,
        handoff_id: UUID,
        deliverable_id: UUID,
        created_by_user_id: UUID,
    ) -> PnrRun:
        model = PnrRunModel(
            id=run_id,
            project_id=project_id,
            handoff_id=handoff_id,
            deliverable_id=deliverable_id,
            status=RunStatus.QUEUED.value,
            created_by_user_id=created_by_user_id,
        )
        self._session.add(model)
        await self._session.commit()
        await self._session.refresh(model)
        return _to_domain(model)

    async def get(self, run_id: UUID) -> PnrRun | None:
        model = await self._session.get(PnrRunModel, run_id)
        return _to_domain(model) if model is not None else None

    async def list_for_project(self, project_id: UUID) -> list[PnrRun]:
        models = await self._session.scalars(
            select(PnrRunModel)
            .where(PnrRunModel.project_id == project_id)
            .order_by(PnrRunModel.created_at.desc(), PnrRunModel.id.desc())
        )
        return [_to_domain(model) for model in models]

    async def cancel_queued(self, run_id: UUID) -> PnrRun | None:
        result = await self._session.execute(
            update(PnrRunModel)
            .where(
                PnrRunModel.id == run_id,
                PnrRunModel.status == RunStatus.QUEUED.value,
            )
            .values(
                status=RunStatus.CANCELLED.value,
                version=PnrRunModel.version + 1,
            )
            .returning(PnrRunModel)
            .execution_options(synchronize_session=False)
        )
        model = result.scalar_one_or_none()
        if model is None:
            await self._session.rollback()
            return None
        await self._session.commit()
        return _to_domain(model)
