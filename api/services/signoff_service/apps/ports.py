from typing import Protocol
from uuid import UUID

from services.signoff_service.domains.entities import (
    ItemState,
    SignoffChecklist,
    SignoffItem,
)


class SignoffRepository(Protocol):
    """Persistence port for signoff checklists and their items."""

    async def get_by_project(self, project_id: UUID) -> SignoffChecklist | None: ...

    async def get_or_create(
        self, project_id: UUID, created_by_user_id: UUID
    ) -> tuple[SignoffChecklist, bool]: ...

    async def items(self, checklist_id: UUID) -> list[SignoffItem]: ...

    async def get_item(
        self, item_id: UUID, checklist_id: UUID
    ) -> SignoffItem | None: ...

    async def update_item(
        self,
        item_id: UUID,
        state: ItemState,
        evidence: dict | None,
        comment: str | None,
        updated_by_user_id: UUID,
    ) -> SignoffItem | None: ...

    async def set_status(
        self,
        checklist_id: UUID,
        expected_version: int,
        status: str,
        evidence: dict | None,
    ) -> SignoffChecklist | None: ...
