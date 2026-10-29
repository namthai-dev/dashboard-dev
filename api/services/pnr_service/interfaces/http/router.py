from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from services.pnr_service.apps.errors import (
    PnrRunNotCancellable,
    PnrRunNotFound,
)
from services.pnr_service.apps.runs import (
    cancel_run as cancel_run_use_case,
)
from services.pnr_service.apps.runs import (
    create_run as create_run_use_case,
)
from services.pnr_service.apps.runs import (
    get_run as get_run_use_case,
)
from services.pnr_service.apps.runs import (
    list_runs as list_runs_use_case,
)
from services.pnr_service.interfaces.http.dependencies import (
    CurrentUserId,
    PnrRunRepositoryDep,
)
from services.pnr_service.interfaces.http.schemas import (
    PnrRunCreate,
    PnrRunResponse,
)

router = APIRouter(prefix="/api/v1/pnr", tags=["pnr"])

_ERRORS: dict[type[Exception], tuple[int, str]] = {
    PnrRunNotFound: (status.HTTP_404_NOT_FOUND, "Run not found"),
    PnrRunNotCancellable: (
        status.HTTP_409_CONFLICT,
        "Run cannot be cancelled",
    ),
}


@contextmanager
def _translate_errors() -> Iterator[None]:
    """Map PnR use-case errors to HTTP responses."""
    try:
        yield
    except tuple(_ERRORS) as error:
        status_code, detail = _ERRORS[type(error)]
        raise HTTPException(status_code=status_code, detail=detail) from error


@router.post(
    "/runs", status_code=status.HTTP_201_CREATED, response_model=PnrRunResponse
)
async def create_run(
    payload: PnrRunCreate,
    repository: PnrRunRepositoryDep,
    current_user_id: CurrentUserId,
) -> PnrRunResponse:
    """Queue a PnR run for an accepted STA deliverable."""
    run = await create_run_use_case(
        repository,
        payload.project_id,
        payload.handoff_id,
        payload.deliverable_id,
        current_user_id,
    )
    return PnrRunResponse.model_validate(run)


@router.get("/runs", response_model=list[PnrRunResponse])
async def list_runs(
    project_id: UUID,
    repository: PnrRunRepositoryDep,
    current_user_id: CurrentUserId,
) -> list[PnrRunResponse]:
    """Return a project's PnR runs newest-first."""
    runs = await list_runs_use_case(repository, project_id)
    return [PnrRunResponse.model_validate(run) for run in runs]


@router.get("/runs/{run_id}", response_model=PnrRunResponse)
async def get_run(
    run_id: UUID,
    repository: PnrRunRepositoryDep,
    current_user_id: CurrentUserId,
) -> PnrRunResponse:
    """Return one PnR run, or 404."""
    with _translate_errors():
        run = await get_run_use_case(repository, run_id)
    return PnrRunResponse.model_validate(run)


@router.post("/runs/{run_id}/cancel", response_model=PnrRunResponse)
async def cancel_run(
    run_id: UUID,
    repository: PnrRunRepositoryDep,
    current_user_id: CurrentUserId,
) -> PnrRunResponse:
    """Cancel a queued PnR run."""
    with _translate_errors():
        run = await cancel_run_use_case(repository, run_id)
    return PnrRunResponse.model_validate(run)
