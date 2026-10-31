from datetime import UTC, datetime
from uuid import UUID

from services.workflow_service.apps.errors import (
    InvalidFlow,
    InvalidSignoffApproval,
    SignoffApprovalBlocked,
)
from services.workflow_service.apps.ports import (
    FlowRepository,
    HandoffRepository,
    SignoffApprovalRepository,
)
from services.workflow_service.domains.handoff import (
    DeliverableKind,
    HandoffStatus,
)
from services.workflow_service.domains.signoff import SignoffApproval
from services.workflow_service.domains.stages import (
    Flow,
    StageState,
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
    signoff_repository: SignoffApprovalRepository,
    project_id: UUID,
) -> tuple[Flow, list[StageState]]:
    """Return a project's flow and each stage's derived status."""
    flow = await get_flow(flow_repository, project_id)
    handoffs = await handoff_repository.list_for_project(project_id)
    approval = await signoff_repository.get(project_id)
    return flow, flow_status(
        flow.stages, handoffs, signoff_approved=approval is not None
    )


async def record_signoff_approval(
    handoff_repository: HandoffRepository,
    signoff_repository: SignoffApprovalRepository,
    project_id: UUID,
    payload_project_id: UUID,
    pnr_handoff_id: UUID,
    checklist_id: UUID,
    approved_by_user_id: UUID,
    approved_at: datetime,
) -> SignoffApproval:
    """Record a tapeout approval so SIGNOFF can complete the flow.

    The approval is relayed from the signoff page like a deliverable envelope.
    It is accepted only when it covers an accepted PnR handoff in this project.
    """
    if payload_project_id != project_id:
        raise InvalidSignoffApproval(
            ["project_id does not match the project in the path"]
        )

    handoffs = await handoff_repository.list_for_project(project_id)
    accepted_pnr = {
        handoff.id
        for handoff in handoffs
        if handoff.deliverable_kind is DeliverableKind.PNR_RESULT
        and handoff.status is HandoffStatus.ACCEPTED
    }
    if not accepted_pnr:
        raise SignoffApprovalBlocked(["project has no accepted PnR handoff"])
    if pnr_handoff_id not in accepted_pnr:
        raise SignoffApprovalBlocked(
            ["pnr_handoff_id is not an accepted PnR handoff for this project"]
        )

    approval = SignoffApproval(
        project_id=project_id,
        pnr_handoff_id=pnr_handoff_id,
        checklist_id=checklist_id,
        approved_by_user_id=approved_by_user_id,
        approved_at=approved_at,
        recorded_at=datetime.now(UTC),
    )
    return await signoff_repository.save(approval)
