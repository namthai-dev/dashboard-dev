from typing import Annotated, BinaryIO
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Response, status
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from services.hdl_service.apps.errors import (
    ArtifactNotFound,
    BundleTooLarge,
    DirectoryImmutable,
    DirectoryNotEmpty,
    DuplicatePath,
    EmptyWorkspace,
    FileNotFound,
    FileTooLarge,
    FileVersionConflict,
    InvalidWaveform,
    JobNotCancellable,
    JobNotFound,
    MissingEvidence,
    PathConflict,
    QueueUnavailable,
    ReleaseNotFound,
    RevisionNotFound,
    RevisionSourceMissing,
    StorageFailure,
    TooManyFiles,
    TopModuleRequired,
    WorkspaceNameConflict,
    WorkspaceNotFound,
    WorkspaceTooLarge,
)
from services.hdl_service.apps.files import (
    create_file as create_file_use_case,
)
from services.hdl_service.apps.files import (
    delete_file as delete_file_use_case,
)
from services.hdl_service.apps.files import (
    get_file as get_file_use_case,
)
from services.hdl_service.apps.files import (
    list_files as list_files_use_case,
)
from services.hdl_service.apps.files import (
    update_file as update_file_use_case,
)
from services.hdl_service.apps.jobs import (
    cancel_job as cancel_job_use_case,
)
from services.hdl_service.apps.jobs import (
    create_job as create_job_use_case,
)
from services.hdl_service.apps.jobs import (
    get_job as get_job_use_case,
)
from services.hdl_service.apps.jobs import (
    list_jobs as list_jobs_use_case,
)
from services.hdl_service.apps.ports import HdlStorage
from services.hdl_service.apps.releases import (
    get_release as get_release_use_case,
)
from services.hdl_service.apps.releases import (
    get_release_artifact as get_release_artifact_use_case,
)
from services.hdl_service.apps.releases import (
    open_release_bundle as open_release_bundle_use_case,
)
from services.hdl_service.apps.releases import (
    publish_revision as publish_revision_use_case,
)
from services.hdl_service.apps.revisions import (
    create_revision as create_revision_use_case,
)
from services.hdl_service.apps.revisions import (
    export_revision as export_revision_use_case,
)
from services.hdl_service.apps.revisions import (
    export_workspace as export_workspace_use_case,
)
from services.hdl_service.apps.revisions import (
    get_revision as get_revision_use_case,
)
from services.hdl_service.apps.revisions import (
    list_revisions as list_revisions_use_case,
)
from services.hdl_service.apps.waveform import Waveform, parse_vcd
from services.hdl_service.apps.workspaces import (
    create_workspace as create_workspace_use_case,
)
from services.hdl_service.apps.workspaces import (
    get_workspace as get_workspace_use_case,
)
from services.hdl_service.apps.workspaces import (
    list_workspaces as list_workspaces_use_case,
)
from services.hdl_service.apps.workspaces import (
    update_workspace as update_workspace_use_case,
)
from services.hdl_service.domains.entities import ArtifactKind, JobStatus, JobType
from services.hdl_service.domains.paths import InvalidIdentifier, InvalidPath, validate_identifier
from services.hdl_service.interfaces.http.dependencies import (
    CurrentUserId,
    HdlRepositoryDep,
    HdlStorageDep,
    JobQueueDep,
    MaxBundleBytesDep,
    MaxSourceBytesDep,
    RequiredJobTypesDep,
    WaveformLimitsDep,
)
from services.hdl_service.interfaces.http.schemas import (
    DeliverableResponse,
    FileCreate,
    FileDetailResponse,
    FileSummaryResponse,
    FileUpdate,
    JobCreate,
    JobDetailResponse,
    JobResponse,
    RevisionCreate,
    RevisionDetailResponse,
    RevisionSummaryResponse,
    WaveformResponse,
    WaveformSignalResponse,
    WorkspaceCreate,
    WorkspaceDetailResponse,
    WorkspaceResponse,
    WorkspaceUpdate,
)

router = APIRouter(prefix="/api/v1", tags=["hdl"])


def _validated_top_module(value: str | None) -> str | None:
    """Validate an HDL identifier, leaving a null top module untouched."""
    if value is None:
        return None
    try:
        return validate_identifier(value)
    except InvalidIdentifier as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid top module",
        ) from error


@router.post(
    "/projects/{project_id}/workspaces",
    status_code=status.HTTP_201_CREATED,
    response_model=WorkspaceResponse,
)
async def create_workspace(
    project_id: UUID,
    payload: WorkspaceCreate,
    repository: HdlRepositoryDep,
    current_user_id: CurrentUserId,
) -> WorkspaceResponse:
    """Create a workspace in a project owned by the signed-in user."""
    try:
        workspace = await create_workspace_use_case(
            repository,
            project_id,
            payload.name,
            payload.description,
            current_user_id,
        )
    except WorkspaceNameConflict as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Workspace name already exists",
        ) from error
    return WorkspaceResponse.model_validate(workspace)


@router.get(
    "/projects/{project_id}/workspaces", response_model=list[WorkspaceResponse]
)
async def list_project_workspaces(
    project_id: UUID,
    repository: HdlRepositoryDep,
    current_user_id: CurrentUserId,
) -> list[WorkspaceResponse]:
    """Return a project's workspaces newest-first."""
    workspaces = await list_workspaces_use_case(repository, project_id)
    return [WorkspaceResponse.model_validate(workspace) for workspace in workspaces]


@router.get("/workspaces/{workspace_id}", response_model=WorkspaceDetailResponse)
async def get_workspace(
    workspace_id: UUID,
    repository: HdlRepositoryDep,
    current_user_id: CurrentUserId,
) -> WorkspaceDetailResponse:
    """Return a workspace with its counts and latest revision, or 404."""
    try:
        workspace = await get_workspace_use_case(repository, workspace_id)
    except WorkspaceNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found"
        ) from error
    return WorkspaceDetailResponse.model_validate(workspace)


@router.patch("/workspaces/{workspace_id}", response_model=WorkspaceDetailResponse)
async def update_workspace(
    workspace_id: UUID,
    payload: WorkspaceUpdate,
    repository: HdlRepositoryDep,
    current_user_id: CurrentUserId,
) -> WorkspaceDetailResponse:
    """Update the supplied workspace fields; explicit nulls clear values."""
    try:
        current = await get_workspace_use_case(repository, workspace_id)
    except WorkspaceNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found"
        ) from error

    provided = payload.model_fields_set
    if "name" in provided and payload.name is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Workspace name cannot be null",
        )

    name = payload.name if "name" in provided else current.name
    description = (
        payload.description if "description" in provided else current.description
    )
    top_module = (
        payload.top_module if "top_module" in provided else current.top_module
    )
    simulation_top_module = (
        payload.simulation_top_module
        if "simulation_top_module" in provided
        else current.simulation_top_module
    )

    try:
        workspace = await update_workspace_use_case(
            repository,
            workspace_id,
            name,
            description,
            _validated_top_module(top_module),
            _validated_top_module(simulation_top_module),
        )
    except WorkspaceNameConflict as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Workspace name already exists",
        ) from error
    return WorkspaceDetailResponse.model_validate(workspace)


@router.get(
    "/workspaces/{workspace_id}/files",
    response_model=list[FileSummaryResponse],
)
async def list_files(
    workspace_id: UUID,
    repository: HdlRepositoryDep,
    current_user_id: CurrentUserId,
) -> list[FileSummaryResponse]:
    """Return a workspace's files and directories in path order."""
    try:
        files = await list_files_use_case(repository, workspace_id)
    except WorkspaceNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found"
        ) from error
    return [FileSummaryResponse.model_validate(file) for file in files]


@router.get(
    "/workspaces/{workspace_id}/files/{file_id}",
    response_model=FileDetailResponse,
)
async def get_file(
    workspace_id: UUID,
    file_id: UUID,
    repository: HdlRepositoryDep,
    storage: HdlStorageDep,
    current_user_id: CurrentUserId,
) -> FileDetailResponse:
    """Return one file or directory with its content, or 404."""
    try:
        file = await get_file_use_case(
            repository, storage, workspace_id, file_id
        )
    except FileNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="File not found"
        ) from error
    except StorageFailure as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="Storage unavailable"
        ) from error
    return FileDetailResponse.model_validate(file)


@router.post(
    "/workspaces/{workspace_id}/files",
    status_code=status.HTTP_201_CREATED,
    response_model=FileDetailResponse,
)
async def create_file(
    workspace_id: UUID,
    payload: FileCreate,
    repository: HdlRepositoryDep,
    storage: HdlStorageDep,
    current_user_id: CurrentUserId,
    max_source_bytes: MaxSourceBytesDep,
) -> FileDetailResponse:
    """Create a file or directory, creating missing parent directories."""
    try:
        file = await create_file_use_case(
            repository,
            storage,
            workspace_id,
            payload.path,
            payload.kind,
            payload.content,
            current_user_id,
            max_source_bytes,
        )
    except WorkspaceNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found"
        ) from error
    except (DuplicatePath, PathConflict) as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="File path conflict"
        ) from error
    except (TooManyFiles, WorkspaceTooLarge) as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Workspace limit exceeded"
        ) from error
    except FileTooLarge as error:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="File too large"
        ) from error
    except DirectoryImmutable as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Directories cannot have content",
        ) from error
    except InvalidPath as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Invalid path"
        ) from error
    except StorageFailure as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="Storage unavailable"
        ) from error
    return FileDetailResponse.model_validate(file)


@router.patch(
    "/workspaces/{workspace_id}/files/{file_id}",
    response_model=FileDetailResponse,
)
async def update_file(
    workspace_id: UUID,
    file_id: UUID,
    payload: FileUpdate,
    repository: HdlRepositoryDep,
    storage: HdlStorageDep,
    current_user_id: CurrentUserId,
    max_source_bytes: MaxSourceBytesDep,
) -> FileDetailResponse:
    """Update a file's path and/or content under an optimistic version check."""
    try:
        file = await update_file_use_case(
            repository,
            storage,
            workspace_id,
            file_id,
            payload.path,
            payload.content,
            payload.expected_version,
            current_user_id,
            max_source_bytes,
        )
    except FileNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="File not found"
        ) from error
    except (DuplicatePath, PathConflict) as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="File path conflict"
        ) from error
    except FileVersionConflict as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="File version conflict"
        ) from error
    except (TooManyFiles, WorkspaceTooLarge) as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Workspace limit exceeded"
        ) from error
    except FileTooLarge as error:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="File too large"
        ) from error
    except DirectoryImmutable as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Directories cannot be renamed or given content",
        ) from error
    except InvalidPath as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Invalid path"
        ) from error
    except StorageFailure as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="Storage unavailable"
        ) from error
    return FileDetailResponse.model_validate(file)


@router.delete(
    "/workspaces/{workspace_id}/files/{file_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def delete_file(
    workspace_id: UUID,
    file_id: UUID,
    repository: HdlRepositoryDep,
    current_user_id: CurrentUserId,
) -> None:
    """Delete a file or empty directory."""
    try:
        await delete_file_use_case(repository, workspace_id, file_id)
    except FileNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="File not found"
        ) from error
    except DirectoryNotEmpty as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Directory not empty"
        ) from error


def _content_disposition(filename: str) -> str:
    """Build a Latin-1-safe Content-Disposition with an RFC 5987 UTF-8 filename."""
    fallback = filename.encode("ascii", "ignore").decode()
    fallback = (
        fallback.replace('"', "").replace("\r", "").replace("\n", "").strip()
        or "artifact"
    )
    return (
        f'attachment; filename="{fallback}"; '
        f"filename*=UTF-8''{quote(filename, safe='')}"
    )


def _zip_response(archive: BinaryIO, filename: str) -> StreamingResponse:
    return StreamingResponse(
        archive,
        media_type="application/zip",
        headers={"Content-Disposition": _content_disposition(filename)},
    )


def _read_blob(storage: HdlStorage, object_key: str) -> bytes:
    """Read an artifact blob, closing the stream afterwards."""
    stream = storage.open(object_key)
    try:
        return stream.read()
    finally:
        stream.close()


def _waveform_response(waveform: Waveform) -> WaveformResponse:
    return WaveformResponse(
        timescale=waveform.timescale,
        end_time=waveform.end_time,
        truncated=waveform.truncated,
        signals=[
            WaveformSignalResponse(
                id=signal.identifier,
                name=signal.name,
                scope=signal.scope,
                width=signal.width,
                changes=signal.changes,
            )
            for signal in waveform.signals
        ],
    )


@router.post(
    "/workspaces/{workspace_id}/revisions",
    status_code=status.HTTP_201_CREATED,
    response_model=RevisionDetailResponse,
)
async def create_revision(
    workspace_id: UUID,
    payload: RevisionCreate,
    repository: HdlRepositoryDep,
    storage: HdlStorageDep,
    current_user_id: CurrentUserId,
) -> RevisionDetailResponse:
    """Snapshot a workspace's current files and top modules."""
    try:
        revision = await create_revision_use_case(
            repository,
            storage,
            workspace_id,
            payload.message,
            current_user_id,
        )
    except WorkspaceNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found"
        ) from error
    except (EmptyWorkspace, WorkspaceTooLarge) as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Workspace is empty or exceeds its size limit",
        ) from error
    return RevisionDetailResponse.model_validate(revision)


@router.get(
    "/workspaces/{workspace_id}/revisions",
    response_model=list[RevisionSummaryResponse],
)
async def list_revisions(
    workspace_id: UUID,
    repository: HdlRepositoryDep,
    current_user_id: CurrentUserId,
) -> list[RevisionSummaryResponse]:
    """Return a workspace's revisions newest-first."""
    try:
        revisions = await list_revisions_use_case(repository, workspace_id)
    except WorkspaceNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found"
        ) from error
    return [
        RevisionSummaryResponse.model_validate(revision)
        for revision in revisions
    ]


@router.get(
    "/workspaces/{workspace_id}/revisions/{revision_id}",
    response_model=RevisionDetailResponse,
)
async def get_revision(
    workspace_id: UUID,
    revision_id: UUID,
    repository: HdlRepositoryDep,
    current_user_id: CurrentUserId,
) -> RevisionDetailResponse:
    """Return one revision with its manifest, or 404."""
    try:
        revision = await get_revision_use_case(
            repository, workspace_id, revision_id
        )
    except RevisionNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Revision not found"
        ) from error
    return RevisionDetailResponse.model_validate(revision)


@router.get("/workspaces/{workspace_id}/revisions/{revision_id}/download")
async def download_revision(
    workspace_id: UUID,
    revision_id: UUID,
    repository: HdlRepositoryDep,
    storage: HdlStorageDep,
    current_user_id: CurrentUserId,
) -> StreamingResponse:
    """Stream a revision snapshot as a ZIP archive."""
    try:
        archive, filename = await export_revision_use_case(
            repository, storage, workspace_id, revision_id
        )
    except (WorkspaceNotFound, RevisionNotFound) as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Revision not found"
        ) from error
    except StorageFailure as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="Storage unavailable"
        ) from error
    return _zip_response(archive, filename)


@router.post(
    "/workspaces/{workspace_id}/revisions/{revision_id}/publish",
    status_code=status.HTTP_201_CREATED,
    response_model=DeliverableResponse,
)
async def publish_revision(
    workspace_id: UUID,
    revision_id: UUID,
    repository: HdlRepositoryDep,
    storage: HdlStorageDep,
    current_user_id: CurrentUserId,
    required_job_types: RequiredJobTypesDep,
    max_bundle_bytes: MaxBundleBytesDep,
    response: Response,
) -> DeliverableResponse:
    """Publish a revision once its required evidence succeeded; idempotent."""
    try:
        envelope, created = await publish_revision_use_case(
            repository,
            storage,
            workspace_id,
            revision_id,
            current_user_id,
            required_job_types,
            max_bundle_bytes,
        )
    except (WorkspaceNotFound, RevisionNotFound) as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Workspace or revision not found",
        ) from error
    except MissingEvidence as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Missing required evidence: {', '.join(error.missing)}",
        ) from error
    except BundleTooLarge as error:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Deliverable bundle too large",
        ) from error
    except StorageFailure as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="Storage unavailable"
        ) from error
    if not created:
        response.status_code = status.HTTP_200_OK
    return DeliverableResponse.model_validate(envelope)


@router.get(
    "/workspaces/{workspace_id}/revisions/{revision_id}/release",
    response_model=DeliverableResponse,
)
async def get_revision_release(
    workspace_id: UUID,
    revision_id: UUID,
    repository: HdlRepositoryDep,
    current_user_id: CurrentUserId,
) -> DeliverableResponse:
    """Return a revision's published deliverable envelope, or 404."""
    try:
        envelope = await get_release_use_case(
            repository, workspace_id, revision_id
        )
    except (WorkspaceNotFound, RevisionNotFound, ReleaseNotFound) as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Release not found",
        ) from error
    return DeliverableResponse.model_validate(envelope)


@router.get("/workspace-releases/{release_id}/download")
async def download_release(
    release_id: UUID,
    repository: HdlRepositoryDep,
    storage: HdlStorageDep,
    current_user_id: CurrentUserId,
) -> StreamingResponse:
    """Stream a release's deliverable bundle as a ZIP attachment."""
    try:
        archive, filename = await open_release_bundle_use_case(
            repository, storage, release_id
        )
    except ReleaseNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Release not found"
        ) from error
    except StorageFailure as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="Storage unavailable"
        ) from error
    return _zip_response(archive, filename)


@router.get(
    "/workspace-releases/{release_id}/artifacts/{artifact_id}/download"
)
async def download_release_artifact(
    release_id: UUID,
    artifact_id: UUID,
    repository: HdlRepositoryDep,
    storage: HdlStorageDep,
    current_user_id: CurrentUserId,
) -> StreamingResponse:
    """Stream one artifact recorded in a release's evidence."""
    try:
        artifact = await get_release_artifact_use_case(
            repository, release_id, artifact_id
        )
    except (ReleaseNotFound, ArtifactNotFound) as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Artifact not found"
        ) from error
    try:
        stream = await run_in_threadpool(storage.open, artifact.object_key)
    except StorageFailure as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="Storage unavailable"
        ) from error
    return StreamingResponse(
        stream,
        media_type=artifact.content_type,
        headers={"Content-Disposition": _content_disposition(artifact.filename)},
    )


@router.get(
    "/workspace-releases/{release_id}/artifacts/{artifact_id}/waveform",
    response_model=WaveformResponse,
)
async def get_release_artifact_waveform(
    release_id: UUID,
    artifact_id: UUID,
    repository: HdlRepositoryDep,
    storage: HdlStorageDep,
    limits: WaveformLimitsDep,
    current_user_id: CurrentUserId,
) -> WaveformResponse:
    """Parse a released VCD artifact into signals and value changes."""
    try:
        artifact = await get_release_artifact_use_case(
            repository, release_id, artifact_id
        )
    except (ReleaseNotFound, ArtifactNotFound) as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Artifact not found"
        ) from error
    if artifact.kind != ArtifactKind.VCD:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Artifact is not a VCD waveform",
        )
    if artifact.size_bytes > limits.max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Waveform too large",
        )
    try:
        data = await run_in_threadpool(_read_blob, storage, artifact.object_key)
        waveform = await run_in_threadpool(
            parse_vcd,
            data,
            max_signals=limits.max_signals,
            max_changes=limits.max_changes,
        )
    except StorageFailure as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="Storage unavailable"
        ) from error
    except InvalidWaveform as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid waveform",
        ) from error
    return _waveform_response(waveform)


@router.get("/workspaces/{workspace_id}/download")
async def download_workspace(
    workspace_id: UUID,
    repository: HdlRepositoryDep,
    storage: HdlStorageDep,
    current_user_id: CurrentUserId,
) -> StreamingResponse:
    """Stream the current working copy as a ZIP archive."""
    try:
        archive, filename = await export_workspace_use_case(
            repository, storage, workspace_id
        )
    except WorkspaceNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found"
        ) from error
    except StorageFailure as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="Storage unavailable"
        ) from error
    return _zip_response(archive, filename)


@router.post(
    "/workspaces/{workspace_id}/jobs",
    status_code=status.HTTP_201_CREATED,
    response_model=JobResponse,
)
async def create_job(
    workspace_id: UUID,
    payload: JobCreate,
    repository: HdlRepositoryDep,
    queue: JobQueueDep,
    current_user_id: CurrentUserId,
) -> JobResponse:
    """Queue an EDA job for a revision in the workspace."""
    try:
        job = await create_job_use_case(
            repository,
            queue,
            workspace_id,
            payload.job_type,
            payload.revision_id,
            current_user_id,
        )
    except RevisionNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Revision not found"
        ) from error
    except RevisionSourceMissing as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Revision has no Verilog or SystemVerilog sources",
        ) from error
    except TopModuleRequired as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A top module is required for synthesis",
        ) from error
    except QueueUnavailable as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="Job queue unavailable"
        ) from error
    return JobResponse.model_validate(job)


@router.get(
    "/workspaces/{workspace_id}/jobs", response_model=list[JobResponse]
)
async def list_jobs(
    workspace_id: UUID,
    repository: HdlRepositoryDep,
    current_user_id: CurrentUserId,
    job_type: JobType | None = None,
    job_status: Annotated[JobStatus | None, Query(alias="status")] = None,
    revision_id: UUID | None = None,
) -> list[JobResponse]:
    """Return a workspace's jobs newest-first, optionally filtered."""
    try:
        jobs = await list_jobs_use_case(
            repository, workspace_id, job_type, job_status, revision_id
        )
    except WorkspaceNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found"
        ) from error
    except RevisionNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Revision not found"
        ) from error
    return [JobResponse.model_validate(job) for job in jobs]


@router.get("/jobs/{job_id}", response_model=JobDetailResponse)
async def get_job(
    job_id: UUID,
    repository: HdlRepositoryDep,
    current_user_id: CurrentUserId,
) -> JobDetailResponse:
    """Return one job with its artifacts, or 404."""
    try:
        job = await get_job_use_case(repository, job_id)
    except JobNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Job not found"
        ) from error
    return JobDetailResponse.model_validate(job)


@router.post("/jobs/{job_id}/cancel", response_model=JobResponse)
async def cancel_job(
    job_id: UUID,
    repository: HdlRepositoryDep,
    queue: JobQueueDep,
    current_user_id: CurrentUserId,
) -> JobResponse:
    """Cancel a queued or running job."""
    try:
        job = await cancel_job_use_case(repository, queue, job_id)
    except JobNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Job not found"
        ) from error
    except QueueUnavailable as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="Job queue unavailable"
        ) from error
    except JobNotCancellable as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Job cannot be cancelled"
        ) from error
    return JobResponse.model_validate(job)


@router.get("/job-artifacts/{artifact_id}/download")
async def download_artifact(
    artifact_id: UUID,
    repository: HdlRepositoryDep,
    storage: HdlStorageDep,
    current_user_id: CurrentUserId,
) -> StreamingResponse:
    """Stream a stored artifact as an attachment."""
    artifact = await repository.get_artifact(artifact_id)
    if artifact is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Artifact not found"
        )
    try:
        stream = await run_in_threadpool(storage.open, artifact.object_key)
    except StorageFailure as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="Storage unavailable"
        ) from error
    return StreamingResponse(
        stream,
        media_type=artifact.content_type,
        headers={
            "Content-Disposition": _content_disposition(artifact.filename)
        },
    )


@router.get(
    "/job-artifacts/{artifact_id}/waveform", response_model=WaveformResponse
)
async def get_artifact_waveform(
    artifact_id: UUID,
    repository: HdlRepositoryDep,
    storage: HdlStorageDep,
    limits: WaveformLimitsDep,
    current_user_id: CurrentUserId,
) -> WaveformResponse:
    """Parse a stored VCD artifact into signals and value changes."""
    artifact = await repository.get_artifact(artifact_id)
    if artifact is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Artifact not found"
        )
    if artifact.kind != ArtifactKind.VCD:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Artifact is not a VCD waveform",
        )
    if artifact.size_bytes > limits.max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Waveform too large",
        )

    try:
        data = await run_in_threadpool(
            _read_blob, storage, artifact.object_key
        )
        waveform = await run_in_threadpool(
            parse_vcd,
            data,
            max_signals=limits.max_signals,
            max_changes=limits.max_changes,
        )
    except StorageFailure as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY, detail="Storage unavailable"
        ) from error
    except InvalidWaveform as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid waveform",
        ) from error
    return _waveform_response(waveform)
