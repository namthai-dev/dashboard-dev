from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from services.dv_service.domains.entities import RunStatus


class DvRunCreate(BaseModel):
    """Fields submitted when creating a DV run for an accepted deliverable."""

    project_id: UUID
    handoff_id: UUID
    deliverable_id: UUID


class DvRunResponse(BaseModel):
    """Public representation of a DV run."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    handoff_id: UUID
    deliverable_id: UUID
    status: RunStatus
    error_message: str | None
    version: int
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime
