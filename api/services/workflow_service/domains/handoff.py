from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID

from services.workflow_service.domains.errors import (
    CommentRequired,
    HandoffActorNotAllowed,
    InvalidHandoffTransition,
)
from services.workflow_service.domains.stages import Stage


class HandoffStatus(StrEnum):
    """Lifecycle state of a handoff."""

    DRAFT = "DRAFT"
    SUBMITTED = "SUBMITTED"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


class HandoffAction(StrEnum):
    """An action a party can take on a handoff."""

    SUBMIT = "SUBMIT"
    ACCEPT = "ACCEPT"
    REJECT = "REJECT"
    CANCEL = "CANCEL"


class HandoffEventType(StrEnum):
    """Kinds of events recorded in a handoff's history."""

    CREATED = "CREATED"
    SUBMITTED = "SUBMITTED"
    ACCEPTED = "ACCEPTED"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"


class DeliverableKind(StrEnum):
    """Which producer model a handoff's deliverable comes from."""

    RTL_REVISION = "RTL_REVISION"
    HDL_REVISION = "HDL_REVISION"
    DV_RESULT = "DV_RESULT"
    SYNTHESIS_RESULT = "SYNTHESIS_RESULT"
    DFT_RESULT = "DFT_RESULT"
    STA_RESULT = "STA_RESULT"
    PNR_RESULT = "PNR_RESULT"


@dataclass(frozen=True)
class Handoff:
    """A deliverable sent from one user to another for acceptance."""

    id: UUID
    deliverable_kind: DeliverableKind
    deliverable_id: UUID
    stage: Stage | None
    project_id: UUID | None
    deliverable: dict
    submitter_user_id: UUID
    receiver_user_id: UUID
    status: HandoffStatus
    note: str | None
    version: int
    created_at: datetime
    updated_at: datetime
    submitted_at: datetime | None
    decided_at: datetime | None

    @property
    def revision_id(self) -> UUID | None:
        """The legacy RTL revision id, mirrored for RTL handoffs only."""
        if self.deliverable_kind == DeliverableKind.RTL_REVISION:
            return self.deliverable_id
        return None


@dataclass(frozen=True)
class HandoffEvent:
    """One entry in a handoff's audit trail."""

    id: UUID
    handoff_id: UUID
    sequence: int
    event_type: HandoffEventType
    from_status: HandoffStatus | None
    to_status: HandoffStatus
    actor_user_id: UUID
    comment: str | None
    created_at: datetime


@dataclass(frozen=True)
class TransitionResult:
    """The validated outcome of an action, before it is persisted."""

    from_status: HandoffStatus
    to_status: HandoffStatus
    event_type: HandoffEventType
    comment: str | None
    submitted: bool
    decided: bool


TRANSITIONS: dict[tuple[HandoffStatus, HandoffAction], HandoffStatus] = {
    (HandoffStatus.DRAFT, HandoffAction.SUBMIT): HandoffStatus.SUBMITTED,
    (HandoffStatus.SUBMITTED, HandoffAction.ACCEPT): HandoffStatus.ACCEPTED,
    (HandoffStatus.SUBMITTED, HandoffAction.REJECT): HandoffStatus.REJECTED,
    (HandoffStatus.DRAFT, HandoffAction.CANCEL): HandoffStatus.CANCELLED,
    (HandoffStatus.SUBMITTED, HandoffAction.CANCEL): HandoffStatus.CANCELLED,
}

EVENT_TYPES: dict[HandoffAction, HandoffEventType] = {
    HandoffAction.SUBMIT: HandoffEventType.SUBMITTED,
    HandoffAction.ACCEPT: HandoffEventType.ACCEPTED,
    HandoffAction.REJECT: HandoffEventType.REJECTED,
    HandoffAction.CANCEL: HandoffEventType.CANCELLED,
}

_SUBMITTER_ACTIONS = {HandoffAction.SUBMIT, HandoffAction.CANCEL}
_RECEIVER_ACTIONS = {HandoffAction.ACCEPT, HandoffAction.REJECT}
_DECIDING_ACTIONS = {HandoffAction.ACCEPT, HandoffAction.REJECT, HandoffAction.CANCEL}


def plan_transition(
    handoff: Handoff,
    action: HandoffAction,
    actor_id: UUID,
    comment: str | None,
) -> TransitionResult:
    """Validate an action and describe the resulting transition.

    Actor rules are checked before transition legality. A non-party is left for the
    use-case layer to reject, so the domain only guards parties with the wrong role.
    """
    if action in _SUBMITTER_ACTIONS and actor_id == handoff.receiver_user_id:
        raise HandoffActorNotAllowed
    if action in _RECEIVER_ACTIONS and actor_id == handoff.submitter_user_id:
        raise HandoffActorNotAllowed

    to_status = TRANSITIONS.get((handoff.status, action))
    if to_status is None:
        raise InvalidHandoffTransition

    if action is HandoffAction.REJECT and not (comment and comment.strip()):
        raise CommentRequired

    return TransitionResult(
        from_status=handoff.status,
        to_status=to_status,
        event_type=EVENT_TYPES[action],
        comment=comment,
        submitted=action is HandoffAction.SUBMIT,
        decided=action in _DECIDING_ACTIONS,
    )
