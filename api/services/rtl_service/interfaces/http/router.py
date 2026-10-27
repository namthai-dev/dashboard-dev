from typing import Annotated, BinaryIO
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, File, HTTPException, Query, UploadFile, status
from starlette.concurrency import iterate_in_threadpool
from starlette.responses import StreamingResponse

from services.rtl_service.apps.artifacts import (
    list_artifacts as list_artifacts_use_case,
)
from services.rtl_service.apps.artifacts import (
    open_artifact as open_artifact_use_case,
)
from services.rtl_service.apps.artifacts import (
    upload_artifact as upload_artifact_use_case,
)
from services.rtl_service.apps.errors import (
    ArtifactNotFound,
    ArtifactObjectMissing,
    ArtifactTooLarge,
    DuplicateCommitId,
    DuplicateModuleName,
    EmptyArtifact,
    ModuleArchived,
    ModuleNotFound,
    NotModuleOwner,
    NotSealAuthorized,
    RevisionNotFound,
    RevisionSealed,
    StorageFailure,
)
from services.rtl_service.apps.modules import (
    create_module as create_module_use_case,
)
from services.rtl_service.apps.modules import get_module as get_module_use_case
from services.rtl_service.apps.modules import (
    list_modules as list_modules_use_case,
)
from services.rtl_service.apps.modules import (
    update_module as update_module_use_case,
)
from services.rtl_service.apps.ports import UploadedFile
from services.rtl_service.apps.revisions import (
    create_revision as create_revision_use_case,
)
from services.rtl_service.apps.revisions import get_revision as get_revision_use_case
from services.rtl_service.apps.revisions import (
    get_revisions as get_revisions_use_case,
)
from services.rtl_service.apps.revisions import (
    list_revisions as list_revisions_use_case,
)
from services.rtl_service.apps.revisions import (
    seal_revision as seal_revision_use_case,
)
from services.rtl_service.interfaces.http.dependencies import (
    ArtifactStorageDep,
    CurrentUserId,
    MaxArtifactBytesDep,
    RtlRepositoryDep,
)
from services.rtl_service.interfaces.http.schemas import (
    ArtifactResponse,
    ModuleCreate,
    ModuleResponse,
    ModuleUpdate,
    RevisionCreate,
    RevisionDetailResponse,
    RevisionSummaryResponse,
)

router = APIRouter(prefix="/api/v1", tags=["rtl"])


def close_stream(stream: BinaryIO) -> None:
    """Close a download stream and return its connection to the pool if supported."""
    stream.close()
    release_conn = getattr(stream, "release_conn", None)
    if release_conn is not None:
        release_conn()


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


@router.post(
    "/projects/{project_id}/modules",
    status_code=status.HTTP_201_CREATED,
    response_model=ModuleResponse,
)
async def create_module(
    project_id: UUID,
    payload: ModuleCreate,
    repository: RtlRepositoryDep,
    current_user_id: CurrentUserId,
) -> ModuleResponse:
    """Register a module owned by the signed-in user."""
    try:
        module = await create_module_use_case(
            repository,
            project_id,
            payload.name,
            payload.description,
            current_user_id,
        )
    except DuplicateModuleName as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Module name already exists",
        ) from error
    return ModuleResponse.model_validate(module)


@router.get(
    "/projects/{project_id}/modules", response_model=list[ModuleResponse]
)
async def list_project_modules(
    project_id: UUID,
    repository: RtlRepositoryDep,
    current_user_id: CurrentUserId,
) -> list[ModuleResponse]:
    """Return a project's modules newest-first; unknown projects are empty."""
    modules = await list_modules_use_case(repository, project_id)
    return [ModuleResponse.model_validate(module) for module in modules]


@router.get("/modules/{module_id}", response_model=ModuleResponse)
async def get_module(
    module_id: UUID,
    repository: RtlRepositoryDep,
    current_user_id: CurrentUserId,
) -> ModuleResponse:
    """Return a module or 404."""
    try:
        module = await get_module_use_case(repository, module_id)
    except ModuleNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Module not found"
        ) from error
    return ModuleResponse.model_validate(module)


@router.patch("/modules/{module_id}", response_model=ModuleResponse)
async def update_module(
    module_id: UUID,
    payload: ModuleUpdate,
    repository: RtlRepositoryDep,
    current_user_id: CurrentUserId,
) -> ModuleResponse:
    """Update a module's description and/or status when the caller owns it."""
    try:
        current = await get_module_use_case(repository, module_id)
        description = (
            payload.description
            if "description" in payload.model_fields_set
            else current.description
        )
        module_status = payload.status or current.status
        module = await update_module_use_case(
            repository,
            module_id,
            description,
            module_status,
            current_user_id,
        )
    except ModuleNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Module not found"
        ) from error
    except NotModuleOwner as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Not the module owner"
        ) from error
    return ModuleResponse.model_validate(module)


@router.post(
    "/modules/{module_id}/revisions",
    status_code=status.HTTP_201_CREATED,
    response_model=RevisionDetailResponse,
)
async def create_revision(
    module_id: UUID,
    payload: RevisionCreate,
    repository: RtlRepositoryDep,
    current_user_id: CurrentUserId,
) -> RevisionDetailResponse:
    """Record a revision on an active module."""
    try:
        revision = await create_revision_use_case(
            repository,
            module_id,
            payload.commit_id,
            payload.branch,
            payload.source_files,
            payload.notes,
            current_user_id,
        )
    except ModuleNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Module not found"
        ) from error
    except ModuleArchived as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Module is archived"
        ) from error
    except DuplicateCommitId as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Commit already has a revision",
        ) from error
    return RevisionDetailResponse.model_validate(revision)


@router.get(
    "/modules/{module_id}/revisions",
    response_model=list[RevisionSummaryResponse],
)
async def list_module_revisions(
    module_id: UUID,
    repository: RtlRepositoryDep,
    current_user_id: CurrentUserId,
) -> list[RevisionSummaryResponse]:
    """Return a module's revisions newest-first, or 404 for an unknown module."""
    try:
        await get_module_use_case(repository, module_id)
    except ModuleNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Module not found"
        ) from error
    revisions = await list_revisions_use_case(repository, module_id)
    return [
        RevisionSummaryResponse.model_validate(revision) for revision in revisions
    ]


@router.get("/revisions", response_model=list[RevisionSummaryResponse])
async def list_revisions_by_ids(
    repository: RtlRepositoryDep,
    current_user_id: CurrentUserId,
    ids: Annotated[list[UUID] | None, Query()] = None,
) -> list[RevisionSummaryResponse]:
    """Return the requested revisions in request order, omitting unknown ids."""
    requested_ids = ids or []
    if not 1 <= len(requested_ids) <= 100:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Provide between 1 and 100 ids",
        )
    revisions = await get_revisions_use_case(repository, requested_ids)
    return [
        RevisionSummaryResponse.model_validate(revision) for revision in revisions
    ]


@router.get(
    "/revisions/{revision_id}", response_model=RevisionDetailResponse
)
async def get_revision(
    revision_id: UUID,
    repository: RtlRepositoryDep,
    current_user_id: CurrentUserId,
) -> RevisionDetailResponse:
    """Return a revision or 404."""
    try:
        revision = await get_revision_use_case(repository, revision_id)
    except RevisionNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Revision not found"
        ) from error
    return RevisionDetailResponse.model_validate(revision)


@router.post(
    "/revisions/{revision_id}/seal", response_model=RevisionDetailResponse
)
async def seal_revision(
    revision_id: UUID,
    repository: RtlRepositoryDep,
    current_user_id: CurrentUserId,
) -> RevisionDetailResponse:
    """Seal a revision the caller created or whose module the caller owns."""
    try:
        revision = await seal_revision_use_case(
            repository, revision_id, current_user_id
        )
    except RevisionNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Revision not found"
        ) from error
    except NotSealAuthorized as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to seal this revision",
        ) from error
    except RevisionSealed as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Revision is sealed"
        ) from error
    return RevisionDetailResponse.model_validate(revision)


@router.post(
    "/revisions/{revision_id}/artifacts",
    status_code=status.HTTP_201_CREATED,
    response_model=ArtifactResponse,
)
async def upload_revision_artifact(
    revision_id: UUID,
    file: Annotated[UploadFile, File()],
    repository: RtlRepositoryDep,
    storage: ArtifactStorageDep,
    max_bytes: MaxArtifactBytesDep,
    current_user_id: CurrentUserId,
) -> ArtifactResponse:
    """Store an uploaded artifact against an open revision."""
    try:
        artifact = await upload_artifact_use_case(
            repository,
            storage,
            revision_id,
            UploadedFile(
                filename=file.filename or "artifact",
                content_type=file.content_type or "application/octet-stream",
                stream=file.file,
            ),
            current_user_id,
            max_bytes,
        )
    except ArtifactTooLarge as error:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="Artifact exceeds the size limit",
        ) from error
    except EmptyArtifact as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Artifact is empty"
        ) from error
    except RevisionSealed as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Revision is sealed"
        ) from error
    except RevisionNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Revision not found"
        ) from error
    except StorageFailure as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Artifact storage failed",
        ) from error
    return ArtifactResponse.model_validate(artifact)


@router.get(
    "/revisions/{revision_id}/artifacts",
    response_model=list[ArtifactResponse],
)
async def list_revision_artifacts(
    revision_id: UUID,
    repository: RtlRepositoryDep,
    current_user_id: CurrentUserId,
) -> list[ArtifactResponse]:
    """Return a revision's artifacts oldest-first, or 404 for an unknown revision."""
    try:
        await get_revision_use_case(repository, revision_id)
    except RevisionNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Revision not found"
        ) from error
    artifacts = await list_artifacts_use_case(repository, revision_id)
    return [ArtifactResponse.model_validate(artifact) for artifact in artifacts]


@router.get("/artifacts/{artifact_id}/download")
async def download_artifact(
    artifact_id: UUID,
    repository: RtlRepositoryDep,
    storage: ArtifactStorageDep,
    current_user_id: CurrentUserId,
) -> StreamingResponse:
    """Stream an artifact's stored bytes as a download."""
    try:
        artifact, stream = await open_artifact_use_case(
            repository, storage, artifact_id
        )
    except (ArtifactNotFound, ArtifactObjectMissing) as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Artifact not found"
        ) from error
    except StorageFailure as error:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Artifact storage failed",
        ) from error

    async def body():
        try:
            async for chunk in iterate_in_threadpool(
                iter(lambda: stream.read(65536), b"")
            ):
                yield chunk
        finally:
            close_stream(stream)

    return StreamingResponse(
        body(),
        media_type=artifact.content_type,
        headers={
            "Content-Disposition": _content_disposition(artifact.filename),
            "Content-Length": str(artifact.size_bytes),
        },
    )
