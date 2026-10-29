from datetime import UTC, datetime
from uuid import UUID, uuid4

from services.workflow_service.apps.errors import (
    HandoffNotFound,
    IncompleteDeliverable,
    InvalidDeliverable,
    InvalidHandoffTransition,
    SelfHandoff,
)
from services.workflow_service.apps.ports import HandoffRepository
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

_BOXES = ("inbox", "sent", "all")
_COMPLETENESS_ACTIONS = {HandoffAction.SUBMIT, HandoffAction.ACCEPT}


async def create_handoff(
    repository: HandoffRepository,
    deliverable_kind: DeliverableKind,
    deliverable_id: UUID,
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

    now = datetime.now(UTC)
    handoff = Handoff(
        id=uuid4(),
        deliverable_kind=deliverable_kind,
        deliverable_id=deliverable_id,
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
    updated = await repository.apply_transition(
        handoff_id, handoff.status, result, actor_id, datetime.now(UTC)
    )
    if updated is None:
        raise InvalidHandoffTransition
    return updated, await repository.events(handoff_id)


async def submit_handoff(
    repository: HandoffRepository,
    handoff_id: UUID,
    actor_id: UUID,
    comment: str | None = None,
) -> tuple[Handoff, list[HandoffEvent]]:
    """Submit a DRAFT handoff as its submitter."""
    return await _act(repository, handoff_id, actor_id, HandoffAction.SUBMIT, comment)


async def accept_handoff(
    repository: HandoffRepository,
    handoff_id: UUID,
    actor_id: UUID,
    comment: str | None = None,
) -> tuple[Handoff, list[HandoffEvent]]:
    """Accept a SUBMITTED handoff as its receiver."""
    return await _act(repository, handoff_id, actor_id, HandoffAction.ACCEPT, comment)


async def reject_handoff(
    repository: HandoffRepository,
    handoff_id: UUID,
    actor_id: UUID,
    comment: str | None = None,
) -> tuple[Handoff, list[HandoffEvent]]:
    """Reject a SUBMITTED handoff with a comment as its receiver."""
    return await _act(repository, handoff_id, actor_id, HandoffAction.REJECT, comment)


async def cancel_handoff(
    repository: HandoffRepository,
    handoff_id: UUID,
    actor_id: UUID,
    comment: str | None = None,
) -> tuple[Handoff, list[HandoffEvent]]:
    """Cancel a DRAFT or SUBMITTED handoff as its submitter."""
    return await _act(repository, handoff_id, actor_id, HandoffAction.CANCEL, comment)
