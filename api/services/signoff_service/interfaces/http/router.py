from collections.abc import Iterator
from contextlib import contextmanager
from uuid import UUID

from fastapi import APIRouter, HTTPException, Response, status

from services.signoff_service.apps.errors import (
    ApprovalBlocked,
    ChecklistLocked,
    ChecklistNotFound,
    ChecklistVersionConflict,
    ItemNotFound,
    TapeoutEvidenceRejected,
    WaiverCommentRequired,
)
from services.signoff_service.apps.signoff import (
    approve as approve_use_case,
)
from services.signoff_service.apps.signoff import (
    get_or_create as get_or_create_use_case,
)
from services.signoff_service.apps.signoff import (
    update_item as update_item_use_case,
)
from services.signoff_service.domains.entities import (
    SignoffChecklist,
    SignoffItem,
)
from services.signoff_service.interfaces.http.dependencies import (
    CurrentUserId,
    SignoffRepositoryDep,
)
from services.signoff_service.interfaces.http.schemas import (
    ApproveRequest,
    ChecklistResponse,
    ItemPatch,
    ItemResponse,
)

router = APIRouter(prefix="/api/v1", tags=["signoff"])

_ERRORS: dict[type[Exception], tuple[int, str]] = {
    ChecklistNotFound: (status.HTTP_404_NOT_FOUND, "Checklist not found"),
    ItemNotFound: (status.HTTP_404_NOT_FOUND, "Checklist item not found"),
    ChecklistLocked: (
        status.HTTP_409_CONFLICT,
        "An approved checklist cannot change",
    ),
    WaiverCommentRequired: (
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "A waiver requires a comment",
    ),
    ApprovalBlocked: (
        status.HTTP_409_CONFLICT,
        "Checklist is not ready for tapeout",
    ),
    TapeoutEvidenceRejected: (
        status.HTTP_409_CONFLICT,
        "Deliverable does not meet tapeout thresholds",
    ),
    ChecklistVersionConflict: (
        status.HTTP_409_CONFLICT,
        "Checklist changed; reload before updating",
    ),
}

_DETAILED_ERRORS = (ApprovalBlocked, TapeoutEvidenceRejected)


@contextmanager
def _translate_errors() -> Iterator[None]:
    """Map signoff use-case errors to HTTP responses."""
    try:
        yield
    except tuple(_ERRORS) as error:
        status_code, detail = _ERRORS[type(error)]
        if isinstance(error, _DETAILED_ERRORS):
            detail = str(error)
        raise HTTPException(status_code=status_code, detail=detail) from error


def _to_response(
    checklist: SignoffChecklist, items: list[SignoffItem]
) -> ChecklistResponse:
    return ChecklistResponse(
        id=checklist.id,
        project_id=checklist.project_id,
        status=checklist.status,
        evidence=checklist.evidence,
        version=checklist.version,
        created_by_user_id=checklist.created_by_user_id,
        created_at=checklist.created_at,
        updated_at=checklist.updated_at,
        items=[ItemResponse.model_validate(item) for item in items],
    )


@router.get(
    "/projects/{project_id}/signoff", response_model=ChecklistResponse
)
async def get_signoff(
    project_id: UUID,
    repository: SignoffRepositoryDep,
    current_user_id: CurrentUserId,
) -> ChecklistResponse:
    """Return a project's checklist, creating the default items when absent."""
    checklist, items, _ = await get_or_create_use_case(
        repository, project_id, current_user_id
    )
    return _to_response(checklist, items)


@router.post(
    "/projects/{project_id}/signoff",
    status_code=status.HTTP_201_CREATED,
    response_model=ChecklistResponse,
)
async def create_signoff(
    project_id: UUID,
    repository: SignoffRepositoryDep,
    current_user_id: CurrentUserId,
    response: Response,
) -> ChecklistResponse:
    """Create a project's default checklist, or return the existing one."""
    checklist, items, created = await get_or_create_use_case(
        repository, project_id, current_user_id
    )
    if not created:
        response.status_code = status.HTTP_200_OK
    return _to_response(checklist, items)


@router.patch(
    "/projects/{project_id}/signoff/items/{item_id}",
    response_model=ChecklistResponse,
)
async def update_signoff_item(
    project_id: UUID,
    item_id: UUID,
    payload: ItemPatch,
    repository: SignoffRepositoryDep,
    current_user_id: CurrentUserId,
) -> ChecklistResponse:
    """Update one checklist item and recompute readiness."""
    with _translate_errors():
        checklist, items = await update_item_use_case(
            repository,
            project_id,
            item_id,
            payload.state,
            payload.evidence,
            payload.comment,
            current_user_id,
        )
    return _to_response(checklist, items)


@router.post(
    "/projects/{project_id}/signoff/approve",
    response_model=ChecklistResponse,
)
async def approve_tapeout(
    project_id: UUID,
    payload: ApproveRequest,
    repository: SignoffRepositoryDep,
    current_user_id: CurrentUserId,
) -> ChecklistResponse:
    """Approve tapeout when the checklist is ready and the PnR evidence passes."""
    with _translate_errors():
        checklist, items = await approve_use_case(
            repository, project_id, payload.deliverable
        )
    return _to_response(checklist, items)
