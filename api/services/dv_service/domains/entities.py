from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class RunStatus(StrEnum):
    """Lifecycle state of a DV run."""

    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class DvTestStatus(StrEnum):
    """Outcome of one discovered testcase."""

    PENDING = "PENDING"
    PASS = "PASS"
    FAIL = "FAIL"


class ArtifactKind(StrEnum):
    """Kind of file a DV run produces."""

    LOG = "LOG"
    VCD = "VCD"


@dataclass(frozen=True)
class DvRun:
    """A design-verification run against one accepted upstream deliverable."""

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

    @property
    def can_cancel(self) -> bool:
        """Only a queued run can be cancelled; terminal states are immutable."""
        return self.status is RunStatus.QUEUED

    @property
    def can_prepare(self) -> bool:
        """Only a queued run can take on a deliverable bundle."""
        return self.status is RunStatus.QUEUED


@dataclass(frozen=True)
class DvTest:
    """One testcase discovered in a run's deliverable bundle."""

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


@dataclass(frozen=True)
class DvRunArtifact:
    """A file a DV run uploaded for one of its testcases."""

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
class DvRelease:
    """An immutable publication of a DV run's results and bundle."""

    id: UUID
    run_id: UUID
    evidence: dict
    bundle_object_key: str
    bundle_sha256: str
    bundle_size_bytes: int
    published_by_user_id: UUID
    published_at: datetime
