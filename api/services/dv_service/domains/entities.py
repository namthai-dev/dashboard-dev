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
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime

    @property
    def can_cancel(self) -> bool:
        """Only a queued run can be cancelled; terminal states are immutable."""
        return self.status is RunStatus.QUEUED
