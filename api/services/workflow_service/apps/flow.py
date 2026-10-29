from uuid import UUID

from services.workflow_service.apps.errors import InvalidFlow
from services.workflow_service.apps.ports import FlowRepository, HandoffRepository
from services.workflow_service.domains.stages import (
    Flow,
    Stage,
    StageStatus,
    default_stages,
    flow_status,
    parse_stages,
    stage_entries,
    validate_stages,
)


async def get_flow(repository: FlowRepository, project_id: UUID) -> Flow:
    """Return a project's flow, falling back to the default linear flow."""
    flow = await repository.get(project_id)
    if flow is not None:
        return flow
    return Flow(
        project_id=project_id,
        stages=default_stages(),
        version=0,
        created_at=None,
        updated_at=None,
    )


async def set_flow(
    repository: FlowRepository, project_id: UUID, entries: list
) -> Flow:
    """Validate and store a project's flow configuration."""
    problems = validate_stages(entries)
    if problems:
        raise InvalidFlow(problems)
    return await repository.upsert(project_id, stage_entries(parse_stages(entries)))


async def get_flow_status(
    flow_repository: FlowRepository,
    handoff_repository: HandoffRepository,
    project_id: UUID,
) -> tuple[Flow, list[tuple[Stage, StageStatus, list[str]]]]:
    """Return a project's flow and each stage's derived status."""
    flow = await get_flow(flow_repository, project_id)
    handoffs = await handoff_repository.list_for_project(project_id)
    return flow, flow_status(flow.stages, handoffs)
