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
    bundle_key: str | None
    bundle_sha256: str | None
    bundle_size_bytes: int | None
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime


class DftPrepareRequest(BaseModel):
    """The accepted synthesis deliverable envelope to carry forward."""

    deliverable: dict


class ReleaseBundleResponse(BaseModel):
    """Location and integrity data for a release's downloadable bundle."""

    object_key: str
    sha256: str
    size_bytes: int
    content_type: str


class DeliverableResponse(BaseModel):
    """The versioned deliverable envelope for a published DFT run."""

    contract_version: int
    deliverable_kind: str
    deliverable_id: UUID
    project_id: UUID
    produced_by_stage: str
    produced_by_service: str
    source_revision_id: UUID
    evidence: dict
    bundle: ReleaseBundleResponse
    created_by_user_id: UUID
    created_at: datetime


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
