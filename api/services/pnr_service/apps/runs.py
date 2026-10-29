from uuid import UUID, uuid4

from services.pnr_service.apps.errors import (
    PnrRunNotCancellable,
    PnrRunNotFound,
)
from services.pnr_service.apps.ports import PnrRunRepository
from services.pnr_service.domains.entities import PnrRun


async def create_run(
    repository: PnrRunRepository,
    project_id: UUID,
    handoff_id: UUID,
    deliverable_id: UUID,
    created_by_user_id: UUID,
) -> PnrRun:
    """Create a queued PnR run for an accepted STA deliverable."""
    return await repository.add(
        uuid4(), project_id, handoff_id, deliverable_id, created_by_user_id
    )


async def get_run(repository: PnrRunRepository, run_id: UUID) -> PnrRun:
    """Return one run or raise PnrRunNotFound."""
    run = await repository.get(run_id)
    if run is None:
        raise PnrRunNotFound
    return run


async def list_runs(
    repository: PnrRunRepository, project_id: UUID
) -> list[PnrRun]:
    """Return a project's runs newest-first."""
    return await repository.list_for_project(project_id)


async def cancel_run(repository: PnrRunRepository, run_id: UUID) -> PnrRun:
    """Cancel a queued run, or raise when it already left the queue."""
    run = await get_run(repository, run_id)
    if not run.can_cancel:
        raise PnrRunNotCancellable
    cancelled = await repository.cancel_queued(run_id)
    if cancelled is None:
        raise PnrRunNotCancellable
    return cancelled
