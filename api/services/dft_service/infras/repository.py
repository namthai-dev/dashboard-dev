from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from services.dft_service.domains.entities import (
    DftArtifact,
    DftRelease,
    DftRun,
    RunStatus,
)
from services.dft_service.infras.models import (
    DftArtifactModel,
    DftReleaseModel,
    DftRunModel,
)


def _to_domain(model: DftRunModel) -> DftRun:
    return DftRun(
        id=model.id,
        project_id=model.project_id,
        handoff_id=model.handoff_id,
        deliverable_id=model.deliverable_id,
        status=RunStatus(model.status),
        summary=model.summary,
        error_message=model.error_message,
        version=model.version,
        bundle_key=model.bundle_key,
        bundle_sha256=model.bundle_sha256,
        bundle_size_bytes=model.bundle_size_bytes,
        created_by_user_id=model.created_by_user_id,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


def _artifact_to_domain(model: DftArtifactModel) -> DftArtifact:
    return DftArtifact(
        id=model.id,
        run_id=model.run_id,
        kind=model.kind,
        filename=model.filename,
        content_type=model.content_type,
        size_bytes=model.size_bytes,
        sha256=model.sha256,
        object_key=model.object_key,
        uploaded_by_user_id=model.uploaded_by_user_id,
        created_at=model.created_at,
    )


def _release_to_domain(model: DftReleaseModel) -> DftRelease:
    return DftRelease(
        id=model.id,
        run_id=model.run_id,
        evidence=model.evidence,
        bundle_object_key=model.bundle_object_key,
        bundle_sha256=model.bundle_sha256,
        bundle_size_bytes=model.bundle_size_bytes,
        published_by_user_id=model.published_by_user_id,
        published_at=model.published_at,
    )


class SqlAlchemyDftRepository:
    """PostgreSQL-backed implementation of the DFT repository port."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add(
        self,
        run_id: UUID,
        project_id: UUID,
        handoff_id: UUID,
        deliverable_id: UUID,
        created_by_user_id: UUID,
    ) -> DftRun:
        model = DftRunModel(
            id=run_id,
            project_id=project_id,
            handoff_id=handoff_id,
            deliverable_id=deliverable_id,
            status=RunStatus.DRAFT.value,
            created_by_user_id=created_by_user_id,
        )
        self._session.add(model)
        await self._session.commit()
        await self._session.refresh(model)
        return _to_domain(model)

    async def get(self, run_id: UUID) -> DftRun | None:
        model = await self._session.get(DftRunModel, run_id)
        return _to_domain(model) if model is not None else None

    async def list_for_project(self, project_id: UUID) -> list[DftRun]:
        models = await self._session.scalars(
            select(DftRunModel)
            .where(DftRunModel.project_id == project_id)
            .order_by(DftRunModel.created_at.desc(), DftRunModel.id.desc())
        )
        return [_to_domain(model) for model in models]

    async def apply_update(
        self,
        run_id: UUID,
        expected_version: int,
        status: RunStatus | None,
        summary: dict | None,
        error_message: str | None,
    ) -> DftRun | None:
        values: dict = {"version": DftRunModel.version + 1}
        if status is not None:
            values["status"] = status.value
        if summary is not None:
            values["summary"] = summary
        if error_message is not None:
            values["error_message"] = error_message

        result = await self._session.execute(
            update(DftRunModel)
            .where(
                DftRunModel.id == run_id,
                DftRunModel.version == expected_version,
            )
            .values(**values)
            .returning(DftRunModel)
            .execution_options(synchronize_session=False)
        )
        model = result.scalar_one_or_none()
        if model is None:
            await self._session.rollback()
            return None
        await self._session.commit()
        return _to_domain(model)

    async def add_artifact(
        self,
        artifact_id: UUID,
        run_id: UUID,
        kind: str,
        filename: str,
        content_type: str,
        size_bytes: int,
        sha256: str,
        object_key: str,
        uploaded_by_user_id: UUID,
    ) -> DftArtifact:
        model = DftArtifactModel(
            id=artifact_id,
            run_id=run_id,
            kind=kind,
            filename=filename,
            content_type=content_type,
            size_bytes=size_bytes,
            sha256=sha256,
            object_key=object_key,
            uploaded_by_user_id=uploaded_by_user_id,
        )
        self._session.add(model)
        await self._session.commit()
        await self._session.refresh(model)
        return _artifact_to_domain(model)

    async def list_artifacts(self, run_id: UUID) -> list[DftArtifact]:
        models = await self._session.scalars(
            select(DftArtifactModel)
            .where(DftArtifactModel.run_id == run_id)
            .order_by(DftArtifactModel.created_at, DftArtifactModel.id)
        )
        return [_artifact_to_domain(model) for model in models]

    async def get_artifact(self, artifact_id: UUID) -> DftArtifact | None:
        model = await self._session.get(DftArtifactModel, artifact_id)
        return _artifact_to_domain(model) if model is not None else None

    async def record_prepared(
        self,
        run_id: UUID,
        bundle_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
    ) -> DftRun | None:
        result = await self._session.execute(
            update(DftRunModel)
            .where(
                DftRunModel.id == run_id,
                DftRunModel.status.in_(
                    [RunStatus.DRAFT.value, RunStatus.RUNNING.value]
                ),
            )
            .values(
                bundle_key=bundle_key,
                bundle_sha256=bundle_sha256,
                bundle_size_bytes=bundle_size_bytes,
                version=DftRunModel.version + 1,
            )
            .returning(DftRunModel)
            .execution_options(synchronize_session=False)
        )
        model = result.scalar_one_or_none()
        if model is None:
            await self._session.rollback()
            return None
        await self._session.commit()
        return _to_domain(model)

    async def get_release_for_run(self, run_id: UUID) -> DftRelease | None:
        model = await self._session.scalar(
            select(DftReleaseModel).where(DftReleaseModel.run_id == run_id)
        )
        return _release_to_domain(model) if model is not None else None

    async def get_release(self, release_id: UUID) -> DftRelease | None:
        model = await self._session.get(DftReleaseModel, release_id)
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
    ) -> DftRelease:
        model = DftReleaseModel(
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
