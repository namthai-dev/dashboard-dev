from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from services.signoff_service.domains.entities import ChecklistStatus, ItemState


class ItemPatch(BaseModel):
    """A new state, evidence, and comment for one checklist item."""

    state: ItemState
    evidence: dict | None = None
    comment: str | None = None


class ApproveRequest(BaseModel):
    """The accepted PnR_RESULT envelope gating tapeout."""

    deliverable: dict


class ItemResponse(BaseModel):
    """Public representation of one signoff item."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    checklist_id: UUID
    key: str
    label: str
    state: ItemState
    evidence: dict | None
    comment: str | None
    updated_by_user_id: UUID
    updated_at: datetime


class ChecklistResponse(BaseModel):
    """A project's signoff checklist with its items."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    status: ChecklistStatus
    evidence: dict | None
    version: int
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime
    items: list[ItemResponse]
