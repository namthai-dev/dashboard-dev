from typing import Protocol
from uuid import UUID

from services.synthesis_service.domains.entities import SynthesisRun


class SynthesisRunRepository(Protocol):
    """Persistence port for synthesis runs."""

    async def add(
        self,
        run_id: UUID,
        project_id: UUID,
        handoff_id: UUID,
        deliverable_id: UUID,
        top_module: str,
        created_by_user_id: UUID,
    ) -> SynthesisRun: ...

    async def get(self, run_id: UUID) -> SynthesisRun | None: ...

    async def list_for_project(self, project_id: UUID) -> list[SynthesisRun]: ...

    async def cancel_queued(self, run_id: UUID) -> SynthesisRun | None: ...
