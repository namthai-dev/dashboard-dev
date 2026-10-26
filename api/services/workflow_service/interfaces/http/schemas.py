from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from services.workflow_service.domains.handoff import (
    HandoffEventType,
    HandoffStatus,
)

Comment = Annotated[str, StringConstraints(max_length=2000)]
RejectComment = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
]


class HandoffCreate(BaseModel):
    """Fields submitted when creating a handoff."""

    revision_id: UUID
    receiver_user_id: UUID
    note: str | None = Field(default=None, max_length=2000)


class HandoffActionRequest(BaseModel):
    """Optional comment accompanying submit, accept, or cancel."""

    comment: Comment | None = None


class HandoffRejectRequest(BaseModel):
    """Reject requires a non-blank comment."""

    comment: RejectComment


class HandoffEventResponse(BaseModel):
    """One entry in a handoff's audit trail."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    handoff_id: UUID
    sequence: int
    event_type: HandoffEventType
    from_status: HandoffStatus | None
    to_status: HandoffStatus
    actor_user_id: UUID
    comment: str | None
    created_at: datetime


class HandoffSummaryResponse(BaseModel):
    """Handoff context returned in lists."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    revision_id: UUID
    submitter_user_id: UUID
    receiver_user_id: UUID
    status: HandoffStatus
    note: str | None
    version: int
    created_at: datetime
    updated_at: datetime
    submitted_at: datetime | None
    decided_at: datetime | None


class HandoffDetailResponse(HandoffSummaryResponse):
    """A handoff with its full event history."""

    events: list[HandoffEventResponse]
