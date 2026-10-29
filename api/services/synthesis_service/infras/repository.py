from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from services.synthesis_service.domains.entities import RunStatus, SynthesisRun
from services.synthesis_service.infras.models import SynthesisRunModel


def _to_domain(model: SynthesisRunModel) -> SynthesisRun:
    return SynthesisRun(
        id=model.id,
        project_id=model.project_id,
        handoff_id=model.handoff_id,
        deliverable_id=model.deliverable_id,
        top_module=model.top_module,
        status=RunStatus(model.status),
        metrics=model.metrics,
        error_message=model.error_message,
        version=model.version,
        created_by_user_id=model.created_by_user_id,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


class SqlAlchemySynthesisRunRepository:
    """PostgreSQL-backed implementation of the synthesis run repository port."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(
        self,
        run_id: UUID,
        project_id: UUID,
        handoff_id: UUID,
        deliverable_id: UUID,
        top_module: str,
        created_by_user_id: UUID,
    ) -> SynthesisRun:
        model = SynthesisRunModel(
            id=run_id,
            project_id=project_id,
            handoff_id=handoff_id,
            deliverable_id=deliverable_id,
            top_module=top_module,
            status=RunStatus.QUEUED.value,
            created_by_user_id=created_by_user_id,
        )
        self._session.add(model)
        await self._session.commit()
        await self._session.refresh(model)
        return _to_domain(model)

    async def get(self, run_id: UUID) -> SynthesisRun | None:
        model = await self._session.get(SynthesisRunModel, run_id)
        return _to_domain(model) if model is not None else None

    async def list_for_project(self, project_id: UUID) -> list[SynthesisRun]:
        models = await self._session.scalars(
            select(SynthesisRunModel)
            .where(SynthesisRunModel.project_id == project_id)
            .order_by(
                SynthesisRunModel.created_at.desc(), SynthesisRunModel.id.desc()
            )
        )
        return [_to_domain(model) for model in models]

    async def cancel_queued(self, run_id: UUID) -> SynthesisRun | None:
        result = await self._session.execute(
            update(SynthesisRunModel)
            .where(
                SynthesisRunModel.id == run_id,
                SynthesisRunModel.status == RunStatus.QUEUED.value,
            )
            .values(
                status=RunStatus.CANCELLED.value,
                version=SynthesisRunModel.version + 1,
            )
            .returning(SynthesisRunModel)
            .execution_options(synchronize_session=False)
        )
        model = result.scalar_one_or_none()
        if model is None:
            await self._session.rollback()
            return None
        await self._session.commit()
        return _to_domain(model)
