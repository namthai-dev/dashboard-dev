from collections.abc import Iterator
from contextlib import contextmanager
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from services.synthesis_service.apps.errors import (
    BundleIntegrityError,
    DeliverableRejected,
    QueueUnavailable,
    RunNotPublishable,
    SynthesisRunNotCancellable,
    SynthesisRunNotFound,
    SynthesisRunNotPreparable,
)
from services.synthesis_service.apps.prepare import (
    prepare_run as prepare_run_use_case,
)
from services.synthesis_service.apps.publish import (
    get_release as get_release_use_case,
)
from services.synthesis_service.apps.publish import (
    publish_run as publish_run_use_case,
)
from services.synthesis_service.apps.runs import (
    cancel_run as cancel_run_use_case,
)
from services.synthesis_service.apps.runs import (
    create_run as create_run_use_case,
)
from services.synthesis_service.apps.runs import (
    get_run as get_run_use_case,
)
from services.synthesis_service.apps.runs import (
    list_runs as list_runs_use_case,
)
from services.synthesis_service.interfaces.http.dependencies import (
    CurrentUserId,
    MaxBundleBytesDep,
    MaxUncompressedBytesDep,
    RunQueueDep,
    SynthesisRunRepositoryDep,
    SynthesisStorageDep,
)
from services.synthesis_service.interfaces.http.schemas import (
    DeliverableResponse,
    SynthesisArtifactResponse,
    SynthesisPrepareRequest,
    SynthesisPrepareResponse,
    SynthesisRunCreate,
    SynthesisRunResponse,
)

router = APIRouter(prefix="/api/v1/synthesis", tags=["synthesis"])

_ERRORS: dict[type[Exception], tuple[int, str]] = {
    SynthesisRunNotFound: (status.HTTP_404_NOT_FOUND, "Run not found"),
    SynthesisRunNotCancellable: (
        status.HTTP_409_CONFLICT,
        "Run cannot be cancelled",
    ),
    SynthesisRunNotPreparable: (
        status.HTTP_409_CONFLICT,
        "Run cannot be prepared",
    ),
    DeliverableRejected: (
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "Invalid deliverable envelope",
    ),
    BundleIntegrityError: (
        status.HTTP_409_CONFLICT,
        "Deliverable bundle rejected",
    ),
    QueueUnavailable: (
        status.HTTP_502_BAD_GATEWAY,
        "Job queue unavailable",
    ),
    RunNotPublishable: (
        status.HTTP_409_CONFLICT,
        "Run cannot be published",
    ),
}

_DETAILED_ERRORS = {
    BundleIntegrityError,
    RunNotPublishable,
}


@contextmanager
def _translate_errors() -> Iterator[None]:
    """Map synthesis use-case errors to HTTP responses."""
    try:
        yield
    except tuple(_ERRORS) as error:
        status_code, detail = _ERRORS[type(error)]
        if type(error) in _DETAILED_ERRORS:
            detail = str(error)
        raise HTTPException(status_code=status_code, detail=detail) from error


@router.post(
    "/runs",
    status_code=status.HTTP_201_CREATED,
    response_model=SynthesisRunResponse,
)
async def create_run(
    payload: SynthesisRunCreate,
    repository: SynthesisRunRepositoryDep,
    current_user_id: CurrentUserId,
) -> SynthesisRunResponse:
    """Queue a synthesis run for an accepted DV deliverable."""
    run = await create_run_use_case(
        repository,
        payload.project_id,
        payload.handoff_id,
        payload.deliverable_id,
        payload.top_module,
        current_user_id,
    )
    return SynthesisRunResponse.model_validate(run)


@router.get("/runs", response_model=list[SynthesisRunResponse])
async def list_runs(
    project_id: UUID,
    repository: SynthesisRunRepositoryDep,
    current_user_id: CurrentUserId,
) -> list[SynthesisRunResponse]:
    """Return a project's synthesis runs newest-first."""
    runs = await list_runs_use_case(repository, project_id)
    return [SynthesisRunResponse.model_validate(run) for run in runs]


@router.get("/runs/{run_id}", response_model=SynthesisRunResponse)
async def get_run(
    run_id: UUID,
    repository: SynthesisRunRepositoryDep,
    current_user_id: CurrentUserId,
) -> SynthesisRunResponse:
    """Return one synthesis run, or 404."""
    with _translate_errors():
        run = await get_run_use_case(repository, run_id)
    return SynthesisRunResponse.model_validate(run)


@router.post("/runs/{run_id}/cancel", response_model=SynthesisRunResponse)
async def cancel_run(
    run_id: UUID,
    repository: SynthesisRunRepositoryDep,
    current_user_id: CurrentUserId,
) -> SynthesisRunResponse:
    """Cancel a queued synthesis run."""
    with _translate_errors():
        run = await cancel_run_use_case(repository, run_id)
    return SynthesisRunResponse.model_validate(run)


@router.post(
    "/runs/{run_id}/prepare", response_model=SynthesisPrepareResponse
)
async def prepare_run(
    run_id: UUID,
    payload: SynthesisPrepareRequest,
    repository: SynthesisRunRepositoryDep,
    queue: RunQueueDep,
    current_user_id: CurrentUserId,
) -> SynthesisPrepareResponse:
    """Record a run's accepted DV bundle reference and queue it; idempotent."""
    with _translate_errors():
        await prepare_run_use_case(
            repository, queue, run_id, payload.deliverable
        )
        run = await get_run_use_case(repository, run_id)
    return SynthesisPrepareResponse(run=SynthesisRunResponse.model_validate(run))


@router.get(
    "/runs/{run_id}/artifacts", response_model=list[SynthesisArtifactResponse]
)
async def list_run_artifacts(
    run_id: UUID,
    repository: SynthesisRunRepositoryDep,
    current_user_id: CurrentUserId,
) -> list[SynthesisArtifactResponse]:
    """Return a run's stored artifacts."""
    with _translate_errors():
        await get_run_use_case(repository, run_id)
    artifacts = await repository.artifacts_for_run(run_id)
    return [
        SynthesisArtifactResponse.model_validate(artifact)
        for artifact in artifacts
    ]


@router.post(
    "/runs/{run_id}/publish",
    status_code=status.HTTP_201_CREATED,
    response_model=DeliverableResponse,
)
async def publish_run(
    run_id: UUID,
    repository: SynthesisRunRepositoryDep,
    storage: SynthesisStorageDep,
    max_bundle_bytes: MaxBundleBytesDep,
    max_uncompressed_bytes: MaxUncompressedBytesDep,
    current_user_id: CurrentUserId,
    response: Response,
) -> DeliverableResponse:
    """Publish a succeeded run as an immutable SYNTHESIS_RESULT deliverable."""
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
    repository: SynthesisRunRepositoryDep,
    current_user_id: CurrentUserId,
) -> DeliverableResponse:
    """Return a run's published SYNTHESIS_RESULT envelope, or 409."""
    with _translate_errors():
        envelope = await get_release_use_case(repository, run_id)
    return DeliverableResponse.model_validate(envelope)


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


@router.get("/run-artifacts/{artifact_id}/download")
async def download_artifact(
    artifact_id: UUID,
    repository: SynthesisRunRepositoryDep,
    storage: SynthesisStorageDep,
    current_user_id: CurrentUserId,
) -> StreamingResponse:
    """Stream a synthesis run artifact as an attachment."""
    artifact = await repository.get_artifact(artifact_id)
    if artifact is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Artifact not found"
        )
    stream = await run_in_threadpool(storage.open, artifact.object_key)
    return StreamingResponse(
        stream,
        media_type=artifact.content_type,
        headers={"Content-Disposition": _content_disposition(artifact.filename)},
    )
