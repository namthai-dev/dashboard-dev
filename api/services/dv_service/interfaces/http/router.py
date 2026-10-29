from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from services.dv_service.apps.errors import (
    BundleIntegrityError,
    DeliverableRejected,
    DiscoveryFailed,
    DvRunNotCancellable,
    DvRunNotFound,
    DvRunNotPreparable,
    QueueUnavailable,
)
from services.dv_service.apps.prepare import (
    prepare_run as prepare_run_use_case,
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
from services.dv_service.interfaces.http.dependencies import (
    CurrentUserId,
    DvRunRepositoryDep,
    DvStorageDep,
    MaxBundleBytesDep,
    MaxUncompressedBytesDep,
    RunQueueDep,
)
from services.dv_service.interfaces.http.schemas import (
    DvPrepareRequest,
    DvPrepareResponse,
    DvRunCreate,
    DvRunResponse,
    DvTestResponse,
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
}


_DETAILED_ERRORS = {BundleIntegrityError, DiscoveryFailed}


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
