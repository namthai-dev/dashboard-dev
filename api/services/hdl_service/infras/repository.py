from dataclasses import asdict
from datetime import datetime
from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from services.hdl_service.apps.errors import (
    DirectoryImmutable,
    DuplicatePath,
    EmptyWorkspace,
    PathConflict,
    TooManyFiles,
    WorkspaceNameConflict,
    WorkspaceNotFound,
    WorkspaceTooLarge,
)
from services.hdl_service.domains.entities import (
    ArtifactKind,
    DeleteOutcome,
    FileKind,
    FileLanguage,
    FileRecord,
    Job,
    JobArtifact,
    JobDetail,
    JobStatus,
    JobType,
    RevisionDetail,
    RevisionFile,
    RevisionSummary,
    Workspace,
    WorkspaceDetail,
    WorkspaceRelease,
)
from services.hdl_service.infras.models import (
    FileModel,
    JobArtifactModel,
    JobModel,
    WorkspaceModel,
    WorkspaceReleaseModel,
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


def _parent_paths(path: str) -> list[str]:
    """Return every ancestor path of a workspace path, outermost first."""
    segments = path.split("/")
    return ["/".join(segments[:index]) for index in range(1, len(segments))]


def _escape_like(value: str) -> str:
    """Escape LIKE wildcards so a stored path matches literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _file_record(model: FileModel) -> FileRecord:
    return FileRecord(
        id=model.id,
        workspace_id=model.workspace_id,
        path=model.path,
        kind=FileKind(model.kind),
        language=(
            FileLanguage(model.language) if model.language is not None else None
        ),
        content_sha256=model.content_sha256,
        size_bytes=model.size_bytes,
        version=model.version,
        created_at=model.created_at,
        updated_at=model.updated_at,
        updated_by_user_id=model.updated_by_user_id,
    )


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


def _revision_file(entry: dict) -> RevisionFile:
    return RevisionFile(
        path=entry["path"],
        kind=FileKind(entry["kind"]),
        language=(
            FileLanguage(entry["language"])
            if entry["language"] is not None
            else None
        ),
        size_bytes=entry["size_bytes"],
        sha256=entry["sha256"],
    )


def _revision_detail(model: WorkspaceRevisionModel) -> RevisionDetail:
    return RevisionDetail(
        **asdict(_revision_summary(model)),
        files=[_revision_file(entry) for entry in model.manifest["files"]],
    )


def _job(model: JobModel, revision_sequence: int) -> Job:
    return Job(
        id=model.id,
        workspace_id=model.workspace_id,
        revision_id=model.revision_id,
        revision_sequence=revision_sequence,
        job_type=JobType(model.job_type),
        status=JobStatus(model.status),
        tool_name=model.tool_name,
        tool_version=model.tool_version,
        command=model.command,
        top_module=model.top_module,
        exit_code=model.exit_code,
        error_message=model.error_message,
        created_by_user_id=model.created_by_user_id,
        created_at=model.created_at,
        started_at=model.started_at,
        finished_at=model.finished_at,
    )


def _artifact(model: JobArtifactModel) -> JobArtifact:
    return JobArtifact(
        id=model.id,
        job_id=model.job_id,
        kind=ArtifactKind(model.kind),
        filename=model.filename,
        content_type=model.content_type,
        size_bytes=model.size_bytes,
        sha256=model.sha256,
        object_key=model.object_key,
        created_at=model.created_at,
    )


def _release(model: WorkspaceReleaseModel) -> WorkspaceRelease:
    return WorkspaceRelease(
        id=model.id,
        workspace_id=model.workspace_id,
        revision_id=model.revision_id,
        policy=model.policy,
        evidence=model.evidence,
        bundle_object_key=model.bundle_object_key,
        bundle_sha256=model.bundle_sha256,
        bundle_size_bytes=model.bundle_size_bytes,
        published_by_user_id=model.published_by_user_id,
        published_at=model.published_at,
    )


def _job_row_select():
    return select(JobModel, WorkspaceRevisionModel.sequence).join(
        WorkspaceRevisionModel, JobModel.revision_id == WorkspaceRevisionModel.id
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

    async def _workspace_byte_total(self, workspace_id: UUID) -> int:
        return await self._session.scalar(
            select(func.coalesce(func.sum(FileModel.size_bytes), 0)).where(
                FileModel.workspace_id == workspace_id,
                FileModel.kind == FileKind.FILE,
            )
        )

    async def add_file(
        self,
        file_id: UUID,
        workspace_id: UUID,
        path: str,
        kind: FileKind,
        language: FileLanguage | None,
        content_sha256: str | None,
        size_bytes: int,
        updated_by_user_id: UUID,
    ) -> FileRecord:
        if await self._session.get(WorkspaceModel, workspace_id) is None:
            raise WorkspaceNotFound

        candidate_paths = [path, *_parent_paths(path)]
        rows = await self._session.scalars(
            select(FileModel).where(
                FileModel.workspace_id == workspace_id,
                FileModel.path.in_(candidate_paths),
            )
        )
        existing = {row.path: row for row in rows}
        if path in existing:
            raise DuplicatePath

        new_parents = []
        for parent in _parent_paths(path):
            row = existing.get(parent)
            if row is None:
                new_parents.append(parent)
            elif row.kind == FileKind.FILE:
                raise PathConflict

        row_count = await self._session.scalar(
            select(func.count(FileModel.id)).where(
                FileModel.workspace_id == workspace_id
            )
        )
        if row_count + len(new_parents) + 1 > self._max_files:
            raise TooManyFiles

        if await self._workspace_byte_total(workspace_id) + size_bytes > (
            self._max_workspace_bytes
        ):
            raise WorkspaceTooLarge

        self._session.add_all(
            FileModel(
                workspace_id=workspace_id,
                path=parent,
                kind=FileKind.DIR,
                language=None,
                content_sha256=None,
                size_bytes=0,
                updated_by_user_id=updated_by_user_id,
            )
            for parent in new_parents
        )
        model = FileModel(
            id=file_id,
            workspace_id=workspace_id,
            path=path,
            kind=kind,
            language=language,
            content_sha256=content_sha256,
            size_bytes=size_bytes,
            updated_by_user_id=updated_by_user_id,
        )
        self._session.add(model)

        try:
            await self._session.commit()
        except IntegrityError as error:
            await self._session.rollback()
            raise DuplicatePath from error

        await self._session.refresh(model)
        return _file_record(model)

    async def list_files(self, workspace_id: UUID) -> list[FileRecord]:
        if await self._session.get(WorkspaceModel, workspace_id) is None:
            raise WorkspaceNotFound
        models = await self._session.scalars(
            select(FileModel)
            .where(FileModel.workspace_id == workspace_id)
            .order_by(FileModel.path)
        )
        return [_file_record(model) for model in models]

    async def get_file(
        self, workspace_id: UUID, file_id: UUID
    ) -> FileRecord | None:
        model = await self._session.scalar(
            select(FileModel).where(
                FileModel.id == file_id,
                FileModel.workspace_id == workspace_id,
            )
        )
        return _file_record(model) if model is not None else None

    async def update_file(
        self,
        workspace_id: UUID,
        file_id: UUID,
        path: str,
        content_sha256: str,
        size_bytes: int,
        language: FileLanguage,
        expected_version: int,
        updated_by_user_id: UUID,
    ) -> FileRecord | None:
        model = await self._session.get(FileModel, file_id)
        if model is None or model.workspace_id != workspace_id:
            return None
        if model.kind == FileKind.DIR:
            raise DirectoryImmutable

        current_total = await self._workspace_byte_total(workspace_id)
        if current_total - model.size_bytes + size_bytes > self._max_workspace_bytes:
            raise WorkspaceTooLarge

        parents = _parent_paths(path)
        rows = await self._session.scalars(
            select(FileModel).where(
                FileModel.workspace_id == workspace_id,
                FileModel.path.in_(parents),
            )
        )
        existing = {row.path: row for row in rows}
        new_parents = []
        for parent in parents:
            row = existing.get(parent)
            if row is None:
                new_parents.append(parent)
            elif row.kind == FileKind.FILE:
                raise PathConflict

        if new_parents:
            row_count = await self._session.scalar(
                select(func.count(FileModel.id)).where(
                    FileModel.workspace_id == workspace_id
                )
            )
            if row_count + len(new_parents) > self._max_files:
                raise TooManyFiles

        self._session.add_all(
            FileModel(
                workspace_id=workspace_id,
                path=parent,
                kind=FileKind.DIR,
                language=None,
                content_sha256=None,
                size_bytes=0,
                updated_by_user_id=updated_by_user_id,
            )
            for parent in new_parents
        )

        try:
            await self._session.flush()
            result = await self._session.execute(
                update(FileModel)
                .where(
                    FileModel.id == file_id,
                    FileModel.workspace_id == workspace_id,
                    FileModel.version == expected_version,
                )
                .values(
                    path=path,
                    content_sha256=content_sha256,
                    size_bytes=size_bytes,
                    language=language,
                    version=FileModel.version + 1,
                    updated_by_user_id=updated_by_user_id,
                )
                .execution_options(synchronize_session=False)
            )
            if result.rowcount == 0:
                await self._session.rollback()
                return None
            await self._session.commit()
        except IntegrityError as error:
            await self._session.rollback()
            raise DuplicatePath from error

        updated = await self._session.get(
            FileModel, file_id, populate_existing=True
        )
        return _file_record(updated)

    async def delete_file(
        self, workspace_id: UUID, file_id: UUID
    ) -> DeleteOutcome:
        model = await self._session.get(FileModel, file_id)
        if model is None or model.workspace_id != workspace_id:
            return DeleteOutcome.NOT_FOUND

        if model.kind == FileKind.DIR:
            child = await self._session.scalar(
                select(FileModel.id)
                .where(
                    FileModel.workspace_id == workspace_id,
                    FileModel.path.like(
                        f"{_escape_like(model.path)}/%", escape="\\"
                    ),
                )
                .limit(1)
            )
            if child is not None:
                return DeleteOutcome.NOT_EMPTY

        await self._session.execute(delete(FileModel).where(FileModel.id == file_id))
        await self._session.commit()
        return DeleteOutcome.DELETED

    async def create_revision(
        self,
        revision_id: UUID,
        workspace_id: UUID,
        message: str | None,
        created_by_user_id: UUID,
    ) -> RevisionDetail:
        workspace = await self._session.scalar(
            select(WorkspaceModel)
            .where(WorkspaceModel.id == workspace_id)
            .with_for_update()
        )
        if workspace is None:
            raise WorkspaceNotFound

        records = [
            _file_record(model)
            for model in await self._session.scalars(
                select(FileModel)
                .where(FileModel.workspace_id == workspace_id)
                .order_by(FileModel.path)
            )
        ]
        file_records = [record for record in records if record.kind == FileKind.FILE]
        if not file_records:
            await self._session.rollback()
            raise EmptyWorkspace
        if sum(record.size_bytes for record in file_records) > (
            self._max_workspace_bytes
        ):
            await self._session.rollback()
            raise WorkspaceTooLarge

        max_sequence = await self._session.scalar(
            select(func.max(WorkspaceRevisionModel.sequence)).where(
                WorkspaceRevisionModel.workspace_id == workspace_id
            )
        )
        model = WorkspaceRevisionModel(
            id=revision_id,
            workspace_id=workspace_id,
            sequence=(max_sequence or 0) + 1,
            message=message,
            manifest={
                "files": [
                    {
                        "path": record.path,
                        "kind": record.kind.value,
                        "language": (
                            record.language.value
                            if record.language is not None
                            else None
                        ),
                        "size_bytes": record.size_bytes,
                        "sha256": record.content_sha256,
                    }
                    for record in records
                ],
                "top_module": workspace.top_module,
                "simulation_top_module": workspace.simulation_top_module,
            },
            top_module=workspace.top_module,
            simulation_top_module=workspace.simulation_top_module,
            created_by_user_id=created_by_user_id,
        )
        self._session.add(model)
        await self._session.commit()
        await self._session.refresh(model)
        return _revision_detail(model)

    async def list_revisions(self, workspace_id: UUID) -> list[RevisionSummary]:
        if await self._session.get(WorkspaceModel, workspace_id) is None:
            raise WorkspaceNotFound
        models = await self._session.scalars(
            select(WorkspaceRevisionModel)
            .where(WorkspaceRevisionModel.workspace_id == workspace_id)
            .order_by(WorkspaceRevisionModel.sequence.desc())
        )
        return [_revision_summary(model) for model in models]

    async def get_revision(
        self, workspace_id: UUID, revision_id: UUID
    ) -> RevisionDetail | None:
        model = await self._session.scalar(
            select(WorkspaceRevisionModel).where(
                WorkspaceRevisionModel.id == revision_id,
                WorkspaceRevisionModel.workspace_id == workspace_id,
            )
        )
        return _revision_detail(model) if model is not None else None

    async def _revision_sequence(self, revision_id: UUID) -> int:
        sequence = await self._session.scalar(
            select(WorkspaceRevisionModel.sequence).where(
                WorkspaceRevisionModel.id == revision_id
            )
        )
        return sequence

    async def add_job(
        self,
        job_id: UUID,
        workspace_id: UUID,
        revision_id: UUID,
        job_type: JobType,
        tool_name: str,
        top_module: str | None,
        created_by_user_id: UUID,
    ) -> Job:
        model = JobModel(
            id=job_id,
            workspace_id=workspace_id,
            revision_id=revision_id,
            job_type=job_type.value,
            status=JobStatus.QUEUED.value,
            tool_name=tool_name,
            top_module=top_module,
            created_by_user_id=created_by_user_id,
        )
        self._session.add(model)
        sequence = await self._revision_sequence(revision_id)
        await self._session.commit()
        await self._session.refresh(model)
        return _job(model, sequence)

    async def list_jobs(
        self,
        workspace_id: UUID,
        job_type: JobType | None,
        status: JobStatus | None,
        revision_id: UUID | None,
    ) -> list[Job]:
        statement = _job_row_select().where(JobModel.workspace_id == workspace_id)
        if job_type is not None:
            statement = statement.where(JobModel.job_type == job_type.value)
        if status is not None:
            statement = statement.where(JobModel.status == status.value)
        if revision_id is not None:
            statement = statement.where(JobModel.revision_id == revision_id)
        rows = await self._session.execute(
            statement.order_by(JobModel.created_at.desc(), JobModel.id.desc())
        )
        return [_job(model, sequence) for model, sequence in rows]

    async def get_job(self, job_id: UUID) -> JobDetail | None:
        row = (
            await self._session.execute(
                _job_row_select().where(JobModel.id == job_id)
            )
        ).first()
        if row is None:
            return None
        model, sequence = row
        return JobDetail(
            **asdict(_job(model, sequence)),
            artifacts=await self.list_artifacts(job_id),
        )

    async def claim_job(self, job_id: UUID) -> Job | None:
        result = await self._session.execute(
            update(JobModel)
            .where(
                JobModel.id == job_id,
                JobModel.status == JobStatus.QUEUED.value,
            )
            .values(status=JobStatus.RUNNING.value, started_at=func.now())
            .returning(JobModel)
            .execution_options(synchronize_session=False)
        )
        model = result.scalar_one_or_none()
        if model is None:
            await self._session.rollback()
            return None
        sequence = await self._revision_sequence(model.revision_id)
        await self._session.commit()
        return _job(model, sequence)

    async def finish_job(
        self,
        job_id: UUID,
        status: JobStatus,
        tool_name: str,
        tool_version: str | None,
        command: str | None,
        exit_code: int | None,
        error_message: str | None,
    ) -> bool:
        result = await self._session.execute(
            update(JobModel)
            .where(
                JobModel.id == job_id,
                JobModel.status.in_(
                    [JobStatus.QUEUED.value, JobStatus.RUNNING.value]
                ),
            )
            .values(
                status=status.value,
                tool_name=tool_name,
                tool_version=tool_version,
                command=command,
                exit_code=exit_code,
                error_message=error_message,
                finished_at=func.now(),
            )
            .execution_options(synchronize_session=False)
        )
        await self._session.commit()
        return result.rowcount > 0

    async def cancel_queued_job(self, job_id: UUID) -> Job | None:
        result = await self._session.execute(
            update(JobModel)
            .where(
                JobModel.id == job_id,
                JobModel.status == JobStatus.QUEUED.value,
            )
            .values(
                status=JobStatus.CANCELLED.value, finished_at=func.now()
            )
            .returning(JobModel)
            .execution_options(synchronize_session=False)
        )
        model = result.scalar_one_or_none()
        if model is None:
            await self._session.rollback()
            return None
        sequence = await self._revision_sequence(model.revision_id)
        await self._session.commit()
        return _job(model, sequence)

    async def mark_stale_jobs_failed(self, cutoff: datetime) -> int:
        result = await self._session.execute(
            update(JobModel)
            .where(
                JobModel.status == JobStatus.RUNNING.value,
                JobModel.started_at < cutoff,
            )
            .values(
                status=JobStatus.FAILED.value,
                error_message="Worker restarted while the job was running",
                finished_at=func.now(),
            )
            .execution_options(synchronize_session=False)
        )
        await self._session.commit()
        return result.rowcount

    async def add_artifact(
        self,
        artifact_id: UUID,
        job_id: UUID,
        kind: ArtifactKind,
        filename: str,
        content_type: str,
        size_bytes: int,
        sha256: str,
        object_key: str,
    ) -> JobArtifact:
        model = JobArtifactModel(
            id=artifact_id,
            job_id=job_id,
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
        return _artifact(model)

    async def get_artifact(self, artifact_id: UUID) -> JobArtifact | None:
        model = await self._session.get(JobArtifactModel, artifact_id)
        return _artifact(model) if model is not None else None

    async def list_artifacts(self, job_id: UUID) -> list[JobArtifact]:
        models = await self._session.scalars(
            select(JobArtifactModel)
            .where(JobArtifactModel.job_id == job_id)
            .order_by(JobArtifactModel.created_at, JobArtifactModel.id)
        )
        return [_artifact(model) for model in models]

    async def get_release_for_revision(
        self, workspace_id: UUID, revision_id: UUID
    ) -> WorkspaceRelease | None:
        model = await self._session.scalar(
            select(WorkspaceReleaseModel).where(
                WorkspaceReleaseModel.workspace_id == workspace_id,
                WorkspaceReleaseModel.revision_id == revision_id,
            )
        )
        return _release(model) if model is not None else None

    async def get_release(self, release_id: UUID) -> WorkspaceRelease | None:
        model = await self._session.get(WorkspaceReleaseModel, release_id)
        return _release(model) if model is not None else None

    async def add_release(
        self,
        release_id: UUID,
        workspace_id: UUID,
        revision_id: UUID,
        policy: dict,
        evidence: dict,
        bundle_object_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
        published_by_user_id: UUID,
    ) -> WorkspaceRelease:
        model = WorkspaceReleaseModel(
            id=release_id,
            workspace_id=workspace_id,
            revision_id=revision_id,
            policy=policy,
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
            existing = await self.get_release_for_revision(workspace_id, revision_id)
            if existing is None:
                raise
            return existing

        await self._session.refresh(model)
        return _release(model)
