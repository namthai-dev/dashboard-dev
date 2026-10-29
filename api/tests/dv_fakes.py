import io
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import BinaryIO
from uuid import UUID, uuid4

from services.dv_service.apps.ports import TestExecution
from services.dv_service.domains.entities import (
    ArtifactKind,
    DvRelease,
    DvRun,
    DvRunArtifact,
    DvTest,
    DvTestStatus,
    RunStatus,
)
from services.dv_service.domains.errors import BundleIntegrityError, QueueUnavailable

_EPOCH = datetime(2026, 1, 1, tzinfo=UTC)


class FakeDvRunRepository:
    """In-memory DV run repository implementing the port."""

    def __init__(self) -> None:
        self.runs: dict[UUID, DvRun] = {}
        self.tests_by_run: dict[UUID, list[DvTest]] = {}
        self.artifacts: dict[UUID, DvRunArtifact] = {}
        self.releases: dict[UUID, DvRelease] = {}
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

    def seed_tests(self, run_id: UUID, names: list[str]) -> list[DvTest]:
        """Insert PENDING tests for a run and return them."""
        tests = []
        for name in names:
            now = self._now()
            tests.append(
                DvTest(
                    id=uuid4(),
                    run_id=run_id,
                    name=name,
                    top_module=name,
                    status=DvTestStatus.PENDING,
                    exit_code=None,
                    log_artifact_id=None,
                    vcd_artifact_id=None,
                    created_at=now,
                    updated_at=now,
                )
            )
        self.tests_by_run[run_id] = tests
        return tests

    async def claim_run(self, run_id: UUID) -> DvRun | None:
        run = self.runs.get(run_id)
        if run is None or run.status is not RunStatus.QUEUED:
            return None
        claimed = replace(
            run,
            status=RunStatus.RUNNING,
            version=run.version + 1,
            updated_at=self._now(),
        )
        self.runs[run_id] = claimed
        return claimed

    async def finish_run(
        self, run_id: UUID, status: RunStatus, error_message: str | None
    ) -> DvRun | None:
        run = self.runs.get(run_id)
        if run is None or run.status is not RunStatus.RUNNING:
            return None
        finished = replace(
            run,
            status=status,
            error_message=error_message,
            version=run.version + 1,
            updated_at=self._now(),
        )
        self.runs[run_id] = finished
        return finished

    async def mark_stale_runs_failed(self, cutoff: datetime) -> int:
        stale = [
            run
            for run in self.runs.values()
            if run.status is RunStatus.RUNNING and run.updated_at < cutoff
        ]
        for run in stale:
            self.runs[run.id] = replace(
                run,
                status=RunStatus.FAILED,
                error_message="Worker restarted while the run was executing",
                version=run.version + 1,
                updated_at=self._now(),
            )
        return len(stale)

    async def record_test_result(
        self,
        test_id: UUID,
        status: DvTestStatus,
        exit_code: int | None,
        log_artifact_id: UUID | None,
        vcd_artifact_id: UUID | None,
    ) -> bool:
        for tests in self.tests_by_run.values():
            for index, test in enumerate(tests):
                if test.id != test_id:
                    continue
                tests[index] = replace(
                    test,
                    status=status,
                    exit_code=exit_code,
                    log_artifact_id=log_artifact_id,
                    vcd_artifact_id=vcd_artifact_id,
                    updated_at=self._now(),
                )
                return True
        return False

    async def add_artifact(
        self,
        artifact_id: UUID,
        run_id: UUID,
        kind: ArtifactKind,
        filename: str,
        content_type: str,
        size_bytes: int,
        sha256: str,
        object_key: str,
    ) -> DvRunArtifact:
        artifact = DvRunArtifact(
            id=artifact_id,
            run_id=run_id,
            kind=ArtifactKind(kind),
            filename=filename,
            content_type=content_type,
            size_bytes=size_bytes,
            sha256=sha256,
            object_key=object_key,
            created_at=self._now(),
        )
        self.artifacts[artifact_id] = artifact
        return artifact

    async def get_artifact(self, artifact_id: UUID) -> DvRunArtifact | None:
        return self.artifacts.get(artifact_id)

    async def artifacts_for_run(self, run_id: UUID) -> list[DvRunArtifact]:
        return sorted(
            (
                artifact
                for artifact in self.artifacts.values()
                if artifact.run_id == run_id
            ),
            key=lambda artifact: (artifact.created_at, artifact.id),
        )

    async def get_release_for_run(self, run_id: UUID) -> DvRelease | None:
        for release in self.releases.values():
            if release.run_id == run_id:
                return release
        return None

    async def get_release(self, release_id: UUID) -> DvRelease | None:
        return self.releases.get(release_id)

    async def add_release(
        self,
        release_id: UUID,
        run_id: UUID,
        evidence: dict,
        bundle_object_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
        published_by_user_id: UUID,
    ) -> DvRelease:
        existing = await self.get_release_for_run(run_id)
        if existing is not None:
            return existing
        release = DvRelease(
            id=release_id,
            run_id=run_id,
            evidence=evidence,
            bundle_object_key=bundle_object_key,
            bundle_sha256=bundle_sha256,
            bundle_size_bytes=bundle_size_bytes,
            published_by_user_id=published_by_user_id,
            published_at=self._now(),
        )
        self.releases[release_id] = release
        return release


class FakeDvStorage:
    """In-memory object storage implementing DvStorage."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def seed_object(self, key: str, data: bytes) -> None:
        self.objects[key] = data

    def open(self, key: str) -> BinaryIO:
        if key not in self.objects:
            raise BundleIntegrityError(f"Bundle {key} is unavailable")
        return io.BytesIO(self.objects[key])

    def put(self, key: str, data: BinaryIO, length: int, content_type: str) -> None:
        self.objects[key] = data.read()


class FakeRunQueue:
    """In-memory queue implementing the RunQueue port."""

    def __init__(self) -> None:
        self.enqueued: list[UUID] = []
        self.fail_enqueue = False

    async def enqueue(self, run_id: UUID) -> None:
        if self.fail_enqueue:
            raise QueueUnavailable
        self.enqueued.append(run_id)


class FakeTestRunner:
    """In-memory testcase runner returning configured outcomes per test."""

    def __init__(
        self,
        exit_codes: dict[str, int] | None = None,
        log: str = "test output\n",
        vcds: list[tuple[str, bytes]] | None = None,
        exception: Exception | None = None,
    ) -> None:
        self.exit_codes = exit_codes or {}
        self.log = log
        self.vcds = vcds or []
        self.exception = exception
        self.calls: list[tuple[str, list[str]]] = []

    async def run(self, workdir, sources, top_module, limits) -> TestExecution:
        self.calls.append((top_module, sources))
        if self.exception is not None:
            raise self.exception
        return TestExecution(
            exit_code=self.exit_codes.get(top_module, 0),
            log=self.log,
            vcds=self.vcds,
        )
