from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from services.workflow_service.apps.errors import (
    CommentRequired,
    HandoffActorNotAllowed,
    HandoffForbidden,
    HandoffGateBlocked,
    HandoffNotFound,
    IncompleteDeliverable,
    InvalidDeliverable,
    InvalidFlow,
    InvalidHandoffGate,
    InvalidHandoffTransition,
    InvalidSignoffApproval,
    SelfHandoff,
    SignoffApprovalBlocked,
)
from services.workflow_service.apps.flow import (
    get_flow as get_flow_use_case,
)
from services.workflow_service.apps.flow import (
    get_flow_status as get_flow_status_use_case,
)
from services.workflow_service.apps.flow import (
    record_signoff_approval as record_signoff_approval_use_case,
)
from services.workflow_service.apps.flow import (
    set_flow as set_flow_use_case,
)
from services.workflow_service.apps.handoffs import (
    accept_handoff as accept_handoff_use_case,
)
from services.workflow_service.apps.handoffs import (
    cancel_handoff as cancel_handoff_use_case,
)
from services.workflow_service.apps.handoffs import (
    create_handoff as create_handoff_use_case,
)
from services.workflow_service.apps.handoffs import (
    get_handoff as get_handoff_use_case,
)
from services.workflow_service.apps.handoffs import (
    list_handoffs as list_handoffs_use_case,
)
from services.workflow_service.apps.handoffs import (
    reject_handoff as reject_handoff_use_case,
)
from services.workflow_service.apps.handoffs import (
    submit_handoff as submit_handoff_use_case,
)
from services.workflow_service.domains.handoff import Handoff, HandoffEvent, HandoffStatus
from services.workflow_service.interfaces.http.dependencies import (
    CurrentUserId,
    FlowRepositoryDep,
    HandoffRepositoryDep,
    SignoffApprovalRepositoryDep,
)
from services.workflow_service.interfaces.http.schemas import (
    FlowResponse,
    FlowStageStatusResponse,
    FlowStatusResponse,
    FlowUpdate,
    HandoffActionRequest,
    HandoffCreate,
    HandoffDetailResponse,
    HandoffEventResponse,
    HandoffRejectRequest,
    HandoffSummaryResponse,
    SignoffApprovalCreate,
    SignoffApprovalResponse,
)

router = APIRouter(prefix="/api/v1", tags=["workflow"])

_ERRORS: dict[type[Exception], tuple[int, str]] = {
    SelfHandoff: (status.HTTP_400_BAD_REQUEST, "Cannot create a handoff to yourself"),
    HandoffForbidden: (
        status.HTTP_403_FORBIDDEN,
        "Not allowed to act on this handoff",
    ),
    HandoffActorNotAllowed: (
        status.HTTP_403_FORBIDDEN,
        "Not allowed to act on this handoff",
    ),
    HandoffNotFound: (status.HTTP_404_NOT_FOUND, "Handoff not found"),
    InvalidHandoffTransition: (
        status.HTTP_409_CONFLICT,
        "Invalid handoff transition",
    ),
    CommentRequired: (
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "A comment is required",
    ),
    InvalidDeliverable: (
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "Invalid deliverable envelope",
    ),
    IncompleteDeliverable: (
        status.HTTP_409_CONFLICT,
        "Deliverable evidence is incomplete",
    ),
    InvalidFlow: (
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "Invalid flow configuration",
    ),
    InvalidHandoffGate: (
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "Handoff violates the project flow",
    ),
    HandoffGateBlocked: (
        status.HTTP_409_CONFLICT,
        "Handoff no longer satisfies the project flow",
    ),
    InvalidSignoffApproval: (
        status.HTTP_422_UNPROCESSABLE_CONTENT,
        "Invalid signoff approval envelope",
    ),
    SignoffApprovalBlocked: (
        status.HTTP_409_CONFLICT,
        "Signoff approval blocked",
    ),
}

_DETAILED_ERRORS = (
    InvalidFlow,
    InvalidHandoffGate,
    HandoffGateBlocked,
    InvalidSignoffApproval,
    SignoffApprovalBlocked,
)


@contextmanager
def _translate_errors() -> Iterator[None]:
    """Map handoff use-case errors to HTTP responses."""
    try:
        yield
    except tuple(_ERRORS) as error:
        status_code, detail = _ERRORS[type(error)]
        if isinstance(error, _DETAILED_ERRORS):
            detail = str(error)
        raise HTTPException(status_code=status_code, detail=detail) from error


def _to_detail(
    handoff: Handoff, events: list[HandoffEvent]
) -> HandoffDetailResponse:
    """Build a detail response from a handoff and its events."""
    summary = HandoffSummaryResponse.model_validate(handoff)
    return HandoffDetailResponse(
        **summary.model_dump(),
        events=[HandoffEventResponse.model_validate(event) for event in events],
    )


@router.post(
    "/handoffs",
    status_code=status.HTTP_201_CREATED,
    response_model=HandoffDetailResponse,
)
async def create_handoff(
    payload: HandoffCreate,
    repository: HandoffRepositoryDep,
    flow_repository: FlowRepositoryDep,
    current_user_id: CurrentUserId,
) -> HandoffDetailResponse:
    """Create a DRAFT handoff sent by the signed-in user."""
    with _translate_errors():
        handoff, events = await create_handoff_use_case(
            repository,
            flow_repository,
            payload.deliverable_kind,
            payload.deliverable_id,
            payload.stage,
            payload.project_id,
            payload.deliverable,
            payload.receiver_user_id,
            payload.note,
            current_user_id,
        )
    return _to_detail(handoff, events)


@router.get("/handoffs", response_model=list[HandoffSummaryResponse])
async def list_handoffs(
    repository: HandoffRepositoryDep,
    current_user_id: CurrentUserId,
    box: Annotated[Literal["inbox", "sent", "all"], Query()] = "inbox",
    status_filter: Annotated[
        HandoffStatus | None, Query(alias="status")
    ] = None,
    revision_id: Annotated[UUID | None, Query()] = None,
) -> list[HandoffSummaryResponse]:
    """List the caller's handoffs from the inbox, sent box, or all."""
    handoffs = await list_handoffs_use_case(
        repository, current_user_id, box, status_filter, revision_id
    )
    return [HandoffSummaryResponse.model_validate(handoff) for handoff in handoffs]


@router.get("/handoffs/{handoff_id}", response_model=HandoffDetailResponse)
async def get_handoff(
    handoff_id: UUID,
    repository: HandoffRepositoryDep,
    current_user_id: CurrentUserId,
) -> HandoffDetailResponse:
    """Return a handoff and its events when the caller is a party."""
    with _translate_errors():
        handoff, events = await get_handoff_use_case(
            repository, handoff_id, current_user_id
        )
    return _to_detail(handoff, events)


@router.post("/handoffs/{handoff_id}/submit", response_model=HandoffDetailResponse)
async def submit_handoff(
    handoff_id: UUID,
    repository: HandoffRepositoryDep,
    flow_repository: FlowRepositoryDep,
    current_user_id: CurrentUserId,
    payload: HandoffActionRequest | None = None,
) -> HandoffDetailResponse:
    """Submit a DRAFT handoff."""
    with _translate_errors():
        handoff, events = await submit_handoff_use_case(
            repository,
            flow_repository,
            handoff_id,
            current_user_id,
            payload.comment if payload is not None else None,
        )
    return _to_detail(handoff, events)


@router.post("/handoffs/{handoff_id}/accept", response_model=HandoffDetailResponse)
async def accept_handoff(
    handoff_id: UUID,
    repository: HandoffRepositoryDep,
    flow_repository: FlowRepositoryDep,
    current_user_id: CurrentUserId,
    payload: HandoffActionRequest | None = None,
) -> HandoffDetailResponse:
    """Accept a SUBMITTED handoff."""
    with _translate_errors():
        handoff, events = await accept_handoff_use_case(
            repository,
            flow_repository,
            handoff_id,
            current_user_id,
            payload.comment if payload is not None else None,
        )
    return _to_detail(handoff, events)


@router.post("/handoffs/{handoff_id}/reject", response_model=HandoffDetailResponse)
async def reject_handoff(
    handoff_id: UUID,
    payload: HandoffRejectRequest,
    repository: HandoffRepositoryDep,
    flow_repository: FlowRepositoryDep,
    current_user_id: CurrentUserId,
) -> HandoffDetailResponse:
    """Reject a SUBMITTED handoff with a required comment."""
    with _translate_errors():
        handoff, events = await reject_handoff_use_case(
            repository,
            flow_repository,
            handoff_id,
            current_user_id,
            payload.comment,
        )
    return _to_detail(handoff, events)


@router.post("/handoffs/{handoff_id}/cancel", response_model=HandoffDetailResponse)
async def cancel_handoff(
    handoff_id: UUID,
    repository: HandoffRepositoryDep,
    flow_repository: FlowRepositoryDep,
    current_user_id: CurrentUserId,
    payload: HandoffActionRequest | None = None,
) -> HandoffDetailResponse:
    """Cancel a DRAFT or SUBMITTED handoff."""
    with _translate_errors():
        handoff, events = await cancel_handoff_use_case(
            repository,
            flow_repository,
            handoff_id,
            current_user_id,
            payload.comment if payload is not None else None,
        )
    return _to_detail(handoff, events)


@router.get("/projects/{project_id}/flow", response_model=FlowResponse)
async def get_project_flow(
    project_id: UUID,
    repository: FlowRepositoryDep,
    current_user_id: CurrentUserId,
) -> FlowResponse:
    """Return a project's flow, defaulting to the linear RTL-to-signoff flow."""
    flow = await get_flow_use_case(repository, project_id)
    return FlowResponse.model_validate(flow)


@router.put("/projects/{project_id}/flow", response_model=FlowResponse)
async def set_project_flow(
    project_id: UUID,
    payload: FlowUpdate,
    repository: FlowRepositoryDep,
    current_user_id: CurrentUserId,
) -> FlowResponse:
    """Validate and replace a project's flow configuration."""
    with _translate_errors():
        flow = await set_flow_use_case(
            repository, project_id, [stage.model_dump() for stage in payload.stages]
        )
    return FlowResponse.model_validate(flow)


@router.get(
    "/projects/{project_id}/flow/status", response_model=FlowStatusResponse
)
async def get_project_flow_status(
    project_id: UUID,
    flow_repository: FlowRepositoryDep,
    repository: HandoffRepositoryDep,
    signoff_repository: SignoffApprovalRepositoryDep,
    current_user_id: CurrentUserId,
) -> FlowStatusResponse:
    """Derive each stage's status from handoffs and the recorded signoff approval."""
    flow, stages = await get_flow_status_use_case(
        flow_repository, repository, signoff_repository, project_id
    )
    return FlowStatusResponse(
        project_id=project_id,
        version=flow.version,
        stages=[
            FlowStageStatusResponse(
                stage=state.stage.value,
                status=state.status.value,
                blockers=state.blockers,
                handoff_id=state.handoff_id,
            )
            for state in stages
        ],
    )


@router.post(
    "/projects/{project_id}/flow/signoff-approval",
    status_code=status.HTTP_201_CREATED,
    response_model=SignoffApprovalResponse,
)
async def record_signoff_approval(
    project_id: UUID,
    payload: SignoffApprovalCreate,
    repository: HandoffRepositoryDep,
    signoff_repository: SignoffApprovalRepositoryDep,
    current_user_id: CurrentUserId,
) -> SignoffApprovalResponse:
    """Record the tapeout approval that completes the SIGNOFF stage."""
    with _translate_errors():
        approval = await record_signoff_approval_use_case(
            repository,
            signoff_repository,
            project_id,
            payload.project_id,
            payload.pnr_handoff_id,
            payload.checklist_id,
            payload.approved_by_user_id,
            payload.approved_at,
        )
    return SignoffApprovalResponse.model_validate(approval)
