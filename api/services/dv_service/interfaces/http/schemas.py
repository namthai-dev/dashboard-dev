from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from services.dv_service.domains.entities import DvTestStatus, RunStatus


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
    bundle_key: str | None
    bundle_sha256: str | None
    bundle_size_bytes: int | None
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime


class DvTestResponse(BaseModel):
    """Public representation of a discovered testcase."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    run_id: UUID
    name: str
    top_module: str
    status: DvTestStatus
    exit_code: int | None
    log_artifact_id: UUID | None
    vcd_artifact_id: UUID | None
    created_at: datetime
    updated_at: datetime


class DvPrepareRequest(BaseModel):
    """The accepted deliverable envelope whose bundle the run should materialize."""

    deliverable: dict


class DvPrepareResponse(BaseModel):
    """A prepared run with its discovered tests and compile inputs."""

    run: DvRunResponse
    tests: list[DvTestResponse]
    compile_inputs: list[str]


class WaveformSignalResponse(BaseModel):
    """One VCD signal with its value changes."""

    id: str
    name: str
    scope: str
    width: int
    changes: list[tuple[int, str]]


class WaveformResponse(BaseModel):
    """Parsed VCD content bounded by the configured caps."""

    timescale: str
    end_time: int
    truncated: bool
    signals: list[WaveformSignalResponse]


class ReleaseBundleResponse(BaseModel):
    """Location and integrity data for a release's downloadable bundle."""

    object_key: str
    sha256: str
    size_bytes: int
    content_type: str


class DeliverableResponse(BaseModel):
    """The versioned deliverable envelope for a published DV run."""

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
