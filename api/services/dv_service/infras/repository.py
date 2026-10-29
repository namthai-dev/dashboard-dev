from datetime import datetime
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from services.dv_service.domains.entities import (
    ArtifactKind,
    DvRelease,
    DvRun,
    DvRunArtifact,
    DvTest,
    DvTestStatus,
    RunStatus,
)
from services.dv_service.infras.models import (
    DvReleaseModel,
    DvRunArtifactModel,
    DvRunModel,
    DvTestModel,
)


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


def _artifact_to_domain(model: DvRunArtifactModel) -> DvRunArtifact:
    return DvRunArtifact(
        id=model.id,
        run_id=model.run_id,
        kind=ArtifactKind(model.kind),
        filename=model.filename,
        content_type=model.content_type,
        size_bytes=model.size_bytes,
        sha256=model.sha256,
        object_key=model.object_key,
        created_at=model.created_at,
    )


def _release_to_domain(model: DvReleaseModel) -> DvRelease:
    return DvRelease(
        id=model.id,
        run_id=model.run_id,
        evidence=model.evidence,
        bundle_object_key=model.bundle_object_key,
        bundle_sha256=model.bundle_sha256,
        bundle_size_bytes=model.bundle_size_bytes,
        published_by_user_id=model.published_by_user_id,
        published_at=model.published_at,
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

    async def claim_run(self, run_id: UUID) -> DvRun | None:
        result = await self._session.execute(
            update(DvRunModel)
            .where(
                DvRunModel.id == run_id,
                DvRunModel.status == RunStatus.QUEUED.value,
            )
            .values(
                status=RunStatus.RUNNING.value,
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

    async def finish_run(
        self, run_id: UUID, status: RunStatus, error_message: str | None
    ) -> DvRun | None:
        result = await self._session.execute(
            update(DvRunModel)
            .where(
                DvRunModel.id == run_id,
                DvRunModel.status == RunStatus.RUNNING.value,
            )
            .values(
                status=status.value,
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

    async def mark_stale_runs_failed(self, cutoff: datetime) -> int:
        result = await self._session.execute(
            update(DvRunModel)
            .where(
                DvRunModel.status == RunStatus.RUNNING.value,
                DvRunModel.updated_at < cutoff,
            )
            .values(
                status=RunStatus.FAILED.value,
                error_message="Worker restarted while the run was executing",
                version=DvRunModel.version + 1,
            )
            .execution_options(synchronize_session=False)
        )
        await self._session.commit()
        return result.rowcount

    async def record_test_result(
        self,
        test_id: UUID,
        status: DvTestStatus,
        exit_code: int | None,
        log_artifact_id: UUID | None,
        vcd_artifact_id: UUID | None,
    ) -> bool:
        result = await self._session.execute(
            update(DvTestModel)
            .where(DvTestModel.id == test_id)
            .values(
                status=status.value,
                exit_code=exit_code,
                log_artifact_id=log_artifact_id,
                vcd_artifact_id=vcd_artifact_id,
                updated_at=func.now(),
            )
            .execution_options(synchronize_session=False)
        )
        await self._session.commit()
        return result.rowcount > 0

    async def add_artifact(
        self,
        artifact_id: UUID,
        run_id: UUID,
        kind: ArtifactKind,
        filename: str,
        content_type: str,
        size_bytes: int,
        sha256: str,
        object_key: str,
    ) -> DvRunArtifact:
        model = DvRunArtifactModel(
            id=artifact_id,
            run_id=run_id,
            kind=kind.value,
            filename=filename,
            content_type=content_type,
            size_bytes=size_bytes,
            sha256=sha256,
            object_key=object_key,
        )
        self._session.add(model)
        await self._session.commit()
        await self._session.refresh(model)
        return _artifact_to_domain(model)

    async def get_artifact(self, artifact_id: UUID) -> DvRunArtifact | None:
        model = await self._session.get(DvRunArtifactModel, artifact_id)
        return _artifact_to_domain(model) if model is not None else None

    async def artifacts_for_run(self, run_id: UUID) -> list[DvRunArtifact]:
        models = await self._session.scalars(
            select(DvRunArtifactModel)
            .where(DvRunArtifactModel.run_id == run_id)
            .order_by(DvRunArtifactModel.created_at, DvRunArtifactModel.id)
        )
        return [_artifact_to_domain(model) for model in models]

    async def get_release_for_run(self, run_id: UUID) -> DvRelease | None:
        model = await self._session.scalar(
            select(DvReleaseModel).where(DvReleaseModel.run_id == run_id)
        )
        return _release_to_domain(model) if model is not None else None

    async def get_release(self, release_id: UUID) -> DvRelease | None:
        model = await self._session.get(DvReleaseModel, release_id)
        return _release_to_domain(model) if model is not None else None

    async def add_release(
        self,
        release_id: UUID,
        run_id: UUID,
        evidence: dict,
        bundle_object_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
        published_by_user_id: UUID,
    ) -> DvRelease:
        model = DvReleaseModel(
            id=release_id,
            run_id=run_id,
            evidence=evidence,
            bundle_object_key=bundle_object_key,
            bundle_sha256=bundle_sha256,
            bundle_size_bytes=bundle_size_bytes,
            published_by_user_id=published_by_user_id,
        )
        self._session.add(model)
        try:
            await self._session.commit()
        except IntegrityError:
            # A concurrent publish won the race; return its release unchanged.
            await self._session.rollback()
            existing = await self.get_release_for_run(run_id)
            if existing is None:
                raise
            return existing
        await self._session.refresh(model)
        return _release_to_domain(model)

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
