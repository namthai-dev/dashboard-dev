from uuid import UUID, uuid4

from services.dv_service.apps.errors import DvRunNotCancellable, DvRunNotFound
from services.dv_service.apps.ports import DvRunRepository
from services.dv_service.domains.entities import DvRun


async def create_run(
    repository: DvRunRepository,
    project_id: UUID,
    handoff_id: UUID,
    deliverable_id: UUID,
    created_by_user_id: UUID,
) -> DvRun:
    """Create a queued DV run for an accepted handoff deliverable."""
    return await repository.add(
        uuid4(),
        project_id,
        handoff_id,
        deliverable_id,
        created_by_user_id,
    )


async def get_run(repository: DvRunRepository, run_id: UUID) -> DvRun:
    """Return one run or raise DvRunNotFound."""
    run = await repository.get(run_id)
    if run is None:
        raise DvRunNotFound
    return run


async def list_runs(repository: DvRunRepository, project_id: UUID) -> list[DvRun]:
    """Return a project's runs newest-first."""
    return await repository.list_for_project(project_id)


async def cancel_run(repository: DvRunRepository, run_id: UUID) -> DvRun:
    """Cancel a queued run, or raise when it already left the queue."""
    run = await get_run(repository, run_id)
    if not run.can_cancel:
        raise DvRunNotCancellable
    cancelled = await repository.cancel_queued(run_id)
    if cancelled is None:
        raise DvRunNotCancellable
    return cancelled
