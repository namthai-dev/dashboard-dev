from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from services.workflow_service.apps.errors import (
    CommentRequired,
    HandoffActorNotAllowed,
    InvalidHandoffTransition,
)
from services.workflow_service.domains.handoff import (
    DeliverableKind,
    Handoff,
    HandoffAction,
    HandoffEventType,
    HandoffStatus,
    plan_transition,
)

HANDOFF_ID = UUID("00000000-0000-0000-0000-000000000001")
REVISION_ID = UUID("00000000-0000-0000-0000-000000000002")
SUBMITTER_ID = UUID("00000000-0000-0000-0000-000000000003")
RECEIVER_ID = UUID("00000000-0000-0000-0000-000000000004")


def make_handoff(status: HandoffStatus) -> Handoff:
    now = datetime(2026, 1, 1, tzinfo=UTC)
    return Handoff(
        id=HANDOFF_ID,
        deliverable_kind=DeliverableKind.RTL_REVISION,
        deliverable_id=REVISION_ID,
        stage=None,
        project_id=uuid4(),
        deliverable={},
        submitter_user_id=SUBMITTER_ID,
        receiver_user_id=RECEIVER_ID,
        status=status,
        note=None,
        version=1,
        created_at=now,
        updated_at=now,
        submitted_at=None,
        decided_at=None,
    )


def actor_id(handoff: Handoff, actor: str) -> UUID:
    return handoff.submitter_user_id if actor == "submitter" else handoff.receiver_user_id


@pytest.mark.parametrize(
    ("status", "action", "actor", "expected"),
    [
        (HandoffStatus.DRAFT, HandoffAction.SUBMIT, "submitter", HandoffStatus.SUBMITTED),
        (HandoffStatus.SUBMITTED, HandoffAction.ACCEPT, "receiver", HandoffStatus.ACCEPTED),
        (HandoffStatus.SUBMITTED, HandoffAction.REJECT, "receiver", HandoffStatus.REJECTED),
        (HandoffStatus.DRAFT, HandoffAction.CANCEL, "submitter", HandoffStatus.CANCELLED),
        (HandoffStatus.SUBMITTED, HandoffAction.CANCEL, "submitter", HandoffStatus.CANCELLED),
    ],
)
def test_legal_transitions(status, action, actor, expected) -> None:
    handoff = make_handoff(status)
    result = plan_transition(handoff, action, actor_id(handoff, actor), "ok")
    assert result.to_status is expected
    assert result.from_status is status


def test_transition_result_flags() -> None:
    handoff = make_handoff(HandoffStatus.DRAFT)
    submitted = plan_transition(handoff, HandoffAction.SUBMIT, handoff.submitter_user_id, None)
    assert submitted.event_type is HandoffEventType.SUBMITTED
    assert submitted.submitted is True
    assert submitted.decided is False

    accepted = plan_transition(
        make_handoff(HandoffStatus.SUBMITTED), HandoffAction.ACCEPT, RECEIVER_ID, None
    )
    assert accepted.event_type is HandoffEventType.ACCEPTED
    assert accepted.submitted is False
    assert accepted.decided is True


def test_terminal_states_reject_every_action() -> None:
    for status in (HandoffStatus.ACCEPTED, HandoffStatus.REJECTED, HandoffStatus.CANCELLED):
        with pytest.raises(InvalidHandoffTransition):
            plan_transition(make_handoff(status), HandoffAction.ACCEPT, uuid4(), None)


def test_wrong_actor_is_forbidden() -> None:
    handoff = make_handoff(HandoffStatus.SUBMITTED)
    with pytest.raises(HandoffActorNotAllowed):
        plan_transition(handoff, HandoffAction.SUBMIT, handoff.receiver_user_id, None)
    with pytest.raises(HandoffActorNotAllowed):
        plan_transition(handoff, HandoffAction.ACCEPT, handoff.submitter_user_id, None)


def test_reject_requires_a_comment() -> None:
    handoff = make_handoff(HandoffStatus.SUBMITTED)
    with pytest.raises(CommentRequired):
        plan_transition(handoff, HandoffAction.REJECT, handoff.receiver_user_id, "   ")


def test_gate_rejects_an_unpublished_deliverable() -> None:
    from services.workflow_service.domains.stages import (
        Stage,
        default_stages,
        gate_problems,
    )

    problems = gate_problems(
        default_stages(),
        "DV_RESULT",
        Stage.SYNTHESIS,
        {"evidence": {"tests": [{"name": "counter_tb", "status": "PASS"}]}},
    )

    assert problems == ["deliverable is not published"]


def test_gate_rejects_missing_evidence_sections() -> None:
    from services.workflow_service.domains.stages import (
        Stage,
        default_stages,
        gate_problems,
    )

    problems = gate_problems(
        default_stages(),
        "DV_RESULT",
        Stage.SYNTHESIS,
        {"evidence": {"policy": {"required_test_status": "PASS"}}},
    )

    assert "DV evidence is missing run" in problems
    assert "DV evidence is missing counts" in problems
