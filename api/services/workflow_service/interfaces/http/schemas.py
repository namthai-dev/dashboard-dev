from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from services.workflow_service.domains.handoff import (
    DeliverableKind,
    HandoffEventType,
    HandoffStatus,
)
from services.workflow_service.domains.stages import Stage

Comment = Annotated[str, StringConstraints(max_length=2000)]
RejectComment = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)
]


class HandoffCreate(BaseModel):
    """Fields submitted when creating a handoff."""

    deliverable_kind: DeliverableKind = DeliverableKind.RTL_REVISION
    deliverable_id: UUID | None = None
    revision_id: UUID | None = None
    """Deprecated alias for ``deliverable_id``; accepted for RTL handoffs only."""
    stage: Stage | None = None
    """Receiving stage in the project flow."""
    project_id: UUID | None = None
    receiver_user_id: UUID
    note: str | None = Field(default=None, max_length=2000)
    deliverable: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def _resolve_deliverable_id(self) -> "HandoffCreate":
        if self.deliverable_id is not None:
            return self
        if (
            self.deliverable_kind is not DeliverableKind.RTL_REVISION
            or self.revision_id is None
        ):
            raise ValueError("deliverable_id is required")
        self.deliverable_id = self.revision_id
        return self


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
    deliverable_kind: DeliverableKind
    deliverable_id: UUID
    stage: Stage | None
    revision_id: UUID | None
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


class HandoffDetailResponse(HandoffSummaryResponse):
    """A handoff with its full event history."""

    events: list[HandoffEventResponse]


class FlowStageInput(BaseModel):
    """One stage in a submitted flow configuration."""

    stage: str
    requires: list[str] = Field(default_factory=list)


class FlowUpdate(BaseModel):
    """The ordered stage list replacing a project's flow."""

    stages: list[FlowStageInput]


class FlowStageResponse(BaseModel):
    """One stage in a project's stored flow."""

    model_config = ConfigDict(from_attributes=True)

    stage: str
    requires: list[str]


class FlowResponse(BaseModel):
    """A project's flow configuration, stored or defaulted."""

    model_config = ConfigDict(from_attributes=True)

    project_id: UUID
    stages: list[FlowStageResponse]
    version: int
    created_at: datetime | None
    updated_at: datetime | None


class FlowStageStatusResponse(BaseModel):
    """One stage's derived status and the blockers holding it back."""

    stage: str
    status: str
    blockers: list[str]
    handoff_id: UUID | None


class FlowStatusResponse(BaseModel):
    """A project's per-stage flow status."""

    project_id: UUID
    version: int
    stages: list[FlowStageStatusResponse]


class SignoffApprovalCreate(BaseModel):
    """The tapeout approval envelope relayed from the signoff page."""

    project_id: UUID
    pnr_handoff_id: UUID
    checklist_id: UUID
    approved_by_user_id: UUID
    approved_at: datetime


class SignoffApprovalResponse(BaseModel):
    """A recorded tapeout approval."""

    model_config = ConfigDict(from_attributes=True)

    project_id: UUID
    pnr_handoff_id: UUID
    checklist_id: UUID
    approved_by_user_id: UUID
    approved_at: datetime
    recorded_at: datetime
