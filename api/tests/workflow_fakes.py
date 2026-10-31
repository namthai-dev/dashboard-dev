from datetime import UTC, datetime
from uuid import UUID

from services.workflow_service.domains.signoff import SignoffApproval
from services.workflow_service.domains.stages import Flow, parse_stages


class FakeFlowRepository:
    """In-memory flow repository implementing the port."""

    def __init__(self) -> None:
        self.flows: dict[UUID, Flow] = {}

    async def get(self, project_id: UUID) -> Flow | None:
        return self.flows.get(project_id)

    async def upsert(self, project_id: UUID, stages: list[dict]) -> Flow:
        existing = self.flows.get(project_id)
        now = datetime.now(UTC)
        flow = Flow(
            project_id=project_id,
            stages=parse_stages(stages),
            version=(existing.version + 1) if existing else 1,
            created_at=existing.created_at if existing else now,
            updated_at=now,
        )
        self.flows[project_id] = flow
        return flow


class FakeSignoffApprovalRepository:
    """In-memory signoff approval repository implementing the port."""

    def __init__(self) -> None:
        self.approvals: dict[UUID, SignoffApproval] = {}

    async def get(self, project_id: UUID) -> SignoffApproval | None:
        return self.approvals.get(project_id)

    async def save(self, approval: SignoffApproval) -> SignoffApproval:
        existing = self.approvals.get(approval.project_id)
        if existing is not None:
            return existing
        self.approvals[approval.project_id] = approval
        return approval
