from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from services.rtl_service.apps.errors import (
    DuplicateCommitId,
    DuplicateModuleName,
    RevisionSealed,
)
from services.rtl_service.domains.entities import (
    Artifact,
    ModuleStatus,
    ModuleSummary,
    RevisionDetail,
    RevisionStatus,
    RevisionSummary,
)
from services.rtl_service.infras.models import (
    ArtifactModel,
    ModuleModel,
    ModuleRevisionModel,
)


def _revision_count_subquery():
    return (
        select(func.count(ModuleRevisionModel.id))
        .where(ModuleRevisionModel.module_id == ModuleModel.id)
        .correlate(ModuleModel)
        .scalar_subquery()
    )


def _artifact_count_subquery():
    return (
        select(func.count(ArtifactModel.id))
        .where(ArtifactModel.revision_id == ModuleRevisionModel.id)
        .correlate(ModuleRevisionModel)
        .scalar_subquery()
    )


def _module_summary(model: ModuleModel, revision_count: int) -> ModuleSummary:
    return ModuleSummary(
        id=model.id,
        project_id=model.project_id,
        name=model.name,
        description=model.description,
        owner_user_id=model.owner_user_id,
        status=ModuleStatus(model.status),
        revision_count=revision_count,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


def _revision_summary(
    revision: ModuleRevisionModel,
    module: ModuleModel,
    artifact_count: int,
) -> RevisionSummary:
    return RevisionSummary(
        id=revision.id,
        module_id=revision.module_id,
        module_name=module.name,
        module_owner_user_id=module.owner_user_id,
        project_id=module.project_id,
        commit_id=revision.commit_id,
        branch=revision.branch,
        status=RevisionStatus(revision.status),
        created_by_user_id=revision.created_by_user_id,
        created_at=revision.created_at,
        sealed_at=revision.sealed_at,
        artifact_count=artifact_count,
    )


def _revision_detail(
    summary: RevisionSummary, revision: ModuleRevisionModel
) -> RevisionDetail:
    return RevisionDetail(
        id=summary.id,
        module_id=summary.module_id,
        module_name=summary.module_name,
        module_owner_user_id=summary.module_owner_user_id,
        project_id=summary.project_id,
        commit_id=summary.commit_id,
        branch=summary.branch,
        status=summary.status,
        created_by_user_id=summary.created_by_user_id,
        created_at=summary.created_at,
        sealed_at=summary.sealed_at,
        artifact_count=summary.artifact_count,
        source_files=list(revision.source_files),
        notes=revision.notes,
        sealed_by_user_id=revision.sealed_by_user_id,
    )


def _artifact(model: ArtifactModel) -> Artifact:
    return Artifact(
        id=model.id,
        revision_id=model.revision_id,
        filename=model.filename,
        content_type=model.content_type,
        size_bytes=model.size_bytes,
        sha256=model.sha256,
        object_key=model.object_key,
        uploaded_by_user_id=model.uploaded_by_user_id,
        created_at=model.created_at,
    )


class SqlAlchemyRtlRepository:
    """PostgreSQL-backed implementation of the RTL repository port."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def add_module(
        self,
        project_id: UUID,
        name: str,
        description: str | None,
        owner_user_id: UUID,
    ) -> ModuleSummary:
        model = ModuleModel(
            project_id=project_id,
            name=name,
            description=description,
            owner_user_id=owner_user_id,
            status=ModuleStatus.ACTIVE.value,
            created_by_user_id=owner_user_id,
        )
        self._session.add(model)

        try:
            await self._session.commit()
        except IntegrityError as error:
            await self._session.rollback()
            raise DuplicateModuleName from error

        await self._session.refresh(model)
        return _module_summary(model, 0)

    async def list_modules(self, project_id: UUID) -> list[ModuleSummary]:
        rows = await self._session.execute(
            select(ModuleModel, _revision_count_subquery())
            .where(ModuleModel.project_id == project_id)
            .order_by(ModuleModel.created_at.desc(), ModuleModel.id.desc())
        )
        return [_module_summary(model, count) for model, count in rows]

    async def get_module(self, module_id: UUID) -> ModuleSummary | None:
        row = (
            await self._session.execute(
                select(ModuleModel, _revision_count_subquery()).where(
                    ModuleModel.id == module_id
                )
            )
        ).first()
        return _module_summary(*row) if row is not None else None

    async def update_module(
        self,
        module_id: UUID,
        description: str | None,
        status: ModuleStatus,
    ) -> ModuleSummary:
        model = await self._session.get(ModuleModel, module_id)
        model.description = description
        model.status = status.value
        await self._session.commit()
        await self._session.refresh(model)

        revision_count = await self._session.scalar(
            select(func.count(ModuleRevisionModel.id)).where(
                ModuleRevisionModel.module_id == module_id
            )
        )
        return _module_summary(model, revision_count)

    async def add_revision(
        self,
        module_id: UUID,
        commit_id: str,
        branch: str,
        source_files: list[str],
        notes: str | None,
        created_by_user_id: UUID,
    ) -> RevisionDetail:
        model = ModuleRevisionModel(
            module_id=module_id,
            commit_id=commit_id,
            branch=branch,
            source_files=source_files,
            notes=notes,
            status=RevisionStatus.OPEN.value,
            created_by_user_id=created_by_user_id,
        )
        self._session.add(model)

        try:
            await self._session.commit()
        except IntegrityError as error:
            await self._session.rollback()
            raise DuplicateCommitId from error

        await self._session.refresh(model)
        module = await self._session.get(ModuleModel, module_id)
        return _revision_detail(_revision_summary(model, module, 0), model)

    async def list_revisions(self, module_id: UUID) -> list[RevisionSummary]:
        rows = await self._session.execute(
            select(ModuleRevisionModel, ModuleModel, _artifact_count_subquery())
            .join(ModuleModel, ModuleModel.id == ModuleRevisionModel.module_id)
            .where(ModuleRevisionModel.module_id == module_id)
            .order_by(
                ModuleRevisionModel.created_at.desc(),
                ModuleRevisionModel.id.desc(),
            )
        )
        return [
            _revision_summary(revision, module, artifact_count)
            for revision, module, artifact_count in rows
        ]

    async def get_revision(self, revision_id: UUID) -> RevisionDetail | None:
        row = (
            await self._session.execute(
                select(
                    ModuleRevisionModel, ModuleModel, _artifact_count_subquery()
                )
                .join(ModuleModel, ModuleModel.id == ModuleRevisionModel.module_id)
                .where(ModuleRevisionModel.id == revision_id)
            )
        ).first()
        if row is None:
            return None
        revision, module, artifact_count = row
        return _revision_detail(
            _revision_summary(revision, module, artifact_count), revision
        )

    async def get_revisions(
        self, revision_ids: list[UUID]
    ) -> list[RevisionSummary]:
        rows = await self._session.execute(
            select(ModuleRevisionModel, ModuleModel, _artifact_count_subquery())
            .join(ModuleModel, ModuleModel.id == ModuleRevisionModel.module_id)
            .where(ModuleRevisionModel.id.in_(revision_ids))
        )
        summaries = {
            revision.id: _revision_summary(revision, module, artifact_count)
            for revision, module, artifact_count in rows
        }
        return [
            summaries[revision_id]
            for revision_id in revision_ids
            if revision_id in summaries
        ]

    async def seal_revision(
        self, revision_id: UUID, sealed_by_user_id: UUID
    ) -> RevisionDetail:
        result = await self._session.execute(
            update(ModuleRevisionModel)
            .where(
                ModuleRevisionModel.id == revision_id,
                ModuleRevisionModel.status == RevisionStatus.OPEN.value,
            )
            .values(
                status=RevisionStatus.SEALED.value,
                sealed_at=func.now(),
                sealed_by_user_id=sealed_by_user_id,
            )
        )
        if result.rowcount == 0:
            await self._session.rollback()
            raise RevisionSealed

        await self._session.commit()
        revision = await self.get_revision(revision_id)
        if revision is None:
            raise RevisionSealed
        return revision

    async def add_artifact(
        self,
        artifact_id: UUID,
        revision_id: UUID,
        filename: str,
        content_type: str,
        size_bytes: int,
        sha256: str,
        object_key: str,
        uploaded_by_user_id: UUID,
    ) -> Artifact:
        model = ArtifactModel(
            id=artifact_id,
            revision_id=revision_id,
            filename=filename,
            content_type=content_type,
            size_bytes=size_bytes,
            sha256=sha256,
            object_key=object_key,
            uploaded_by_user_id=uploaded_by_user_id,
        )
        self._session.add(model)

        try:
            await self._session.commit()
        except IntegrityError:
            await self._session.rollback()
            raise

        await self._session.refresh(model)
        return _artifact(model)

    async def list_artifacts(self, revision_id: UUID) -> list[Artifact]:
        models = await self._session.scalars(
            select(ArtifactModel)
            .where(ArtifactModel.revision_id == revision_id)
            .order_by(ArtifactModel.created_at.asc(), ArtifactModel.id.asc())
        )
        return [_artifact(model) for model in models]

    async def get_artifact(self, artifact_id: UUID) -> Artifact | None:
        model = await self._session.get(ArtifactModel, artifact_id)
        return _artifact(model) if model is not None else None
