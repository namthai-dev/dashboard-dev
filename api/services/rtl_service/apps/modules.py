from uuid import UUID

from services.rtl_service.apps.errors import ModuleNotFound, NotModuleOwner
from services.rtl_service.apps.ports import RtlRepository
from services.rtl_service.domains.entities import ModuleStatus, ModuleSummary


async def create_module(
    repository: RtlRepository,
    project_id: UUID,
    name: str,
    description: str | None,
    owner_user_id: UUID,
) -> ModuleSummary:
    """Create a module owned by the given user."""
    return await repository.add_module(project_id, name, description, owner_user_id)


async def list_modules(
    repository: RtlRepository, project_id: UUID
) -> list[ModuleSummary]:
    """Return every module in a project."""
    return await repository.list_modules(project_id)


async def get_module(repository: RtlRepository, module_id: UUID) -> ModuleSummary:
    """Return a module or raise ModuleNotFound."""
    module = await repository.get_module(module_id)
    if module is None:
        raise ModuleNotFound
    return module


async def update_module(
    repository: RtlRepository,
    module_id: UUID,
    description: str | None,
    status: ModuleStatus,
    actor_id: UUID,
) -> ModuleSummary:
    """Update a module when the actor owns it."""
    module = await get_module(repository, module_id)
    if actor_id != module.owner_user_id:
        raise NotModuleOwner
    return await repository.update_module(module_id, description, status)
