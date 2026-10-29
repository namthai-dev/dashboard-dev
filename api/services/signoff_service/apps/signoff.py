from uuid import UUID

from services.signoff_service.apps.errors import (
    ApprovalBlocked,
    ChecklistLocked,
    ChecklistNotFound,
    ChecklistVersionConflict,
    ItemNotFound,
    TapeoutEvidenceRejected,
    WaiverCommentRequired,
)
from services.signoff_service.apps.ports import SignoffRepository
from services.signoff_service.domains.entities import (
    ChecklistStatus,
    ItemState,
    SignoffChecklist,
    SignoffItem,
    item_problems,
    tapeout_problems,
)


async def get_or_create(
    repository: SignoffRepository, project_id: UUID, created_by_user_id: UUID
) -> tuple[SignoffChecklist, list[SignoffItem], bool]:
    """Return a project's checklist, creating the default one when absent."""
    checklist, created = await repository.get_or_create(
        project_id, created_by_user_id
    )
    return checklist, await repository.items(checklist.id), created


async def get_checklist(
    repository: SignoffRepository, project_id: UUID
) -> tuple[SignoffChecklist, list[SignoffItem]]:
    """Return a project's checklist or raise ChecklistNotFound."""
    checklist = await repository.get_by_project(project_id)
    if checklist is None:
        raise ChecklistNotFound
    return checklist, await repository.items(checklist.id)


async def update_item(
    repository: SignoffRepository,
    project_id: UUID,
    item_id: UUID,
    state: ItemState,
    evidence: dict | None,
    comment: str | None,
    updated_by_user_id: UUID,
) -> tuple[SignoffChecklist, list[SignoffItem]]:
    """Update one checklist item and recompute the checklist's readiness."""
    checklist, _ = await get_checklist(repository, project_id)
    if checklist.status is ChecklistStatus.APPROVED:
        raise ChecklistLocked
    if state is ItemState.WAIVED and not (comment or "").strip():
        raise WaiverCommentRequired
    if await repository.get_item(item_id, checklist.id) is None:
        raise ItemNotFound

    await repository.update_item(
        item_id, state, evidence, comment, updated_by_user_id
    )
    items = await repository.items(checklist.id)
    status = (
        ChecklistStatus.READY
        if not item_problems(items)
        else ChecklistStatus.OPEN
    )
    updated = await repository.set_status(
        checklist.id, checklist.version, status.value, checklist.evidence
    )
    if updated is None:
        raise ChecklistVersionConflict
    return updated, items


async def approve(
    repository: SignoffRepository,
    project_id: UUID,
    deliverable: dict,
) -> tuple[SignoffChecklist, list[SignoffItem]]:
    """Approve tapeout when every item is settled and the PnR evidence passes."""
    checklist, items = await get_checklist(repository, project_id)
    if checklist.status is ChecklistStatus.APPROVED:
        return checklist, items

    problems = item_problems(items)
    if problems:
        raise ApprovalBlocked(problems)
    evidence_problems = tapeout_problems(deliverable)
    if evidence_problems:
        raise TapeoutEvidenceRejected(evidence_problems)

    updated = await repository.set_status(
        checklist.id,
        checklist.version,
        ChecklistStatus.APPROVED.value,
        deliverable,
    )
    if updated is None:
        raise ChecklistVersionConflict
    return updated, items
