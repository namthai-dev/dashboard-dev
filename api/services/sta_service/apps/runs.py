from uuid import UUID, uuid4

from services.sta_service.apps.errors import (
    StaRunNotCancellable,
    StaRunNotFound,
)
from services.sta_service.apps.ports import StaRunRepository
from services.sta_service.domains.entities import StaRun


async def create_run(
    repository: StaRunRepository,
    project_id: UUID,
    handoff_id: UUID,
    deliverable_id: UUID,
    netlist_artifact_id: UUID | None,
    constraints_artifact_id: UUID | None,
    corner: str,
    created_by_user_id: UUID,
) -> StaRun:
    """Create a queued STA run for an accepted DFT deliverable."""
    return await repository.add(
        uuid4(),
        project_id,
        handoff_id,
        deliverable_id,
        netlist_artifact_id,
        constraints_artifact_id,
        corner,
        created_by_user_id,
    )


async def get_run(repository: StaRunRepository, run_id: UUID) -> StaRun:
    """Return one run or raise StaRunNotFound."""
    run = await repository.get(run_id)
    if run is None:
        raise StaRunNotFound
    return run


async def list_runs(
    repository: StaRunRepository, project_id: UUID
) -> list[StaRun]:
    """Return a project's runs newest-first."""
    return await repository.list_for_project(project_id)


async def cancel_run(repository: StaRunRepository, run_id: UUID) -> StaRun:
    """Cancel a queued run, or raise when it already left the queue."""
    run = await get_run(repository, run_id)
    if not run.can_cancel:
        raise StaRunNotCancellable
    cancelled = await repository.cancel_queued(run_id)
    if cancelled is None:
        raise StaRunNotCancellable
    return cancelled
