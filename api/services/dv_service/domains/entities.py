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
