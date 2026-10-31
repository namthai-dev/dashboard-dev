from dataclasses import dataclass
from datetime import datetime
from uuid import UUID


@dataclass(frozen=True)
class SignoffApproval:
    """A tapeout approval relayed from the signoff service."""

    project_id: UUID
    pnr_handoff_id: UUID
    checklist_id: UUID
    approved_by_user_id: UUID
    approved_at: datetime
    recorded_at: datetime
