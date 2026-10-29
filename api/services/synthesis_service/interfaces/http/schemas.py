from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from services.synthesis_service.domains.entities import RunStatus

TopModule = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]


class SynthesisRunCreate(BaseModel):
    """Fields submitted when creating a synthesis run for an accepted deliverable."""

    project_id: UUID
    handoff_id: UUID
    deliverable_id: UUID
    top_module: TopModule


class SynthesisRunResponse(BaseModel):
    """Public representation of a synthesis run."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    handoff_id: UUID
    deliverable_id: UUID
    top_module: str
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


class SynthesisPrepareRequest(BaseModel):
    """The accepted DV deliverable envelope to synthesize."""

    deliverable: dict


class SynthesisPrepareResponse(BaseModel):
    """A prepared run that has been queued for execution."""

    run: SynthesisRunResponse
