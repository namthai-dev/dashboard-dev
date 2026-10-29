from typing import Protocol
from uuid import UUID

from services.pnr_service.domains.entities import PnrRun


class PnrRunRepository(Protocol):
    """Persistence port for PnR runs."""

    async def add(
        self,
        run_id: UUID,
        project_id: UUID,
        handoff_id: UUID,
        deliverable_id: UUID,
        created_by_user_id: UUID,
    ) -> PnrRun: ...

    async def get(self, run_id: UUID) -> PnrRun | None: ...

    async def list_for_project(self, project_id: UUID) -> list[PnrRun]: ...

    async def cancel_queued(self, run_id: UUID) -> PnrRun | None: ...
