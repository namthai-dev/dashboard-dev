from typing import BinaryIO, Protocol
from uuid import UUID

from services.dv_service.domains.entities import DvRun, DvTest


class DvRunRepository(Protocol):
    """Persistence port for DV runs and their discovered tests."""

    async def add(
        self,
        run_id: UUID,
        project_id: UUID,
        handoff_id: UUID,
        deliverable_id: UUID,
        created_by_user_id: UUID,
    ) -> DvRun: ...

    async def get(self, run_id: UUID) -> DvRun | None: ...

    async def list_for_project(self, project_id: UUID) -> list[DvRun]: ...

    async def cancel_queued(self, run_id: UUID) -> DvRun | None: ...

    async def tests(self, run_id: UUID) -> list[DvTest]: ...

    async def record_prepared(
        self,
        run_id: UUID,
        bundle_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
        tests: list[DvTest],
    ) -> DvRun | None: ...

    async def fail_run(self, run_id: UUID, error_message: str) -> DvRun | None: ...


class DvStorage(Protocol):
    """Read-only object storage port for deliverable bundles."""

    def open(self, key: str) -> BinaryIO: ...
