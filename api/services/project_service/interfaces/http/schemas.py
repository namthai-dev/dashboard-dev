from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field, StringConstraints

ProjectName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]


class GreetingResponse(BaseModel):
    """HTTP representation of a greeting."""

    message: str


class ProjectCreate(BaseModel):
    """Project fields submitted when creating a project."""

    name: ProjectName
    description: str | None = Field(default=None, max_length=2000)


class ProjectResponse(BaseModel):
    """Public representation of a project."""

    id: UUID
    name: str
    description: str | None
    created_by_user_id: UUID
    created_at: datetime
