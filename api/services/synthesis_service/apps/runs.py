from uuid import UUID, uuid4

from services.synthesis_service.apps.errors import (
    SynthesisRunNotCancellable,
    SynthesisRunNotFound,
)
from services.synthesis_service.apps.ports import SynthesisRunRepository
from services.synthesis_service.domains.entities import SynthesisRun


async def create_run(
    repository: SynthesisRunRepository,
    project_id: UUID,
    handoff_id: UUID,
    deliverable_id: UUID,
    top_module: str,
    created_by_user_id: UUID,
) -> SynthesisRun:
    """Create a queued synthesis run for an accepted DV deliverable."""
    return await repository.add(
        uuid4(),
        project_id,
        handoff_id,
        deliverable_id,
        top_module,
        created_by_user_id,
    )


async def get_run(
    repository: SynthesisRunRepository, run_id: UUID
) -> SynthesisRun:
    """Return one run or raise SynthesisRunNotFound."""
    run = await repository.get(run_id)
    if run is None:
        raise SynthesisRunNotFound
    return run


async def list_runs(
    repository: SynthesisRunRepository, project_id: UUID
) -> list[SynthesisRun]:
    """Return a project's runs newest-first."""
    return await repository.list_for_project(project_id)


async def cancel_run(
    repository: SynthesisRunRepository, run_id: UUID
) -> SynthesisRun:
    """Cancel a queued run, or raise when it already left the queue."""
    run = await get_run(repository, run_id)
    if not run.can_cancel:
        raise SynthesisRunNotCancellable
    cancelled = await repository.cancel_queued(run_id)
    if cancelled is None:
        raise SynthesisRunNotCancellable
    return cancelled
