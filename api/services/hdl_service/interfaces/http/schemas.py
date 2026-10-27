from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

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
