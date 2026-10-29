from typing import Protocol
from uuid import UUID

from services.dv_service.domains.entities import DvRun


class DvRunRepository(Protocol):
    """Persistence port for DV runs."""

    async def add(
        self,
        run_id: UUID,
        project_id: UUID,
        handoff_id: UUID,
        deliverable_id: UUID,
        created_by_user_id: UUID,
    ) -> DvRun: ...

    async def get(self, run_id: UUID) -> DvRun | None: ...

    async def list_for_project(self, project_id: UUID) -> list[DvRun]: ...

    async def cancel_queued(self, run_id: UUID) -> DvRun | None: ...
