from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from services.hdl_service.domains.entities import FileKind, FileLanguage

WorkspaceName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]
TopModule = Annotated[str, StringConstraints(max_length=200)]


class WorkspaceCreate(BaseModel):
    """Fields submitted when creating a workspace."""

    name: WorkspaceName
    description: str | None = Field(default=None, max_length=2000)


class WorkspaceUpdate(BaseModel):
    """Partial workspace update; explicit nulls clear nullable fields."""

    name: WorkspaceName | None = None
    description: str | None = Field(default=None, max_length=2000)
    top_module: TopModule | None = None
    simulation_top_module: TopModule | None = None


class FileCreate(BaseModel):
    """Fields submitted when creating a file or directory."""

    path: str
    kind: FileKind
    content: str | None = None


class FileUpdate(BaseModel):
    """Partial file update guarded by the caller's last seen version."""

    path: str | None = None
    content: str | None = None
    expected_version: int = Field(ge=1)


class RevisionCreate(BaseModel):
    """Fields submitted when snapshotting a workspace."""

    message: str | None = Field(default=None, max_length=4000)


class FileSummaryResponse(BaseModel):
    """Public representation of a workspace entry without its content."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    path: str
    kind: FileKind
    language: FileLanguage | None
    size_bytes: int
    version: int
    created_at: datetime
    updated_at: datetime
    updated_by_user_id: UUID


class FileDetailResponse(FileSummaryResponse):
    """A workspace entry with its content and content hash."""

    content: str
    content_sha256: str | None


class RevisionSummaryResponse(BaseModel):
    """Revision context returned in workspace detail."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    workspace_id: UUID
    sequence: int
    message: str | None
    top_module: str | None
    simulation_top_module: str | None
    file_count: int
    created_by_user_id: UUID
    created_at: datetime


class RevisionFileResponse(BaseModel):
    """One file entry recorded in a revision manifest."""

    model_config = ConfigDict(from_attributes=True)

    path: str
    kind: FileKind
    language: FileLanguage | None
    size_bytes: int
    sha256: str | None


class RevisionDetailResponse(RevisionSummaryResponse):
    """A snapshot with its full manifest."""

    files: list[RevisionFileResponse]


class WorkspaceResponse(BaseModel):
    """Public representation of a workspace."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    project_id: UUID
    name: str
    description: str | None
    top_module: str | None
    simulation_top_module: str | None
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime


class WorkspaceDetailResponse(WorkspaceResponse):
    """A workspace with its file, revision, and latest-snapshot context."""

    file_count: int
    revision_count: int
    latest_revision: RevisionSummaryResponse | None
