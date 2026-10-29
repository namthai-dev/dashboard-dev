from datetime import datetime
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from services.synthesis_service.domains.entities import (
    ArtifactKind,
    RunStatus,
    SynthesisRelease,
    SynthesisRun,
    SynthesisRunArtifact,
)
from services.synthesis_service.infras.models import (
    SynthesisRunArtifactModel,
    SynthesisRunModel,
    SynthesisRunReleaseModel,
)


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
        bundle_key=model.bundle_key,
        bundle_sha256=model.bundle_sha256,
        bundle_size_bytes=model.bundle_size_bytes,
        created_by_user_id=model.created_by_user_id,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


def _artifact_to_domain(
    model: SynthesisRunArtifactModel,
) -> SynthesisRunArtifact:
    return SynthesisRunArtifact(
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


def _release_to_domain(
    model: SynthesisRunReleaseModel,
) -> SynthesisRelease:
    return SynthesisRelease(
        id=model.id,
        run_id=model.run_id,
        evidence=model.evidence,
        bundle_object_key=model.bundle_object_key,
        bundle_sha256=model.bundle_sha256,
        bundle_size_bytes=model.bundle_size_bytes,
        published_by_user_id=model.published_by_user_id,
        published_at=model.published_at,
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

    async def record_prepared(
        self,
        run_id: UUID,
        bundle_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
    ) -> SynthesisRun | None:
        result = await self._session.execute(
            update(SynthesisRunModel)
            .where(
                SynthesisRunModel.id == run_id,
                SynthesisRunModel.status == RunStatus.QUEUED.value,
            )
            .values(
                bundle_key=bundle_key,
                bundle_sha256=bundle_sha256,
                bundle_size_bytes=bundle_size_bytes,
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

    async def claim_run(self, run_id: UUID) -> SynthesisRun | None:
        result = await self._session.execute(
            update(SynthesisRunModel)
            .where(
                SynthesisRunModel.id == run_id,
                SynthesisRunModel.status == RunStatus.QUEUED.value,
            )
            .values(
                status=RunStatus.RUNNING.value,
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

    async def finish_run(
        self,
        run_id: UUID,
        status: RunStatus,
        metrics: dict | None,
        error_message: str | None,
    ) -> SynthesisRun | None:
        result = await self._session.execute(
            update(SynthesisRunModel)
            .where(
                SynthesisRunModel.id == run_id,
                SynthesisRunModel.status == RunStatus.RUNNING.value,
            )
            .values(
                status=status.value,
                metrics=metrics,
                error_message=error_message,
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

    async def mark_stale_runs_failed(self, cutoff: datetime) -> int:
        result = await self._session.execute(
            update(SynthesisRunModel)
            .where(
                SynthesisRunModel.status == RunStatus.RUNNING.value,
                SynthesisRunModel.updated_at < cutoff,
            )
            .values(
                status=RunStatus.FAILED.value,
                error_message="Worker restarted while the run was executing",
                version=SynthesisRunModel.version + 1,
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
    ) -> SynthesisRunArtifact:
        model = SynthesisRunArtifactModel(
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

    async def get_artifact(
        self, artifact_id: UUID
    ) -> SynthesisRunArtifact | None:
        model = await self._session.get(SynthesisRunArtifactModel, artifact_id)
        return _artifact_to_domain(model) if model is not None else None

    async def artifacts_for_run(
        self, run_id: UUID
    ) -> list[SynthesisRunArtifact]:
        models = await self._session.scalars(
            select(SynthesisRunArtifactModel)
            .where(SynthesisRunArtifactModel.run_id == run_id)
            .order_by(
                SynthesisRunArtifactModel.created_at,
                SynthesisRunArtifactModel.id,
            )
        )
        return [_artifact_to_domain(model) for model in models]

    async def get_release_for_run(
        self, run_id: UUID
    ) -> SynthesisRelease | None:
        model = await self._session.scalar(
            select(SynthesisRunReleaseModel).where(
                SynthesisRunReleaseModel.run_id == run_id
            )
        )
        return _release_to_domain(model) if model is not None else None

    async def get_release(
        self, release_id: UUID
    ) -> SynthesisRelease | None:
        model = await self._session.get(SynthesisRunReleaseModel, release_id)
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
    ) -> SynthesisRelease:
        model = SynthesisRunReleaseModel(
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
