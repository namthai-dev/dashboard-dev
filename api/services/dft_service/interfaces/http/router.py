from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, File, Form, HTTPException, Response, UploadFile, status
from fastapi.responses import StreamingResponse

from services.dft_service.apps.artifacts import (
    list_artifacts as list_artifacts_use_case,
)
from services.dft_service.apps.artifacts import (
    open_artifact as open_artifact_use_case,
)
from services.dft_service.apps.artifacts import (
    upload_artifact as upload_artifact_use_case,
)
from services.dft_service.apps.errors import (
    ArtifactNotFound,
    ArtifactTooLarge,
    BundleIntegrityError,
    DeliverableRejected,
    DftRunLocked,
    DftRunNotCancellable,
    DftRunNotFound,
    DftRunVersionConflict,
    EmptyArtifact,
    InvalidArtifactKind,
    InvalidDftTransition,
    RunNotPublishable,
    StorageFailure,
)
from services.dft_service.apps.ports import UploadedFile
from services.dft_service.apps.prepare import (
    prepare_run as prepare_run_use_case,
)
from services.dft_service.apps.publish import (
    get_release as get_release_use_case,
)
from services.dft_service.apps.publish import (
    publish_run as publish_run_use_case,
)
from services.dft_service.apps.runs import (
    cancel_run as cancel_run_use_case,
)
from services.dft_service.apps.runs import (
    create_run as create_run_use_case,
)
from services.dft_service.apps.runs import (
    get_run as get_run_use_case,
)
from services.dft_service.apps.runs import (
    list_runs as list_runs_use_case,
)
from services.dft_service.apps.runs import (
    update_run as update_run_use_case,
)
from services.dft_service.interfaces.http.dependencies import (
    CurrentUserId,
    DftRepositoryDep,
    DftStorageDep,
    MaxArtifactBytesDep,
    MaxBundleBytesDep,
    MaxUncompressedBytesDep,
)
from services.dft_service.interfaces.http.schemas import (
    DeliverableResponse,
    DftArtifactResponse,
    DftPrepareRequest,
    DftRunCreate,
    DftRunResponse,
    DftRunUpdate,
)

router = APIRouter(prefix="/api/v1/dft", tags=["dft"])

_ERRORS: dict[type[Exception], tuple[int, str]] = {
    DftRunNotFound: (status.HTTP_404_NOT_FOUND, "Run not found"),
    ArtifactNotFound: (status.HTTP_404_NOT_FOUND, "Artifact not found"),
    DftRunNotCancellable: (
        status.HTTP_409_CONFLICT,
        "Run cannot be cancelled",
    ),
    InvalidDftTransition: (
        status.HTTP_409_CONFLICT,
        "Invalid run transition",
    ),
    DftRunVersionConflict: (
        status.HTTP_409_CONFLICT,
        "Run changed; reload before updating",
    ),
    DftRunLocked: (
        status.HTTP_409_CONFLICT,
        "Run is closed for new evidence",
    ),
    InvalidArtifactKind: (
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "Unknown artifact kind",
    ),
    ArtifactTooLarge: (
        status.HTTP_413_CONTENT_TOO_LARGE,
        "Artifact exceeds the size limit",
    ),
    EmptyArtifact: (
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "Artifact is empty",
    ),
    StorageFailure: (
        status.HTTP_502_BAD_GATEWAY,
        "Storage unavailable",
    ),
    DeliverableRejected: (
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "Invalid deliverable envelope",
    ),
    BundleIntegrityError: (
        status.HTTP_409_CONFLICT,
        "Deliverable bundle rejected",
    ),
    RunNotPublishable: (
        status.HTTP_409_CONFLICT,
        "Run cannot be published",
    ),
}

_DETAILED_ERRORS = (BundleIntegrityError, RunNotPublishable)


@contextmanager
def _translate_errors() -> Iterator[None]:
    """Map DFT use-case errors to HTTP responses."""
    try:
        yield
    except tuple(_ERRORS) as error:
        status_code, detail = _ERRORS[type(error)]
        if isinstance(error, _DETAILED_ERRORS):
            detail = str(error)
        raise HTTPException(status_code=status_code, detail=detail) from error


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
    "/runs", status_code=status.HTTP_201_CREATED, response_model=DftRunResponse
)
async def create_run(
    payload: DftRunCreate,
    repository: DftRepositoryDep,
    current_user_id: CurrentUserId,
) -> DftRunResponse:
    """Create a DRAFT DFT run for an accepted synthesis deliverable."""
    run = await create_run_use_case(
        repository,
        payload.project_id,
        payload.handoff_id,
        payload.deliverable_id,
        current_user_id,
    )
    return DftRunResponse.model_validate(run)


@router.get("/runs", response_model=list[DftRunResponse])
async def list_runs(
    project_id: UUID,
    repository: DftRepositoryDep,
    current_user_id: CurrentUserId,
) -> list[DftRunResponse]:
    """Return a project's DFT runs newest-first."""
    runs = await list_runs_use_case(repository, project_id)
    return [DftRunResponse.model_validate(run) for run in runs]


@router.get("/runs/{run_id}", response_model=DftRunResponse)
async def get_run(
    run_id: UUID,
    repository: DftRepositoryDep,
    current_user_id: CurrentUserId,
) -> DftRunResponse:
    """Return one DFT run, or 404."""
    with _translate_errors():
        run = await get_run_use_case(repository, run_id)
    return DftRunResponse.model_validate(run)


@router.patch("/runs/{run_id}", response_model=DftRunResponse)
async def update_run(
    run_id: UUID,
    payload: DftRunUpdate,
    repository: DftRepositoryDep,
    current_user_id: CurrentUserId,
) -> DftRunResponse:
    """Apply a status change and/or summary replacement to a run."""
    with _translate_errors():
        run = await update_run_use_case(
            repository, run_id, payload.status, payload.summary, payload.error_message
        )
    return DftRunResponse.model_validate(run)


@router.post(
    "/runs/{run_id}/prepare", response_model=DftRunResponse
)
async def prepare_run(
    run_id: UUID,
    payload: DftPrepareRequest,
    repository: DftRepositoryDep,
    current_user_id: CurrentUserId,
) -> DftRunResponse:
    """Record a run's accepted synthesis bundle reference; idempotent."""
    with _translate_errors():
        await prepare_run_use_case(repository, run_id, payload.deliverable)
        run = await get_run_use_case(repository, run_id)
    return DftRunResponse.model_validate(run)


@router.post(
    "/runs/{run_id}/publish",
    status_code=status.HTTP_201_CREATED,
    response_model=DeliverableResponse,
)
async def publish_run(
    run_id: UUID,
    repository: DftRepositoryDep,
    storage: DftStorageDep,
    max_bundle_bytes: MaxBundleBytesDep,
    max_uncompressed_bytes: MaxUncompressedBytesDep,
    current_user_id: CurrentUserId,
    response: Response,
) -> DeliverableResponse:
    """Publish a completed run's evidence as a DFT_RESULT deliverable."""
    with _translate_errors():
        envelope, created = await publish_run_use_case(
            repository,
            storage,
            run_id,
            current_user_id,
            max_bundle_bytes,
            max_uncompressed_bytes,
        )
    if not created:
        response.status_code = status.HTTP_200_OK
    return DeliverableResponse.model_validate(envelope)


@router.get("/runs/{run_id}/release", response_model=DeliverableResponse)
async def get_run_release(
    run_id: UUID,
    repository: DftRepositoryDep,
    current_user_id: CurrentUserId,
) -> DeliverableResponse:
    """Return a run's published DFT_RESULT envelope, or 409."""
    with _translate_errors():
        envelope = await get_release_use_case(repository, run_id)
    return DeliverableResponse.model_validate(envelope)


@router.post("/runs/{run_id}/cancel", response_model=DftRunResponse)
async def cancel_run(
    run_id: UUID,
    repository: DftRepositoryDep,
    current_user_id: CurrentUserId,
) -> DftRunResponse:
    """Cancel a draft or running DFT run."""
    with _translate_errors():
        run = await cancel_run_use_case(repository, run_id)
    return DftRunResponse.model_validate(run)


@router.post(
    "/runs/{run_id}/artifacts",
    status_code=status.HTTP_201_CREATED,
    response_model=DftArtifactResponse,
)
async def upload_artifact(
    run_id: UUID,
    file: Annotated[UploadFile, File()],
    kind: Annotated[str, Form()],
    repository: DftRepositoryDep,
    storage: DftStorageDep,
    max_bytes: MaxArtifactBytesDep,
    current_user_id: CurrentUserId,
) -> DftArtifactResponse:
    """Store an evidence upload against a run."""
    with _translate_errors():
        artifact = await upload_artifact_use_case(
            repository,
            storage,
            run_id,
            kind,
            UploadedFile(
                filename=file.filename or "artifact",
                content_type=file.content_type or "application/octet-stream",
                stream=file.file,
            ),
            current_user_id,
            max_bytes,
        )
    return DftArtifactResponse.model_validate(artifact)


@router.get(
    "/runs/{run_id}/artifacts", response_model=list[DftArtifactResponse]
)
async def list_artifacts(
    run_id: UUID,
    repository: DftRepositoryDep,
    current_user_id: CurrentUserId,
) -> list[DftArtifactResponse]:
    """Return a run's evidence artifacts."""
    with _translate_errors():
        artifacts = await list_artifacts_use_case(repository, run_id)
    return [
        DftArtifactResponse.model_validate(artifact) for artifact in artifacts
    ]


@router.get("/artifacts/{artifact_id}/download")
async def download_artifact(
    artifact_id: UUID,
    repository: DftRepositoryDep,
    storage: DftStorageDep,
    current_user_id: CurrentUserId,
) -> StreamingResponse:
    """Stream an evidence artifact as an attachment."""
    with _translate_errors():
        artifact, stream = await open_artifact_use_case(
            repository, storage, artifact_id
        )
    return StreamingResponse(
        stream,
        media_type=artifact.content_type,
        headers={"Content-Disposition": _content_disposition(artifact.filename)},
    )
