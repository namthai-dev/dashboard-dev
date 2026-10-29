import io
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import BinaryIO
from uuid import UUID, uuid4

from services.dft_service.domains.entities import (
    DftArtifact,
    DftRelease,
    DftRun,
    RunStatus,
)

_EPOCH = datetime(2026, 1, 1, tzinfo=UTC)


class FakeDftRepository:
    """In-memory DFT repository implementing the port."""

    def __init__(self) -> None:
        self.runs: dict[UUID, DftRun] = {}
        self.artifacts: dict[UUID, DftArtifact] = {}
        self.releases: dict[UUID, DftRelease] = {}
        self._tick = 0

    def _now(self) -> datetime:
        self._tick += 1
        return _EPOCH + timedelta(seconds=self._tick)

    def seed_run(
        self,
        status: RunStatus = RunStatus.DRAFT,
        project_id: UUID | None = None,
        summary: dict | None = None,
    ) -> DftRun:
        """Insert a run directly and return it."""
        now = self._now()
        run = DftRun(
            id=uuid4(),
            project_id=project_id or uuid4(),
            handoff_id=uuid4(),
            deliverable_id=uuid4(),
            status=status,
            summary=summary,
            error_message=None,
            version=1,
            bundle_key=None,
            bundle_sha256=None,
            bundle_size_bytes=None,
            created_by_user_id=uuid4(),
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
    ) -> DftRun:
        now = self._now()
        run = DftRun(
            id=run_id,
            project_id=project_id,
            handoff_id=handoff_id,
            deliverable_id=deliverable_id,
            status=RunStatus.DRAFT,
            summary=None,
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

    async def get(self, run_id: UUID) -> DftRun | None:
        return self.runs.get(run_id)

    async def list_for_project(self, project_id: UUID) -> list[DftRun]:
        selected = [
            run for run in self.runs.values() if run.project_id == project_id
        ]
        return sorted(
            selected, key=lambda run: (run.created_at, run.id), reverse=True
        )

    async def apply_update(
        self,
        run_id: UUID,
        expected_version: int,
        status: RunStatus | None,
        summary: dict | None,
        error_message: str | None,
    ) -> DftRun | None:
        run = self.runs.get(run_id)
        if run is None or run.version != expected_version:
            return None
        updated = replace(
            run,
            status=status if status is not None else run.status,
            summary=summary if summary is not None else run.summary,
            error_message=(
                error_message if error_message is not None else run.error_message
            ),
            version=run.version + 1,
            updated_at=self._now(),
        )
        self.runs[run_id] = updated
        return updated

    async def add_artifact(
        self,
        artifact_id: UUID,
        run_id: UUID,
        kind: str,
        filename: str,
        content_type: str,
        size_bytes: int,
        sha256: str,
        object_key: str,
        uploaded_by_user_id: UUID,
    ) -> DftArtifact:
        artifact = DftArtifact(
            id=artifact_id,
            run_id=run_id,
            kind=kind,
            filename=filename,
            content_type=content_type,
            size_bytes=size_bytes,
            sha256=sha256,
            object_key=object_key,
            uploaded_by_user_id=uploaded_by_user_id,
            created_at=self._now(),
        )
        self.artifacts[artifact_id] = artifact
        return artifact

    async def list_artifacts(self, run_id: UUID) -> list[DftArtifact]:
        return sorted(
            (
                artifact
                for artifact in self.artifacts.values()
                if artifact.run_id == run_id
            ),
            key=lambda artifact: (artifact.created_at, artifact.id),
        )

    async def get_artifact(self, artifact_id: UUID) -> DftArtifact | None:
        return self.artifacts.get(artifact_id)


    async def record_prepared(
        self,
        run_id: UUID,
        bundle_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
    ) -> DftRun | None:
        run = self.runs.get(run_id)
        if run is None or not run.can_prepare:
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
        return updated

    async def get_release_for_run(self, run_id: UUID) -> DftRelease | None:
        for release in self.releases.values():
            if release.run_id == run_id:
                return release
        return None

    async def get_release(self, release_id: UUID) -> DftRelease | None:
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
    ) -> DftRelease:
        existing = await self.get_release_for_run(run_id)
        if existing is not None:
            return existing
        release = DftRelease(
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


class FakeDftStorage:
    """In-memory evidence storage implementing DftStorage."""

    def __init__(self) -> None:
        self.objects: dict[str, bytes] = {}

    def seed_object(self, key: str, data: bytes) -> None:
        self.objects[key] = data

    def put(self, key: str, data: BinaryIO, length: int, content_type: str) -> None:
        self.objects[key] = data.read()

    def open(self, key: str) -> BinaryIO:
        if key not in self.objects:
            from services.dft_service.domains.errors import BundleIntegrityError

            raise BundleIntegrityError(f"Object {key} is unavailable")
        return io.BytesIO(self.objects[key])

    def remove(self, key: str) -> None:
        self.objects.pop(key, None)
