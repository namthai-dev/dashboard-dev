from collections.abc import Iterator
from contextlib import contextmanager
from typing import BinaryIO
from urllib.parse import quote
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool

from services.dv_service.apps.errors import (
    BundleIntegrityError,
    DeliverableRejected,
    DiscoveryFailed,
    DvRunNotCancellable,
    DvRunNotFound,
    DvRunNotPreparable,
    InvalidWaveform,
    QueueUnavailable,
    RunNotPublishable,
)
from services.dv_service.apps.ports import DvStorage
from services.dv_service.apps.prepare import (
    prepare_run as prepare_run_use_case,
)
from services.dv_service.apps.publish import (
    get_release as get_release_use_case,
)
from services.dv_service.apps.publish import (
    publish_run as publish_run_use_case,
)
from services.dv_service.apps.runs import (
    cancel_run as cancel_run_use_case,
)
from services.dv_service.apps.runs import (
    create_run as create_run_use_case,
)
from services.dv_service.apps.runs import (
    get_run as get_run_use_case,
)
from services.dv_service.apps.runs import (
    list_runs as list_runs_use_case,
)
from services.dv_service.apps.waveform import Waveform, parse_vcd
from services.dv_service.domains.entities import ArtifactKind
from services.dv_service.interfaces.http.dependencies import (
    CurrentUserId,
    DvRunRepositoryDep,
    DvStorageDep,
    MaxBundleBytesDep,
    MaxUncompressedBytesDep,
    RunQueueDep,
    WaveformLimitsDep,
)
from services.dv_service.interfaces.http.schemas import (
    DeliverableResponse,
    DvPrepareRequest,
    DvPrepareResponse,
    DvRunCreate,
    DvRunResponse,
    DvTestResponse,
    WaveformResponse,
    WaveformSignalResponse,
)

router = APIRouter(prefix="/api/v1/dv", tags=["dv"])

_ERRORS: dict[type[Exception], tuple[int, str]] = {
    DvRunNotFound: (status.HTTP_404_NOT_FOUND, "Run not found"),
    DvRunNotCancellable: (
        status.HTTP_409_CONFLICT,
        "Run cannot be cancelled",
    ),
    DvRunNotPreparable: (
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
    DiscoveryFailed: (
        status.HTTP_409_CONFLICT,
        "No testcases discovered",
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
    DiscoveryFailed,
    RunNotPublishable,
}


@contextmanager
def _translate_errors() -> Iterator[None]:
    """Map DV use-case errors to HTTP responses."""
    try:
        yield
    except tuple(_ERRORS) as error:
        status_code, detail = _ERRORS[type(error)]
        if type(error) in _DETAILED_ERRORS:
            detail = str(error)
        raise HTTPException(status_code=status_code, detail=detail) from error


@router.post(
    "/runs", status_code=status.HTTP_201_CREATED, response_model=DvRunResponse
)
async def create_run(
    payload: DvRunCreate,
    repository: DvRunRepositoryDep,
    current_user_id: CurrentUserId,
) -> DvRunResponse:
    """Queue a DV run for an accepted handoff deliverable."""
    run = await create_run_use_case(
        repository,
        payload.project_id,
        payload.handoff_id,
        payload.deliverable_id,
        current_user_id,
    )
    return DvRunResponse.model_validate(run)


@router.get("/runs", response_model=list[DvRunResponse])
async def list_runs(
    project_id: UUID,
    repository: DvRunRepositoryDep,
    current_user_id: CurrentUserId,
) -> list[DvRunResponse]:
    """Return a project's DV runs newest-first."""
    runs = await list_runs_use_case(repository, project_id)
    return [DvRunResponse.model_validate(run) for run in runs]


@router.get("/runs/{run_id}", response_model=DvRunResponse)
async def get_run(
    run_id: UUID,
    repository: DvRunRepositoryDep,
    current_user_id: CurrentUserId,
) -> DvRunResponse:
    """Return one DV run, or 404."""
    with _translate_errors():
        run = await get_run_use_case(repository, run_id)
    return DvRunResponse.model_validate(run)


@router.post("/runs/{run_id}/cancel", response_model=DvRunResponse)
async def cancel_run(
    run_id: UUID,
    repository: DvRunRepositoryDep,
    current_user_id: CurrentUserId,
) -> DvRunResponse:
    """Cancel a queued DV run."""
    with _translate_errors():
        run = await cancel_run_use_case(repository, run_id)
    return DvRunResponse.model_validate(run)


@router.post("/runs/{run_id}/prepare", response_model=DvPrepareResponse)
async def prepare_run(
    run_id: UUID,
    payload: DvPrepareRequest,
    repository: DvRunRepositoryDep,
    storage: DvStorageDep,
    queue: RunQueueDep,
    max_bundle_bytes: MaxBundleBytesDep,
    max_uncompressed_bytes: MaxUncompressedBytesDep,
    current_user_id: CurrentUserId,
) -> DvPrepareResponse:
    """Fetch a run's deliverable bundle and record its testcases; idempotent."""
    with _translate_errors():
        run, tests, compile_inputs = await prepare_run_use_case(
            repository,
            storage,
            queue,
            run_id,
            payload.deliverable,
            max_bundle_bytes,
            max_uncompressed_bytes,
        )
    return DvPrepareResponse(
        run=DvRunResponse.model_validate(run),
        tests=[DvTestResponse.model_validate(test) for test in tests],
        compile_inputs=compile_inputs,
    )


@router.get("/runs/{run_id}/tests", response_model=list[DvTestResponse])
async def list_run_tests(
    run_id: UUID,
    repository: DvRunRepositoryDep,
    current_user_id: CurrentUserId,
) -> list[DvTestResponse]:
    """Return a run's discovered testcases with their outcomes."""
    with _translate_errors():
        await get_run_use_case(repository, run_id)
    tests = await repository.tests(run_id)
    return [DvTestResponse.model_validate(test) for test in tests]


@router.post(
    "/runs/{run_id}/publish",
    status_code=status.HTTP_201_CREATED,
    response_model=DeliverableResponse,
)
async def publish_run(
    run_id: UUID,
    repository: DvRunRepositoryDep,
    storage: DvStorageDep,
    max_bundle_bytes: MaxBundleBytesDep,
    max_uncompressed_bytes: MaxUncompressedBytesDep,
    current_user_id: CurrentUserId,
    response: Response,
) -> DeliverableResponse:
    """Publish a succeeded run's results as an immutable DV_RESULT deliverable."""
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


@router.get(
    "/runs/{run_id}/release", response_model=DeliverableResponse
)
async def get_run_release(
    run_id: UUID,
    repository: DvRunRepositoryDep,
    current_user_id: CurrentUserId,
) -> DeliverableResponse:
    """Return a run's published DV_RESULT envelope, or 409 when unpublished."""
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


def _read_blob(storage: DvStorage, object_key: str) -> bytes:
    """Read an artifact blob, closing the stream afterwards."""
    stream: BinaryIO = storage.open(object_key)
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


@router.get("/run-artifacts/{artifact_id}/download")
async def download_artifact(
    artifact_id: UUID,
    repository: DvRunRepositoryDep,
    storage: DvStorageDep,
    current_user_id: CurrentUserId,
) -> StreamingResponse:
    """Stream a DV run artifact as an attachment."""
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


@router.get(
    "/run-artifacts/{artifact_id}/waveform", response_model=WaveformResponse
)
async def get_artifact_waveform(
    artifact_id: UUID,
    repository: DvRunRepositoryDep,
    storage: DvStorageDep,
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
        data = await run_in_threadpool(_read_blob, storage, artifact.object_key)
        waveform = await run_in_threadpool(
            parse_vcd,
            data,
            max_signals=limits.max_signals,
            max_changes=limits.max_changes,
        )
    except InvalidWaveform as error:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Invalid waveform",
        ) from error
    return _waveform_response(waveform)
