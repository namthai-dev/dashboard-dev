from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class RunStatus(StrEnum):
    """Lifecycle state of a DFT run."""

    DRAFT = "DRAFT"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


TERMINAL_STATUSES = frozenset(
    {RunStatus.SUCCEEDED, RunStatus.FAILED, RunStatus.CANCELLED}
)

TRANSITIONS: dict[RunStatus, frozenset[RunStatus]] = {
    RunStatus.DRAFT: frozenset({RunStatus.RUNNING, RunStatus.CANCELLED}),
    RunStatus.RUNNING: frozenset(
        {RunStatus.SUCCEEDED, RunStatus.FAILED, RunStatus.CANCELLED}
    ),
}

ARTIFACT_KINDS = frozenset(
    {"SCAN_REPORT", "COVERAGE", "ATPG", "LOG", "OTHER"}
)


@dataclass(frozen=True)
class DftRun:
    """An engineer-driven DFT run with recorded evidence."""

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

    @property
    def can_cancel(self) -> bool:
        """A draft or running run can be cancelled; terminal states cannot."""
        return self.status in (RunStatus.DRAFT, RunStatus.RUNNING)

    @property
    def can_edit(self) -> bool:
        """Only a run that has not reached a terminal state can change."""
        return self.status not in TERMINAL_STATUSES

    @property
    def can_prepare(self) -> bool:
        """Only a draft or running run can take on a deliverable bundle."""
        return self.can_edit


@dataclass(frozen=True)
class DftArtifact:
    """A run-scoped evidence file stored in object storage."""

    id: UUID
    run_id: UUID
    kind: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    object_key: str
    uploaded_by_user_id: UUID
    created_at: datetime


@dataclass(frozen=True)
class DftRelease:
    """An immutable publication of a DFT run's evidence and bundle."""

    id: UUID
    run_id: UUID
    evidence: dict
    bundle_object_key: str
    bundle_sha256: str
    bundle_size_bytes: int
    published_by_user_id: UUID
    published_at: datetime
