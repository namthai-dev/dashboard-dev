from typing import Protocol
from uuid import UUID

from services.sta_service.domains.entities import StaRun


class StaRunRepository(Protocol):
    """Persistence port for STA runs."""

    async def add(
        self,
        run_id: UUID,
        project_id: UUID,
        handoff_id: UUID,
        deliverable_id: UUID,
        netlist_artifact_id: UUID,
        constraints_artifact_id: UUID,
        corner: str,
        created_by_user_id: UUID,
    ) -> StaRun: ...

    async def get(self, run_id: UUID) -> StaRun | None: ...

    async def list_for_project(self, project_id: UUID) -> list[StaRun]: ...

    async def cancel_queued(self, run_id: UUID) -> StaRun | None: ...
