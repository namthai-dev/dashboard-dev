from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class RunStatus(StrEnum):
    """Lifecycle state of a synthesis run."""

    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


@dataclass(frozen=True)
class SynthesisRun:
    """A synthesis run against one accepted DV_RESULT deliverable."""

    id: UUID
    project_id: UUID
    handoff_id: UUID
    deliverable_id: UUID
    top_module: str
    status: RunStatus
    metrics: dict | None
    error_message: str | None
    version: int
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime

    @property
    def can_cancel(self) -> bool:
        """Only a queued run can be cancelled; terminal states are immutable."""
        return self.status is RunStatus.QUEUED
