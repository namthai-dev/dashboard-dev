from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from services.rtl_service.domains.entities import ModuleStatus, RevisionStatus

ModuleName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
CommitId = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
BranchName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
SourceFile = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)
]


class ModuleCreate(BaseModel):
    """Fields submitted when registering a module."""

    name: ModuleName
    description: str | None = Field(default=None, max_length=2000)


class ModuleUpdate(BaseModel):
    """Partial module update; omitted fields keep their current value."""

    description: str | None = Field(default=None, max_length=2000)
    status: ModuleStatus | None = None


class ModuleResponse(BaseModel):
    """Public representation of a module."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    name: str
    description: str | None
    owner_user_id: UUID
    status: ModuleStatus
    revision_count: int
    created_at: datetime
    updated_at: datetime


class RevisionCreate(BaseModel):
    """Fields submitted when recording a revision."""

    commit_id: CommitId
    branch: BranchName
    source_files: list[SourceFile] = Field(default_factory=list, max_length=1000)
    notes: str | None = Field(default=None, max_length=4000)


class RevisionSummaryResponse(BaseModel):
    """Revision context returned in lists."""

    model_config = ConfigDict(from_attributes=True)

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


class RevisionDetailResponse(RevisionSummaryResponse):
    """A revision with its full source and seal metadata."""

    source_files: list[str]
    notes: str | None
    sealed_by_user_id: UUID | None


class ArtifactResponse(BaseModel):
    """Public representation of a stored artifact; the object key stays internal."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    revision_id: UUID
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    uploaded_by_user_id: UUID
    created_at: datetime
