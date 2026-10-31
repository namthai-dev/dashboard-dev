from datetime import datetime
from uuid import UUID

from sqlalchemy import or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from services.workflow_service.domains.handoff import (
    DeliverableKind,
    Handoff,
    HandoffEvent,
    HandoffEventType,
    HandoffStatus,
    TransitionResult,
)
from services.workflow_service.domains.signoff import SignoffApproval
from services.workflow_service.domains.stages import (
    Flow,
    Stage,
    parse_stages,
)
from services.workflow_service.infras.models import (
    FlowModel,
    HandoffEventModel,
    HandoffModel,
    SignoffApprovalModel,
)


def _to_domain(model: HandoffModel) -> Handoff:
    return Handoff(
        id=model.id,
        deliverable_kind=DeliverableKind(model.deliverable_kind),
        deliverable_id=model.deliverable_id,
        stage=Stage(model.stage) if model.stage is not None else None,
        project_id=model.project_id,
        deliverable=model.deliverable,
        submitter_user_id=model.submitter_user_id,
        receiver_user_id=model.receiver_user_id,
        status=HandoffStatus(model.status),
        note=model.note,
        version=model.version,
        created_at=model.created_at,
        updated_at=model.updated_at,
        submitted_at=model.submitted_at,
        decided_at=model.decided_at,
    )


def _event_to_domain(model: HandoffEventModel) -> HandoffEvent:
    return HandoffEvent(
        id=model.id,
        handoff_id=model.handoff_id,
        sequence=model.sequence,
        event_type=HandoffEventType(model.event_type),
        from_status=(
            HandoffStatus(model.from_status) if model.from_status is not None else None
        ),
        to_status=HandoffStatus(model.to_status),
        actor_user_id=model.actor_user_id,
        comment=model.comment,
        created_at=model.created_at,
    )


class SqlAlchemyHandoffRepository:
    """PostgreSQL-backed implementation of the handoff repository port."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(self, handoff: Handoff, event: HandoffEvent) -> None:
        self._session.add(
            HandoffModel(
                id=handoff.id,
                deliverable_kind=handoff.deliverable_kind.value,
                deliverable_id=handoff.deliverable_id,
                stage=handoff.stage.value if handoff.stage is not None else None,
                project_id=handoff.project_id,
                deliverable=handoff.deliverable,
                submitter_user_id=handoff.submitter_user_id,
                receiver_user_id=handoff.receiver_user_id,
                status=handoff.status.value,
                note=handoff.note,
                version=handoff.version,
                created_at=handoff.created_at,
                updated_at=handoff.updated_at,
                submitted_at=handoff.submitted_at,
                decided_at=handoff.decided_at,
            )
        )
        await self._session.flush()
        self._session.add(
            HandoffEventModel(
                id=event.id,
                handoff_id=event.handoff_id,
                sequence=event.sequence,
                event_type=event.event_type.value,
                from_status=(
                    event.from_status.value if event.from_status is not None else None
                ),
                to_status=event.to_status.value,
                actor_user_id=event.actor_user_id,
                comment=event.comment,
                created_at=event.created_at,
            )
        )
        await self._session.commit()

    async def get(self, handoff_id: UUID) -> Handoff | None:
        model = await self._session.get(HandoffModel, handoff_id)
        return _to_domain(model) if model is not None else None

    async def events(self, handoff_id: UUID) -> list[HandoffEvent]:
        models = await self._session.scalars(
            select(HandoffEventModel)
            .where(HandoffEventModel.handoff_id == handoff_id)
            .order_by(HandoffEventModel.sequence.asc())
        )
        return [_event_to_domain(model) for model in models]

    async def list_for(
        self,
        user_id: UUID,
        box: str,
        status: HandoffStatus | None,
        revision_id: UUID | None,
    ) -> list[Handoff]:
        statement = select(HandoffModel)
        if box == "inbox":
            statement = statement.where(
                HandoffModel.receiver_user_id == user_id,
                HandoffModel.status != HandoffStatus.DRAFT.value,
            )
        elif box == "sent":
            statement = statement.where(HandoffModel.submitter_user_id == user_id)
        else:
            statement = statement.where(
                or_(
                    HandoffModel.submitter_user_id == user_id,
                    HandoffModel.receiver_user_id == user_id,
                )
            )
        if status is not None:
            statement = statement.where(HandoffModel.status == status.value)
        if revision_id is not None:
            statement = statement.where(HandoffModel.deliverable_id == revision_id)

        models = await self._session.scalars(
            statement.order_by(
                HandoffModel.created_at.desc(), HandoffModel.id.desc()
            )
        )
        return [_to_domain(model) for model in models]

    async def list_for_project(self, project_id: UUID) -> list[Handoff]:
        models = await self._session.scalars(
            select(HandoffModel).where(HandoffModel.project_id == project_id)
        )
        return [_to_domain(model) for model in models]

    async def apply_transition(
        self,
        handoff_id: UUID,
        expected_status: HandoffStatus,
        result: TransitionResult,
        actor_id: UUID,
        now: datetime,
    ) -> Handoff | None:
        statement = (
            update(HandoffModel)
            .where(
                HandoffModel.id == handoff_id,
                HandoffModel.status == expected_status.value,
            )
            .values(
                status=result.to_status.value,
                version=HandoffModel.version + 1,
                updated_at=now,
                submitted_at=(
                    now if result.submitted else HandoffModel.submitted_at
                ),
                decided_at=(now if result.decided else HandoffModel.decided_at),
            )
            .returning(HandoffModel.version)
        )
        try:
            version = await self._session.scalar(statement)
        except IntegrityError:
            # The partial unique index guards against a second active submission.
            await self._session.rollback()
            return None
        if version is None:
            await self._session.rollback()
            return None

        self._session.add(
            HandoffEventModel(
                handoff_id=handoff_id,
                sequence=version,
                event_type=result.event_type.value,
                from_status=result.from_status.value,
                to_status=result.to_status.value,
                actor_user_id=actor_id,
                comment=result.comment,
                created_at=now,
            )
        )
        await self._session.commit()
        model = await self._session.get(
            HandoffModel, handoff_id, populate_existing=True
        )
        return _to_domain(model)


def _flow_to_domain(model: FlowModel) -> Flow:
    return Flow(
        project_id=model.project_id,
        stages=parse_stages(model.stages),
        version=model.version,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


class SqlAlchemyFlowRepository:
    """PostgreSQL-backed implementation of the flow repository port."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, project_id: UUID) -> Flow | None:
        model = await self._session.get(FlowModel, project_id)
        return _flow_to_domain(model) if model is not None else None

    async def upsert(self, project_id: UUID, stages: list[dict]) -> Flow:
        model = await self._session.get(FlowModel, project_id)
        if model is None:
            model = FlowModel(project_id=project_id, stages=stages, version=1)
            self._session.add(model)
        else:
            model.stages = stages
            model.version += 1
        await self._session.commit()
        await self._session.refresh(model)
        return _flow_to_domain(model)


def _approval_to_domain(model: SignoffApprovalModel) -> SignoffApproval:
    return SignoffApproval(
        project_id=model.project_id,
        pnr_handoff_id=model.pnr_handoff_id,
        checklist_id=model.checklist_id,
        approved_by_user_id=model.approved_by_user_id,
        approved_at=model.approved_at,
        recorded_at=model.recorded_at,
    )


class SqlAlchemySignoffApprovalRepository:
    """PostgreSQL-backed implementation of the signoff approval repository port."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, project_id: UUID) -> SignoffApproval | None:
        model = await self._session.get(SignoffApprovalModel, project_id)
        return _approval_to_domain(model) if model is not None else None

    async def save(self, approval: SignoffApproval) -> SignoffApproval:
        model = await self._session.get(SignoffApprovalModel, approval.project_id)
        if model is None:
            model = SignoffApprovalModel(
                project_id=approval.project_id,
                pnr_handoff_id=approval.pnr_handoff_id,
                checklist_id=approval.checklist_id,
                approved_by_user_id=approval.approved_by_user_id,
                approved_at=approval.approved_at,
                recorded_at=approval.recorded_at,
            )
            self._session.add(model)
            await self._session.commit()
            await self._session.refresh(model)
        return _approval_to_domain(model)
