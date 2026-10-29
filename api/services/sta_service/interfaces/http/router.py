from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from services.sta_service.apps.errors import (
    StaRunNotCancellable,
    StaRunNotFound,
)
from services.sta_service.apps.runs import (
    cancel_run as cancel_run_use_case,
)
from services.sta_service.apps.runs import (
    create_run as create_run_use_case,
)
from services.sta_service.apps.runs import (
    get_run as get_run_use_case,
)
from services.sta_service.apps.runs import (
    list_runs as list_runs_use_case,
)
from services.sta_service.interfaces.http.dependencies import (
    CurrentUserId,
    StaRunRepositoryDep,
)
from services.sta_service.interfaces.http.schemas import (
    StaRunCreate,
    StaRunResponse,
)

router = APIRouter(prefix="/api/v1/sta", tags=["sta"])

_ERRORS: dict[type[Exception], tuple[int, str]] = {
    StaRunNotFound: (status.HTTP_404_NOT_FOUND, "Run not found"),
    StaRunNotCancellable: (
        status.HTTP_409_CONFLICT,
        "Run cannot be cancelled",
    ),
}


@contextmanager
def _translate_errors() -> Iterator[None]:
    """Map STA use-case errors to HTTP responses."""
    try:
        yield
    except tuple(_ERRORS) as error:
        status_code, detail = _ERRORS[type(error)]
        raise HTTPException(status_code=status_code, detail=detail) from error


@router.post(
    "/runs", status_code=status.HTTP_201_CREATED, response_model=StaRunResponse
)
async def create_run(
    payload: StaRunCreate,
    repository: StaRunRepositoryDep,
    current_user_id: CurrentUserId,
) -> StaRunResponse:
    """Queue an STA run for an accepted DFT deliverable."""
    run = await create_run_use_case(
        repository,
        payload.project_id,
        payload.handoff_id,
        payload.deliverable_id,
        payload.netlist_artifact_id,
        payload.constraints_artifact_id,
        payload.corner,
        current_user_id,
    )
    return StaRunResponse.model_validate(run)


@router.get("/runs", response_model=list[StaRunResponse])
async def list_runs(
    project_id: UUID,
    repository: StaRunRepositoryDep,
    current_user_id: CurrentUserId,
) -> list[StaRunResponse]:
    """Return a project's STA runs newest-first."""
    runs = await list_runs_use_case(repository, project_id)
    return [StaRunResponse.model_validate(run) for run in runs]


@router.get("/runs/{run_id}", response_model=StaRunResponse)
async def get_run(
    run_id: UUID,
    repository: StaRunRepositoryDep,
    current_user_id: CurrentUserId,
) -> StaRunResponse:
    """Return one STA run, or 404."""
    with _translate_errors():
        run = await get_run_use_case(repository, run_id)
    return StaRunResponse.model_validate(run)


@router.post("/runs/{run_id}/cancel", response_model=StaRunResponse)
async def cancel_run(
    run_id: UUID,
    repository: StaRunRepositoryDep,
    current_user_id: CurrentUserId,
) -> StaRunResponse:
    """Cancel a queued STA run."""
    with _translate_errors():
        run = await cancel_run_use_case(repository, run_id)
    return StaRunResponse.model_validate(run)
