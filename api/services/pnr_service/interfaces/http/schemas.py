from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from services.pnr_service.domains.entities import RunStatus


class PnrRunCreate(BaseModel):
    """Fields submitted when creating a PnR run for an accepted deliverable."""

    project_id: UUID
    handoff_id: UUID
    deliverable_id: UUID


class PnrRunResponse(BaseModel):
    """Public representation of a PnR run."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    handoff_id: UUID
    deliverable_id: UUID
    status: RunStatus
    metrics: dict | None = Field(default=None)
    error_message: str | None
    version: int
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime
