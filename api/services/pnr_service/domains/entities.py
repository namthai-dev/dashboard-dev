from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class RunStatus(StrEnum):
    """Lifecycle state of a PnR run."""

    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


@dataclass(frozen=True)
class PnrRun:
    """A place-and-route run against one accepted STA_RESULT deliverable."""

    id: UUID
    project_id: UUID
    handoff_id: UUID
    deliverable_id: UUID
    inputs: dict | None
    status: RunStatus
    metrics: dict | None
    error_message: str | None
    version: int
    bundle_key: str | None
    bundle_sha256: str | None
    bundle_size_bytes: int | None
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime

    @property
    def can_cancel(self) -> bool:
        """Only a queued run can be cancelled; terminal states are immutable."""
        return self.status is RunStatus.QUEUED

    @property
    def can_prepare(self) -> bool:
        """Only a queued run can take on a deliverable bundle."""
        return self.status is RunStatus.QUEUED


class ArtifactKind(StrEnum):
    """Kind of file a PnR run produces."""

    DEF = "DEF"
    GDS = "GDS"
    LOG = "LOG"
    REPORT = "REPORT"
    DRC = "DRC"
    SCRIPT = "SCRIPT"


@dataclass(frozen=True)
class PnrRunArtifact:
    """A file a PnR run uploaded."""

    id: UUID
    run_id: UUID
    kind: ArtifactKind
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    object_key: str
    created_at: datetime


@dataclass(frozen=True)
class PnrRelease:
    """An immutable publication of a PnR run's results and bundle."""

    id: UUID
    run_id: UUID
    evidence: dict
    bundle_object_key: str
    bundle_sha256: str
    bundle_size_bytes: int
    published_by_user_id: UUID
    published_at: datetime
