from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from fastapi import APIRouter, HTTPException, status

from services.dv_service.apps.errors import DvRunNotCancellable, DvRunNotFound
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
)
from services.dv_service.interfaces.http.schemas import (
    DvRunCreate,
    DvRunResponse,
)

router = APIRouter(prefix="/api/v1/dv", tags=["dv"])

_ERRORS: dict[type[Exception], tuple[int, str]] = {
    DvRunNotFound: (status.HTTP_404_NOT_FOUND, "Run not found"),
    DvRunNotCancellable: (
        status.HTTP_409_CONFLICT,
        "Run cannot be cancelled",
    ),
}


@contextmanager
def _translate_errors() -> Iterator[None]:
    """Map DV use-case errors to HTTP responses."""
    try:
        yield
    except tuple(_ERRORS) as error:
        status_code, detail = _ERRORS[type(error)]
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
