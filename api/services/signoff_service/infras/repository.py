from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from services.signoff_service.domains.entities import (
    DEFAULT_ITEMS,
    ChecklistStatus,
    ItemState,
    SignoffChecklist,
    SignoffItem,
)
from services.signoff_service.infras.models import ChecklistModel, ItemModel


def _checklist_to_domain(model: ChecklistModel) -> SignoffChecklist:
    return SignoffChecklist(
        id=model.id,
        project_id=model.project_id,
        status=ChecklistStatus(model.status),
        evidence=model.evidence,
        version=model.version,
        created_by_user_id=model.created_by_user_id,
        created_at=model.created_at,
        updated_at=model.updated_at,
    )


def _item_to_domain(model: ItemModel) -> SignoffItem:
    return SignoffItem(
        id=model.id,
        checklist_id=model.checklist_id,
        key=model.key,
        label=model.label,
        state=ItemState(model.state),
        evidence=model.evidence,
        comment=model.comment,
        updated_by_user_id=model.updated_by_user_id,
        updated_at=model.updated_at,
    )


class SqlAlchemySignoffRepository:
    """PostgreSQL-backed implementation of the signoff repository port."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_project(self, project_id: UUID) -> SignoffChecklist | None:
        model = await self._session.scalar(
            select(ChecklistModel).where(ChecklistModel.project_id == project_id)
        )
        return _checklist_to_domain(model) if model is not None else None

    async def get_or_create(
        self, project_id: UUID, created_by_user_id: UUID
    ) -> tuple[SignoffChecklist, bool]:
        existing = await self.get_by_project(project_id)
        if existing is not None:
            return existing, False

        checklist = ChecklistModel(
            project_id=project_id,
            status=ChecklistStatus.OPEN.value,
            created_by_user_id=created_by_user_id,
        )
        self._session.add(checklist)
        await self._session.flush()
        self._session.add_all(
            ItemModel(
                id=uuid4(),
                checklist_id=checklist.id,
                key=key,
                label=label,
                state=ItemState.PENDING.value,
                updated_by_user_id=created_by_user_id,
            )
            for key, label in DEFAULT_ITEMS
        )
        try:
            await self._session.commit()
        except IntegrityError:
            # A concurrent request created the checklist; use theirs.
            await self._session.rollback()
            existing = await self.get_by_project(project_id)
            if existing is None:
                raise
            return existing, False
        await self._session.refresh(checklist)
        return _checklist_to_domain(checklist), True

    async def items(self, checklist_id: UUID) -> list[SignoffItem]:
        models = await self._session.scalars(
            select(ItemModel)
            .where(ItemModel.checklist_id == checklist_id)
            .order_by(ItemModel.key)
        )
        return [_item_to_domain(model) for model in models]

    async def get_item(
        self, item_id: UUID, checklist_id: UUID
    ) -> SignoffItem | None:
        model = await self._session.scalar(
            select(ItemModel).where(
                ItemModel.id == item_id,
                ItemModel.checklist_id == checklist_id,
            )
        )
        return _item_to_domain(model) if model is not None else None

    async def update_item(
        self,
        item_id: UUID,
        state: ItemState,
        evidence: dict | None,
        comment: str | None,
        updated_by_user_id: UUID,
    ) -> SignoffItem | None:
        result = await self._session.execute(
            update(ItemModel)
            .where(ItemModel.id == item_id)
            .values(
                state=state.value,
                evidence=evidence,
                comment=comment,
                updated_by_user_id=updated_by_user_id,
            )
            .returning(ItemModel)
            .execution_options(synchronize_session=False)
        )
        model = result.scalar_one_or_none()
        if model is None:
            await self._session.rollback()
            return None
        await self._session.commit()
        return _item_to_domain(model)

    async def set_status(
        self,
        checklist_id: UUID,
        expected_version: int,
        status: str,
        evidence: dict | None,
    ) -> SignoffChecklist | None:
        result = await self._session.execute(
            update(ChecklistModel)
            .where(
                ChecklistModel.id == checklist_id,
                ChecklistModel.version == expected_version,
            )
            .values(
                status=status,
                evidence=evidence,
                version=ChecklistModel.version + 1,
            )
            .returning(ChecklistModel)
            .execution_options(synchronize_session=False)
        )
        model = result.scalar_one_or_none()
        if model is None:
            await self._session.rollback()
            return None
        await self._session.commit()
        return _checklist_to_domain(model)
