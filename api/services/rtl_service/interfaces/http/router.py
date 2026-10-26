from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, status

from services.rtl_service.apps.errors import (
    DuplicateCommitId,
    DuplicateModuleName,
    ModuleArchived,
    ModuleNotFound,
    NotModuleOwner,
    NotSealAuthorized,
    RevisionNotFound,
    RevisionSealed,
)
from services.rtl_service.apps.modules import (
    create_module as create_module_use_case,
)
from services.rtl_service.apps.modules import get_module as get_module_use_case
from services.rtl_service.apps.modules import (
    list_modules as list_modules_use_case,
)
from services.rtl_service.apps.modules import (
    update_module as update_module_use_case,
)
from services.rtl_service.apps.revisions import (
    create_revision as create_revision_use_case,
)
from services.rtl_service.apps.revisions import get_revision as get_revision_use_case
from services.rtl_service.apps.revisions import (
    get_revisions as get_revisions_use_case,
)
from services.rtl_service.apps.revisions import (
    list_revisions as list_revisions_use_case,
)
from services.rtl_service.apps.revisions import (
    seal_revision as seal_revision_use_case,
)
from services.rtl_service.interfaces.http.dependencies import (
    CurrentUserId,
    RtlRepositoryDep,
)
from services.rtl_service.interfaces.http.schemas import (
    ModuleCreate,
    ModuleResponse,
    ModuleUpdate,
    RevisionCreate,
    RevisionDetailResponse,
    RevisionSummaryResponse,
)

router = APIRouter(prefix="/api/v1", tags=["rtl"])


@router.post(
    "/projects/{project_id}/modules",
    status_code=status.HTTP_201_CREATED,
    response_model=ModuleResponse,
)
async def create_module(
    project_id: UUID,
    payload: ModuleCreate,
    repository: RtlRepositoryDep,
    current_user_id: CurrentUserId,
) -> ModuleResponse:
    """Register a module owned by the signed-in user."""
    try:
        module = await create_module_use_case(
            repository,
            project_id,
            payload.name,
            payload.description,
            current_user_id,
        )
    except DuplicateModuleName as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Module name already exists",
        ) from error
    return ModuleResponse.model_validate(module)


@router.get(
    "/projects/{project_id}/modules", response_model=list[ModuleResponse]
)
async def list_project_modules(
    project_id: UUID,
    repository: RtlRepositoryDep,
    current_user_id: CurrentUserId,
) -> list[ModuleResponse]:
    """Return a project's modules newest-first; unknown projects are empty."""
    modules = await list_modules_use_case(repository, project_id)
    return [ModuleResponse.model_validate(module) for module in modules]


@router.get("/modules/{module_id}", response_model=ModuleResponse)
async def get_module(
    module_id: UUID,
    repository: RtlRepositoryDep,
    current_user_id: CurrentUserId,
) -> ModuleResponse:
    """Return a module or 404."""
    try:
        module = await get_module_use_case(repository, module_id)
    except ModuleNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Module not found"
        ) from error
    return ModuleResponse.model_validate(module)


@router.patch("/modules/{module_id}", response_model=ModuleResponse)
async def update_module(
    module_id: UUID,
    payload: ModuleUpdate,
    repository: RtlRepositoryDep,
    current_user_id: CurrentUserId,
) -> ModuleResponse:
    """Update a module's description and/or status when the caller owns it."""
    try:
        current = await get_module_use_case(repository, module_id)
        description = (
            payload.description
            if "description" in payload.model_fields_set
            else current.description
        )
        module_status = payload.status or current.status
        module = await update_module_use_case(
            repository,
            module_id,
            description,
            module_status,
            current_user_id,
        )
    except ModuleNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Module not found"
        ) from error
    except NotModuleOwner as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="Not the module owner"
        ) from error
    return ModuleResponse.model_validate(module)


@router.post(
    "/modules/{module_id}/revisions",
    status_code=status.HTTP_201_CREATED,
    response_model=RevisionDetailResponse,
)
async def create_revision(
    module_id: UUID,
    payload: RevisionCreate,
    repository: RtlRepositoryDep,
    current_user_id: CurrentUserId,
) -> RevisionDetailResponse:
    """Record a revision on an active module."""
    try:
        revision = await create_revision_use_case(
            repository,
            module_id,
            payload.commit_id,
            payload.branch,
            payload.source_files,
            payload.notes,
            current_user_id,
        )
    except ModuleNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Module not found"
        ) from error
    except ModuleArchived as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Module is archived"
        ) from error
    except DuplicateCommitId as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Commit already has a revision",
        ) from error
    return RevisionDetailResponse.model_validate(revision)


@router.get(
    "/modules/{module_id}/revisions",
    response_model=list[RevisionSummaryResponse],
)
async def list_module_revisions(
    module_id: UUID,
    repository: RtlRepositoryDep,
    current_user_id: CurrentUserId,
) -> list[RevisionSummaryResponse]:
    """Return a module's revisions newest-first, or 404 for an unknown module."""
    try:
        await get_module_use_case(repository, module_id)
    except ModuleNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Module not found"
        ) from error
    revisions = await list_revisions_use_case(repository, module_id)
    return [
        RevisionSummaryResponse.model_validate(revision) for revision in revisions
    ]


@router.get("/revisions", response_model=list[RevisionSummaryResponse])
async def list_revisions_by_ids(
    repository: RtlRepositoryDep,
    current_user_id: CurrentUserId,
    ids: Annotated[list[UUID] | None, Query()] = None,
) -> list[RevisionSummaryResponse]:
    """Return the requested revisions in request order, omitting unknown ids."""
    requested_ids = ids or []
    if not 1 <= len(requested_ids) <= 100:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Provide between 1 and 100 ids",
        )
    revisions = await get_revisions_use_case(repository, requested_ids)
    return [
        RevisionSummaryResponse.model_validate(revision) for revision in revisions
    ]


@router.get(
    "/revisions/{revision_id}", response_model=RevisionDetailResponse
)
async def get_revision(
    revision_id: UUID,
    repository: RtlRepositoryDep,
    current_user_id: CurrentUserId,
) -> RevisionDetailResponse:
    """Return a revision or 404."""
    try:
        revision = await get_revision_use_case(repository, revision_id)
    except RevisionNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Revision not found"
        ) from error
    return RevisionDetailResponse.model_validate(revision)


@router.post(
    "/revisions/{revision_id}/seal", response_model=RevisionDetailResponse
)
async def seal_revision(
    revision_id: UUID,
    repository: RtlRepositoryDep,
    current_user_id: CurrentUserId,
) -> RevisionDetailResponse:
    """Seal a revision the caller created or whose module the caller owns."""
    try:
        revision = await seal_revision_use_case(
            repository, revision_id, current_user_id
        )
    except RevisionNotFound as error:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Revision not found"
        ) from error
    except NotSealAuthorized as error:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to seal this revision",
        ) from error
    except RevisionSealed as error:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="Revision is sealed"
        ) from error
    return RevisionDetailResponse.model_validate(revision)
