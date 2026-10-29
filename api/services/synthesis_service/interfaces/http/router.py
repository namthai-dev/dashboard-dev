from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from services.synthesis_service.apps.errors import (
    BundleIntegrityError,
    DeliverableRejected,
    QueueUnavailable,
    SynthesisRunNotCancellable,
    SynthesisRunNotFound,
    SynthesisRunNotPreparable,
)
from services.synthesis_service.apps.prepare import (
    prepare_run as prepare_run_use_case,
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
    RunQueueDep,
    SynthesisRunRepositoryDep,
)
from services.synthesis_service.interfaces.http.schemas import (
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
}


@contextmanager
def _translate_errors() -> Iterator[None]:
    """Map synthesis use-case errors to HTTP responses."""
    try:
        yield
    except tuple(_ERRORS) as error:
        status_code, detail = _ERRORS[type(error)]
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
