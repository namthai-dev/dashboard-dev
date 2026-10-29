import io
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import BinaryIO
from uuid import UUID, uuid4

from services.dv_service.domains.entities import DvRun, DvTest, RunStatus
from services.dv_service.domains.errors import BundleIntegrityError

_EPOCH = datetime(2026, 1, 1, tzinfo=UTC)


class FakeDvRunRepository:
    """In-memory DV run repository implementing the port."""

    def __init__(self) -> None:
        self.runs: dict[UUID, DvRun] = {}
        self.tests_by_run: dict[UUID, list[DvTest]] = {}
        self._tick = 0

    def _now(self) -> datetime:
        self._tick += 1
        return _EPOCH + timedelta(seconds=self._tick)

    def seed_run(
        self,
        status: RunStatus = RunStatus.QUEUED,
        project_id: UUID | None = None,
        deliverable_id: UUID | None = None,
        created_by_user_id: UUID | None = None,
    ) -> DvRun:
        """Insert a run directly and return it."""
        now = self._now()
        run = DvRun(
            id=uuid4(),
            project_id=project_id or uuid4(),
            handoff_id=uuid4(),
            deliverable_id=deliverable_id or uuid4(),
            status=status,
            error_message=None,
            version=1,
            bundle_key=None,
            bundle_sha256=None,
            bundle_size_bytes=None,
            created_by_user_id=created_by_user_id or uuid4(),
            created_at=now,
            updated_at=now,
        )
        self.runs[run.id] = run
        return run

    async def add(
        self,
        run_id: UUID,
        project_id: UUID,
        handoff_id: UUID,
        deliverable_id: UUID,
        created_by_user_id: UUID,
    ) -> DvRun:
        now = self._now()
        run = DvRun(
            id=run_id,
            project_id=project_id,
            handoff_id=handoff_id,
            deliverable_id=deliverable_id,
            status=RunStatus.QUEUED,
            error_message=None,
            version=1,
            bundle_key=None,
            bundle_sha256=None,
            bundle_size_bytes=None,
            created_by_user_id=created_by_user_id,
            created_at=now,
            updated_at=now,
        )
        self.runs[run_id] = run
        return run

    async def get(self, run_id: UUID) -> DvRun | None:
        return self.runs.get(run_id)

    async def list_for_project(self, project_id: UUID) -> list[DvRun]:
        selected = [
            run for run in self.runs.values() if run.project_id == project_id
        ]
        return sorted(
            selected, key=lambda run: (run.created_at, run.id), reverse=True
        )

    async def cancel_queued(self, run_id: UUID) -> DvRun | None:
        run = self.runs.get(run_id)
        if run is None or run.status is not RunStatus.QUEUED:
            return None
        cancelled = replace(
            run,
            status=RunStatus.CANCELLED,
            version=run.version + 1,
            updated_at=self._now(),
        )
        self.runs[run_id] = cancelled
        return cancelled

    async def tests(self, run_id: UUID) -> list[DvTest]:
        return sorted(
            self.tests_by_run.get(run_id, []), key=lambda test: test.name
        )

    async def record_prepared(
        self,
        run_id: UUID,
        bundle_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
        tests: list[DvTest],
    ) -> DvRun | None:
        run = self.runs.get(run_id)
        if run is None or run.status is not RunStatus.QUEUED:
            return None
        updated = replace(
            run,
            bundle_key=bundle_key,
            bundle_sha256=bundle_sha256,
            bundle_size_bytes=bundle_size_bytes,
            version=run.version + 1,
            updated_at=self._now(),
        )
        self.runs[run_id] = updated
        self.tests_by_run[run_id] = tests
        return updated

    async def fail_run(self, run_id: UUID, error_message: str) -> DvRun | None:
        run = self.runs.get(run_id)
        if run is None or run.status is not RunStatus.QUEUED:
            return None
        failed = replace(
            run,
            status=RunStatus.FAILED,
            error_message=error_message,
            version=run.version + 1,
            updated_at=self._now(),
        )
        self.runs[run_id] = failed
        return failed


class FakeDvStorage:
    """In-memory read-only object storage implementing DvStorage."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def seed_object(self, key: str, data: bytes) -> None:
        self.objects[key] = data

    def open(self, key: str) -> BinaryIO:
        if key not in self.objects:
            raise BundleIntegrityError(f"Bundle {key} is unavailable")
        return io.BytesIO(self.objects[key])
