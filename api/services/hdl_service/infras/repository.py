from uuid import UUID

from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from services.hdl_service.apps.errors import (
    DirectoryImmutable,
    DuplicatePath,
    PathConflict,
    TooManyFiles,
    WorkspaceNameConflict,
    WorkspaceNotFound,
    WorkspaceTooLarge,
)
from services.hdl_service.domains.entities import (
    DeleteOutcome,
    FileKind,
    FileLanguage,
    FileRecord,
    RevisionSummary,
    Workspace,
    WorkspaceDetail,
)
from services.hdl_service.infras.models import (
    FileModel,
    WorkspaceModel,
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
