from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from services.dv_service.domains.entities import (
    DvRun,
    DvTest,
    DvTestStatus,
    RunStatus,
)
from services.dv_service.infras.models import DvRunModel, DvTestModel


def _to_domain(model: DvRunModel) -> DvRun:
    return DvRun(
        id=model.id,
        project_id=model.project_id,
        handoff_id=model.handoff_id,
        deliverable_id=model.deliverable_id,
        status=RunStatus(model.status),
        error_message=model.error_message,
        version=model.version,
        bundle_key=model.bundle_key,
        bundle_sha256=model.bundle_sha256,
        bundle_size_bytes=model.bundle_size_bytes,
        created_by_user_id=model.created_by_user_id,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


def _test_to_domain(model: DvTestModel) -> DvTest:
    return DvTest(
        id=model.id,
        run_id=model.run_id,
        name=model.name,
        top_module=model.top_module,
        status=DvTestStatus(model.status),
        exit_code=model.exit_code,
        log_artifact_id=model.log_artifact_id,
        vcd_artifact_id=model.vcd_artifact_id,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


class SqlAlchemyDvRunRepository:
    """PostgreSQL-backed implementation of the DV run repository port."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(
        self,
        run_id: UUID,
        project_id: UUID,
        handoff_id: UUID,
        deliverable_id: UUID,
        created_by_user_id: UUID,
    ) -> DvRun:
        model = DvRunModel(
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

    async def get(self, run_id: UUID) -> DvRun | None:
        model = await self._session.get(DvRunModel, run_id)
        return _to_domain(model) if model is not None else None

    async def list_for_project(self, project_id: UUID) -> list[DvRun]:
        models = await self._session.scalars(
            select(DvRunModel)
            .where(DvRunModel.project_id == project_id)
            .order_by(DvRunModel.created_at.desc(), DvRunModel.id.desc())
        )
        return [_to_domain(model) for model in models]

    async def cancel_queued(self, run_id: UUID) -> DvRun | None:
        result = await self._session.execute(
            update(DvRunModel)
            .where(
                DvRunModel.id == run_id,
                DvRunModel.status == RunStatus.QUEUED.value,
            )
            .values(
                status=RunStatus.CANCELLED.value,
                version=DvRunModel.version + 1,
            )
            .returning(DvRunModel)
            .execution_options(synchronize_session=False)
        )
        model = result.scalar_one_or_none()
        if model is None:
            await self._session.rollback()
            return None
        await self._session.commit()
        return _to_domain(model)

    async def tests(self, run_id: UUID) -> list[DvTest]:
        models = await self._session.scalars(
            select(DvTestModel)
            .where(DvTestModel.run_id == run_id)
            .order_by(DvTestModel.name)
        )
        return [_test_to_domain(model) for model in models]

    async def record_prepared(
        self,
        run_id: UUID,
        bundle_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
        tests: list[DvTest],
    ) -> DvRun | None:
        result = await self._session.execute(
            update(DvRunModel)
            .where(
                DvRunModel.id == run_id,
                DvRunModel.status == RunStatus.QUEUED.value,
            )
            .values(
                bundle_key=bundle_key,
                bundle_sha256=bundle_sha256,
                bundle_size_bytes=bundle_size_bytes,
                version=DvRunModel.version + 1,
            )
            .returning(DvRunModel)
            .execution_options(synchronize_session=False)
        )
        model = result.scalar_one_or_none()
        if model is None:
            await self._session.rollback()
            return None

        self._session.add_all(
            DvTestModel(
                id=test.id,
                run_id=test.run_id,
                name=test.name,
                top_module=test.top_module,
                status=test.status.value,
                exit_code=test.exit_code,
                log_artifact_id=test.log_artifact_id,
                vcd_artifact_id=test.vcd_artifact_id,
                created_at=test.created_at,
                updated_at=test.updated_at,
            )
            for test in tests
        )
        try:
            await self._session.commit()
        except IntegrityError:
            # A concurrent prepare already recorded this run's tests.
            await self._session.rollback()
            return await self.get(run_id)

        await self._session.refresh(model)
        return _to_domain(model)

    async def fail_run(self, run_id: UUID, error_message: str) -> DvRun | None:
        result = await self._session.execute(
            update(DvRunModel)
            .where(
                DvRunModel.id == run_id,
                DvRunModel.status == RunStatus.QUEUED.value,
            )
            .values(
                status=RunStatus.FAILED.value,
                error_message=error_message,
                version=DvRunModel.version + 1,
            )
            .returning(DvRunModel)
            .execution_options(synchronize_session=False)
        )
        model = result.scalar_one_or_none()
        if model is None:
            await self._session.rollback()
            return None
        await self._session.commit()
        return _to_domain(model)
