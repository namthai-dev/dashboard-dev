from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class RunStatus(StrEnum):
    """Lifecycle state of an STA run."""

    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class ArtifactKind(StrEnum):
    """Kind of file an STA run produces."""

    LOG = "LOG"
    REPORT = "REPORT"
    SCRIPT = "SCRIPT"


@dataclass(frozen=True)
class StaRun:
    """A static timing run against one accepted DFT_RESULT deliverable."""

    id: UUID
    project_id: UUID
    handoff_id: UUID
    deliverable_id: UUID
    netlist_artifact_id: UUID | None
    constraints_artifact_id: UUID | None
    corner: str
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


@dataclass(frozen=True)
class StaRunArtifact:
    """A file an STA run uploaded."""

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
class StaRelease:
    """An immutable publication of an STA run's metrics and bundle."""

    id: UUID
    run_id: UUID
    evidence: dict
    bundle_object_key: str
    bundle_sha256: str
    bundle_size_bytes: int
    published_by_user_id: UUID
    published_at: datetime
