from datetime import UTC, datetime
from uuid import UUID, uuid4

from services.workflow_service.apps.errors import (
    HandoffGateBlocked,
    HandoffNotFound,
    IncompleteDeliverable,
    InvalidDeliverable,
    InvalidHandoffGate,
    InvalidHandoffTransition,
    SelfHandoff,
)
from services.workflow_service.apps.flow import get_flow
from services.workflow_service.apps.ports import FlowRepository, HandoffRepository
from services.workflow_service.domains.deliverable import envelope_problems
from services.workflow_service.domains.handoff import (
    DeliverableKind,
    Handoff,
    HandoffAction,
    HandoffEvent,
    HandoffEventType,
    HandoffStatus,
    plan_transition,
)
from services.workflow_service.domains.stages import Stage, gate_problems

_BOXES = ("inbox", "sent", "all")
_COMPLETENESS_ACTIONS = {HandoffAction.SUBMIT, HandoffAction.ACCEPT}


async def _gate_problems_for(
    flow_repository: FlowRepository,
    project_id: UUID | None,
    kind: DeliverableKind,
    stage: Stage | None,
    deliverable: dict,
) -> list[str]:
    """Return the flow-gate problems for a handoff, or an empty list."""
    if project_id is None:
        return ["project_id is required"]
    flow = await get_flow(flow_repository, project_id)
    return gate_problems(flow.stages, kind.value, stage, deliverable)


async def create_handoff(
    repository: HandoffRepository,
    flow_repository: FlowRepository,
    deliverable_kind: DeliverableKind,
    deliverable_id: UUID,
    stage: Stage | None,
    project_id: UUID | None,
    deliverable: dict,
    receiver_user_id: UUID,
    note: str | None,
    submitter_user_id: UUID,
) -> tuple[Handoff, list[HandoffEvent]]:
    """Create a DRAFT handoff and its CREATED event."""
    if receiver_user_id == submitter_user_id:
        raise SelfHandoff

    problems = envelope_problems(
        deliverable_kind, deliverable_id, project_id, deliverable
    )
    if problems:
        raise InvalidDeliverable(problems)

    gate = await _gate_problems_for(
        flow_repository, project_id, deliverable_kind, stage, deliverable
    )
    if gate:
        raise InvalidHandoffGate(gate)

    now = datetime.now(UTC)
    handoff = Handoff(
        id=uuid4(),
        deliverable_kind=deliverable_kind,
        deliverable_id=deliverable_id,
        stage=stage,
        project_id=project_id,
        deliverable=deliverable,
        submitter_user_id=submitter_user_id,
        receiver_user_id=receiver_user_id,
        status=HandoffStatus.DRAFT,
        note=note,
        version=1,
        created_at=now,
        updated_at=now,
        submitted_at=None,
        decided_at=None,
    )
    event = HandoffEvent(
        id=uuid4(),
        handoff_id=handoff.id,
        sequence=1,
        event_type=HandoffEventType.CREATED,
        from_status=None,
        to_status=HandoffStatus.DRAFT,
        actor_user_id=submitter_user_id,
        comment=None,
        created_at=now,
    )
    await repository.create(handoff, event)
    return handoff, [event]


def _require_party(handoff: Handoff | None, actor_id: UUID) -> Handoff:
    """Return the handoff when the actor is a party, otherwise raise 404."""
    if handoff is None or actor_id not in (
        handoff.submitter_user_id,
        handoff.receiver_user_id,
    ):
        raise HandoffNotFound
    return handoff


async def get_handoff(
    repository: HandoffRepository, handoff_id: UUID, actor_id: UUID
) -> tuple[Handoff, list[HandoffEvent]]:
    """Return a handoff and its events when the caller is a party."""
    handoff = _require_party(await repository.get(handoff_id), actor_id)
    return handoff, await repository.events(handoff_id)


async def list_handoffs(
    repository: HandoffRepository,
    user_id: UUID,
    box: str = "inbox",
    status: HandoffStatus | None = None,
    revision_id: UUID | None = None,
) -> list[Handoff]:
    """Return handoffs for a user's inbox, sent box, or all of them."""
    if box not in _BOXES:
        raise ValueError(f"Unknown box: {box}")
    return await repository.list_for(user_id, box, status, revision_id)


async def _act(
    repository: HandoffRepository,
    flow_repository: FlowRepository,
    handoff_id: UUID,
    actor_id: UUID,
    action: HandoffAction,
    comment: str | None,
) -> tuple[Handoff, list[HandoffEvent]]:
    """Apply a planned action and return the updated handoff with its events."""
    handoff = _require_party(await repository.get(handoff_id), actor_id)
    result = plan_transition(handoff, action, actor_id, comment)
    if action in _COMPLETENESS_ACTIONS:
        problems = envelope_problems(
            handoff.deliverable_kind,
            handoff.deliverable_id,
            handoff.project_id,
            handoff.deliverable,
        )
        if problems:
            raise IncompleteDeliverable(problems)
        gate = await _gate_problems_for(
            flow_repository,
            handoff.project_id,
            handoff.deliverable_kind,
            handoff.stage,
            handoff.deliverable,
        )
        if gate:
            raise HandoffGateBlocked(gate)
    updated = await repository.apply_transition(
        handoff_id, handoff.status, result, actor_id, datetime.now(UTC)
    )
    if updated is None:
        raise InvalidHandoffTransition
    return updated, await repository.events(handoff_id)


async def submit_handoff(
    repository: HandoffRepository,
    flow_repository: FlowRepository,
    handoff_id: UUID,
    actor_id: UUID,
    comment: str | None = None,
) -> tuple[Handoff, list[HandoffEvent]]:
    """Submit a DRAFT handoff as its submitter."""
    return await _act(
        repository, flow_repository, handoff_id, actor_id, HandoffAction.SUBMIT, comment
    )


async def accept_handoff(
    repository: HandoffRepository,
    flow_repository: FlowRepository,
    handoff_id: UUID,
    actor_id: UUID,
    comment: str | None = None,
) -> tuple[Handoff, list[HandoffEvent]]:
    """Accept a SUBMITTED handoff as its receiver."""
    return await _act(
        repository, flow_repository, handoff_id, actor_id, HandoffAction.ACCEPT, comment
    )


async def reject_handoff(
    repository: HandoffRepository,
    flow_repository: FlowRepository,
    handoff_id: UUID,
    actor_id: UUID,
    comment: str | None = None,
) -> tuple[Handoff, list[HandoffEvent]]:
    """Reject a SUBMITTED handoff with a comment as its receiver."""
    return await _act(
        repository, flow_repository, handoff_id, actor_id, HandoffAction.REJECT, comment
    )


async def cancel_handoff(
    repository: HandoffRepository,
    flow_repository: FlowRepository,
    handoff_id: UUID,
    actor_id: UUID,
    comment: str | None = None,
) -> tuple[Handoff, list[HandoffEvent]]:
    """Cancel a DRAFT or SUBMITTED handoff as its submitter."""
    return await _act(
        repository, flow_repository, handoff_id, actor_id, HandoffAction.CANCEL, comment
    )
