import logging
import re
from io import BytesIO
from typing import BinaryIO
from uuid import UUID, uuid4

from starlette.concurrency import run_in_threadpool

from services.hdl_service.apps.errors import (
    RevisionNotFound,
    StorageFailure,
    WorkspaceNotFound,
)
from services.hdl_service.apps.exports import build_zip, project_yaml
from services.hdl_service.apps.ports import HdlRepository, HdlStorage
from services.hdl_service.domains.entities import (
    FileRecord,
    RevisionDetail,
    RevisionFile,
    RevisionSummary,
    WorkspaceDetail,
)

logger = logging.getLogger(__name__)

_PROJECT_YAML_KEY = (
    "hdl/workspaces/{workspace_id}/revisions/{revision_id}/project.yaml"
)
_PROJECT_YAML_CONTENT_TYPE = "application/yaml"
_UNSAFE_FILENAME = re.compile(r"[^A-Za-z0-9._-]+")


def _revision_file(record: FileRecord) -> RevisionFile:
    return RevisionFile(
        path=record.path,
        kind=record.kind,
        language=record.language,
        size_bytes=record.size_bytes,
        sha256=record.content_sha256,
    )


def _manifest_yaml(
    workspace: WorkspaceDetail,
    files: list[RevisionFile],
    top_module: str | None,
    simulation_top_module: str | None,
) -> str:
    return project_yaml(
        workspace.name, top_module, simulation_top_module, files
    )


def _zip_filename(name: str, suffix: str = "") -> str:
    """Return a header-safe attachment filename."""
    safe = _UNSAFE_FILENAME.sub("_", name).strip("._") or "workspace"
    return f"{safe}{suffix}.zip"


async def _upload_project_yaml(
    storage: HdlStorage,
    workspace_id: UUID,
    revision_id: UUID,
    document: str,
) -> None:
    key = _PROJECT_YAML_KEY.format(
        workspace_id=workspace_id, revision_id=revision_id
    )
    data = document.encode("utf-8")
    try:
        await run_in_threadpool(
            storage.put,
            key,
            BytesIO(data),
            len(data),
            _PROJECT_YAML_CONTENT_TYPE,
        )
    except StorageFailure:
        logger.warning("Failed to upload derived manifest %s", key, exc_info=True)


async def create_revision(
    repository: HdlRepository,
    storage: HdlStorage,
    workspace_id: UUID,
    message: str | None,
    created_by_user_id: UUID,
) -> RevisionDetail:
    """Snapshot a workspace, then best-effort store its derived project.yaml."""
    revision = await repository.create_revision(
        uuid4(), workspace_id, message, created_by_user_id
    )
    workspace = await repository.get_workspace(workspace_id)
    if workspace is None:
        raise WorkspaceNotFound
    await _upload_project_yaml(
        storage,
        workspace_id,
        revision.id,
        _manifest_yaml(
            workspace,
            revision.files,
            revision.top_module,
            revision.simulation_top_module,
        ),
    )
    return revision


async def list_revisions(
    repository: HdlRepository, workspace_id: UUID
) -> list[RevisionSummary]:
    """Return a workspace's revisions newest-first."""
    return await repository.list_revisions(workspace_id)


async def get_revision(
    repository: HdlRepository, workspace_id: UUID, revision_id: UUID
) -> RevisionDetail:
    """Return one revision or raise RevisionNotFound."""
    revision = await repository.get_revision(workspace_id, revision_id)
    if revision is None:
        raise RevisionNotFound
    return revision


async def export_revision(
    repository: HdlRepository,
    storage: HdlStorage,
    workspace_id: UUID,
    revision_id: UUID,
) -> tuple[BinaryIO, str]:
    """Build the ZIP for a revision and the attachment filename to serve it as."""
    workspace = await repository.get_workspace(workspace_id)
    if workspace is None:
        raise WorkspaceNotFound
    revision = await get_revision(repository, workspace_id, revision_id)
    document = _manifest_yaml(
        workspace,
        revision.files,
        revision.top_module,
        revision.simulation_top_module,
    )
    archive = await run_in_threadpool(
        build_zip, storage, workspace_id, revision.files, document
    )
    return archive, _zip_filename(workspace.name, f"-r{revision.sequence}")


async def export_workspace(
    repository: HdlRepository, storage: HdlStorage, workspace_id: UUID
) -> tuple[BinaryIO, str]:
    """Build the ZIP for the current working copy and its attachment filename."""
    workspace = await repository.get_workspace(workspace_id)
    if workspace is None:
        raise WorkspaceNotFound
    records = await repository.list_files(workspace_id)
    files = [_revision_file(record) for record in records]
    document = _manifest_yaml(
        workspace,
        files,
        workspace.top_module,
        workspace.simulation_top_module,
    )
    archive = await run_in_threadpool(
        build_zip, storage, workspace_id, files, document
    )
    return archive, _zip_filename(workspace.name)
