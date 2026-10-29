from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from services.sta_service.domains.entities import ArtifactKind, RunStatus

Corner = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
]


class StaRunCreate(BaseModel):
    """Fields submitted when creating an STA run for an accepted deliverable."""

    project_id: UUID
    handoff_id: UUID
    deliverable_id: UUID
    netlist_artifact_id: UUID | None = None
    constraints_artifact_id: UUID | None = None
    corner: Corner


class StaRunResponse(BaseModel):
    """Public representation of an STA run."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    handoff_id: UUID
    deliverable_id: UUID
    netlist_artifact_id: UUID | None = None
    constraints_artifact_id: UUID | None = None
    corner: str
    status: RunStatus
    metrics: dict | None = Field(default=None)
    error_message: str | None
    version: int
    bundle_key: str | None
    bundle_sha256: str | None
    bundle_size_bytes: int | None
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime


class StaPrepareRequest(BaseModel):
    """The accepted DFT deliverable envelope the run analyzes."""

    deliverable: dict


class StaArtifactResponse(BaseModel):
    """Public representation of an artifact an STA run produced."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    run_id: UUID
    kind: ArtifactKind
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    created_at: datetime


class ReleaseBundleResponse(BaseModel):
    """Location and integrity data for a release's downloadable bundle."""

    object_key: str
    sha256: str
    size_bytes: int
    content_type: str


class DeliverableResponse(BaseModel):
    """The versioned deliverable envelope for a published STA run."""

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
