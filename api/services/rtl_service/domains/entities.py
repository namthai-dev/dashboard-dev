from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class ModuleStatus(StrEnum):
    """Lifecycle state of an RTL module."""

    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"


class RevisionStatus(StrEnum):
    """Lifecycle state of a module revision."""

    OPEN = "OPEN"
    SEALED = "SEALED"


@dataclass(frozen=True)
class ModuleSummary:
    """A module plus the counts and timestamps needed by dashboards."""

    id: UUID
    project_id: UUID
    name: str
    description: str | None
    owner_user_id: UUID
    status: ModuleStatus
    revision_count: int
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class RevisionSummary:
    """A revision with its module context and artifact count."""

    id: UUID
    module_id: UUID
    module_name: str
    module_owner_user_id: UUID
    project_id: UUID
    commit_id: str
    branch: str
    status: RevisionStatus
    created_by_user_id: UUID
    created_at: datetime
    sealed_at: datetime | None
    artifact_count: int


@dataclass(frozen=True)
class RevisionDetail(RevisionSummary):
    """A revision with its full source and seal metadata."""

    source_files: list[str]
    notes: str | None
    sealed_by_user_id: UUID | None


@dataclass(frozen=True)
class Artifact:
    """A stored artifact; object_key stays internal to the service."""

    id: UUID
    revision_id: UUID
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    object_key: str
    uploaded_by_user_id: UUID
    created_at: datetime
