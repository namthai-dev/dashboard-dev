from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class Project:
    """A design project tracked by the dashboard."""

    id: UUID
    name: str
    description: str | None
    created_by_user_id: UUID
    created_at: datetime
