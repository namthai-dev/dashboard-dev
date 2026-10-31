from datetime import datetime
from typing import Protocol
from uuid import UUID

from services.workflow_service.domains.handoff import (
    Handoff,
    HandoffEvent,
    HandoffStatus,
    TransitionResult,
)
from services.workflow_service.domains.signoff import SignoffApproval
from services.workflow_service.domains.stages import Flow


class HandoffRepository(Protocol):
    """Persistence port for handoffs and their event history."""

    async def create(self, handoff: Handoff, event: HandoffEvent) -> None: ...

    async def get(self, handoff_id: UUID) -> Handoff | None: ...

    async def events(self, handoff_id: UUID) -> list[HandoffEvent]: ...

    async def list_for(
        self,
        user_id: UUID,
        box: str,
        status: HandoffStatus | None,
        revision_id: UUID | None,
    ) -> list[Handoff]: ...

    async def list_for_project(self, project_id: UUID) -> list[Handoff]: ...

    async def apply_transition(
        self,
        handoff_id: UUID,
        expected_status: HandoffStatus,
        result: TransitionResult,
        actor_id: UUID,
        now: datetime,
    ) -> Handoff | None: ...


class FlowRepository(Protocol):
    """Persistence port for a project's configured stage flow."""

    async def get(self, project_id: UUID) -> Flow | None: ...

    async def upsert(self, project_id: UUID, stages: list[dict]) -> Flow: ...


class SignoffApprovalRepository(Protocol):
    """Persistence port for a project's tapeout approval."""

    async def get(self, project_id: UUID) -> SignoffApproval | None: ...

    async def save(self, approval: SignoffApproval) -> SignoffApproval: ...
