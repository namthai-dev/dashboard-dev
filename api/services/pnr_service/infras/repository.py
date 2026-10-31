from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from services.pnr_service.domains.entities import (
    ArtifactKind,
    PnrRelease,
    PnrRun,
    PnrRunArtifact,
    RunStatus,
)
from services.pnr_service.infras.models import (
    PnrRunArtifactModel,
    PnrRunModel,
    PnrRunReleaseModel,
)


def _to_domain(model: PnrRunModel) -> PnrRun:
    return PnrRun(
        id=model.id,
        project_id=model.project_id,
        handoff_id=model.handoff_id,
        deliverable_id=model.deliverable_id,
        inputs=model.inputs,
        status=RunStatus(model.status),
        metrics=model.metrics,
        error_message=model.error_message,
        version=model.version,
        bundle_key=model.bundle_key,
        bundle_sha256=model.bundle_sha256,
        bundle_size_bytes=model.bundle_size_bytes,
        created_by_user_id=model.created_by_user_id,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


def _artifact_to_domain(model: PnrRunArtifactModel) -> PnrRunArtifact:
    return PnrRunArtifact(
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


def _release_to_domain(model: PnrRunReleaseModel) -> PnrRelease:
    return PnrRelease(
        id=model.id,
        run_id=model.run_id,
        evidence=model.evidence,
        bundle_object_key=model.bundle_object_key,
        bundle_sha256=model.bundle_sha256,
        bundle_size_bytes=model.bundle_size_bytes,
        published_by_user_id=model.published_by_user_id,
        published_at=model.published_at,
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

    async def record_prepared(
        self,
        run_id: UUID,
        bundle_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
    ) -> PnrRun | None:
        result = await self._session.execute(
            update(PnrRunModel)
            .where(
                PnrRunModel.id == run_id,
                PnrRunModel.status == RunStatus.QUEUED.value,
            )
            .values(
                bundle_key=bundle_key,
                bundle_sha256=bundle_sha256,
                bundle_size_bytes=bundle_size_bytes,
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

    async def record_inputs(self, run_id: UUID, inputs: dict) -> PnrRun | None:
        result = await self._session.execute(
            update(PnrRunModel)
            .where(
                PnrRunModel.id == run_id,
                PnrRunModel.status == RunStatus.RUNNING.value,
            )
            .values(inputs=inputs, version=PnrRunModel.version + 1)
            .returning(PnrRunModel)
            .execution_options(synchronize_session=False)
        )
        model = result.scalar_one_or_none()
        if model is None:
            await self._session.rollback()
            return None
        await self._session.commit()
        return _to_domain(model)

    async def claim_run(self, run_id: UUID) -> PnrRun | None:
        result = await self._session.execute(
            update(PnrRunModel)
            .where(
                PnrRunModel.id == run_id,
                PnrRunModel.status == RunStatus.QUEUED.value,
            )
            .values(
                status=RunStatus.RUNNING.value,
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

    async def finish_run(
        self,
        run_id: UUID,
        status: RunStatus,
        metrics: dict | None,
        error_message: str | None,
    ) -> PnrRun | None:
        result = await self._session.execute(
            update(PnrRunModel)
            .where(
                PnrRunModel.id == run_id,
                PnrRunModel.status == RunStatus.RUNNING.value,
            )
            .values(
                status=status.value,
                metrics=metrics,
                error_message=error_message,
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

    async def mark_stale_runs_failed(self, cutoff: datetime) -> int:
        result = await self._session.execute(
            update(PnrRunModel)
            .where(
                PnrRunModel.status == RunStatus.RUNNING.value,
                PnrRunModel.updated_at < cutoff,
            )
            .values(
                status=RunStatus.FAILED.value,
                error_message="Worker restarted while the run was executing",
                version=PnrRunModel.version + 1,
            )
            .execution_options(synchronize_session=False)
        )
        await self._session.commit()
        return result.rowcount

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
    ) -> PnrRunArtifact:
        model = PnrRunArtifactModel(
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

    async def artifacts_for_run(self, run_id: UUID) -> list[PnrRunArtifact]:
        models = await self._session.scalars(
            select(PnrRunArtifactModel)
            .where(PnrRunArtifactModel.run_id == run_id)
            .order_by(
                PnrRunArtifactModel.created_at, PnrRunArtifactModel.id
            )
        )
        return [_artifact_to_domain(model) for model in models]

    async def get_artifact(self, artifact_id: UUID) -> PnrRunArtifact | None:
        model = await self._session.get(PnrRunArtifactModel, artifact_id)
        return _artifact_to_domain(model) if model is not None else None

    async def get_release_for_run(self, run_id: UUID) -> PnrRelease | None:
        model = await self._session.scalar(
            select(PnrRunReleaseModel).where(PnrRunReleaseModel.run_id == run_id)
        )
        return _release_to_domain(model) if model is not None else None

    async def get_release(self, release_id: UUID) -> PnrRelease | None:
        model = await self._session.get(PnrRunReleaseModel, release_id)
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
    ) -> PnrRelease:
        model = PnrRunReleaseModel(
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
