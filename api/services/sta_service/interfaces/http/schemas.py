from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from services.sta_service.domains.entities import RunStatus

Corner = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
]


class StaRunCreate(BaseModel):
    """Fields submitted when creating an STA run for an accepted deliverable."""

    project_id: UUID
    handoff_id: UUID
    deliverable_id: UUID
    netlist_artifact_id: UUID
    constraints_artifact_id: UUID
    corner: Corner


class StaRunResponse(BaseModel):
    """Public representation of an STA run."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    handoff_id: UUID
    deliverable_id: UUID
    netlist_artifact_id: UUID
    constraints_artifact_id: UUID
    corner: str
    status: RunStatus
    metrics: dict | None = Field(default=None)
    error_message: str | None
    version: int
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime
