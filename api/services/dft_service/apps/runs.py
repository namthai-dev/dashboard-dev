from uuid import UUID, uuid4

from services.dft_service.apps.errors import (
    DftRunNotCancellable,
    DftRunNotFound,
    DftRunVersionConflict,
    InvalidDftTransition,
)
from services.dft_service.apps.ports import DftRepository
from services.dft_service.domains.entities import (
    TRANSITIONS,
    DftRun,
    RunStatus,
)


async def create_run(
    repository: DftRepository,
    project_id: UUID,
    handoff_id: UUID,
    deliverable_id: UUID,
    created_by_user_id: UUID,
) -> DftRun:
    """Create a DRAFT DFT run for an accepted synthesis deliverable."""
    return await repository.add(
        uuid4(), project_id, handoff_id, deliverable_id, created_by_user_id
    )


async def get_run(repository: DftRepository, run_id: UUID) -> DftRun:
    """Return one run or raise DftRunNotFound."""
    run = await repository.get(run_id)
    if run is None:
        raise DftRunNotFound
    return run


async def list_runs(
    repository: DftRepository, project_id: UUID
) -> list[DftRun]:
    """Return a project's runs newest-first."""
    return await repository.list_for_project(project_id)


async def update_run(
    repository: DftRepository,
    run_id: UUID,
    status: RunStatus | None,
    summary: dict | None,
    error_message: str | None,
) -> DftRun:
    """Apply a status change and/or summary replacement to a run."""
    run = await get_run(repository, run_id)
    if not run.can_edit:
        raise InvalidDftTransition
    if (
        status is not None
        and status is not run.status
        and status not in TRANSITIONS.get(run.status, frozenset())
    ):
        raise InvalidDftTransition

    updated = await repository.apply_update(
        run_id, run.version, status, summary, error_message
    )
    if updated is None:
        raise DftRunVersionConflict
    return updated


async def cancel_run(repository: DftRepository, run_id: UUID) -> DftRun:
    """Cancel a draft or running run."""
    run = await get_run(repository, run_id)
    if not run.can_cancel:
        raise DftRunNotCancellable
    updated = await repository.apply_update(
        run_id, run.version, RunStatus.CANCELLED, None, None
    )
    if updated is None:
        raise DftRunVersionConflict
    return updated
