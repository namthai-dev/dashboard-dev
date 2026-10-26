from uuid import UUID

from services.rtl_service.apps.errors import (
    ModuleArchived,
    NotSealAuthorized,
    RevisionNotFound,
    RevisionSealed,
)
from services.rtl_service.apps.modules import get_module
from services.rtl_service.apps.ports import RtlRepository
from services.rtl_service.domains.entities import (
    ModuleStatus,
    RevisionDetail,
    RevisionStatus,
    RevisionSummary,
)


async def create_revision(
    repository: RtlRepository,
    module_id: UUID,
    commit_id: str,
    branch: str,
    source_files: list[str],
    notes: str | None,
    created_by_user_id: UUID,
) -> RevisionDetail:
    """Create a revision on an active module."""
    module = await get_module(repository, module_id)
    if module.status is ModuleStatus.ARCHIVED:
        raise ModuleArchived
    return await repository.add_revision(
        module_id, commit_id, branch, source_files, notes, created_by_user_id
    )


async def list_revisions(
    repository: RtlRepository, module_id: UUID
) -> list[RevisionSummary]:
    """Return every revision of a module."""
    return await repository.list_revisions(module_id)


async def get_revision(
    repository: RtlRepository, revision_id: UUID
) -> RevisionDetail:
    """Return a revision or raise RevisionNotFound."""
    revision = await repository.get_revision(revision_id)
    if revision is None:
        raise RevisionNotFound
    return revision


async def get_revisions(
    repository: RtlRepository, revision_ids: list[UUID]
) -> list[RevisionSummary]:
    """Return the revisions that exist, in the requested id order."""
    return await repository.get_revisions(revision_ids)


async def seal_revision(
    repository: RtlRepository, revision_id: UUID, actor_id: UUID
) -> RevisionDetail:
    """Seal a revision when the actor created it or owns its module."""
    revision = await get_revision(repository, revision_id)
    if actor_id not in (revision.created_by_user_id, revision.module_owner_user_id):
        raise NotSealAuthorized
    if revision.status is RevisionStatus.SEALED:
        raise RevisionSealed
    return await repository.seal_revision(revision_id, actor_id)
