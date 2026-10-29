from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from services.dft_service.domains.entities import RunStatus


class DftRunCreate(BaseModel):
    """Fields submitted when creating a DFT run for an accepted deliverable."""

    project_id: UUID
    handoff_id: UUID
    deliverable_id: UUID


class DftRunUpdate(BaseModel):
    """A status change, summary replacement, and/or failure message."""

    status: RunStatus | None = None
    summary: dict | None = None
    error_message: str | None = Field(default=None, max_length=4000)

    @model_validator(mode="after")
    def _require_a_change(self) -> "DftRunUpdate":
        if self.status is None and self.summary is None and self.error_message is None:
            raise ValueError("At least one field must be provided")
        return self


class DftRunResponse(BaseModel):
    """Public representation of a DFT run."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    handoff_id: UUID
    deliverable_id: UUID
    status: RunStatus
    summary: dict | None
    error_message: str | None
    version: int
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime


class DftArtifactResponse(BaseModel):
    """Public representation of a run's evidence artifact."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    run_id: UUID
    kind: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    uploaded_by_user_id: UUID
    created_at: datetime
