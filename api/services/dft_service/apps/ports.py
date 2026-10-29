from dataclasses import dataclass
from typing import BinaryIO, Protocol
from uuid import UUID

from services.dft_service.domains.entities import (
    DftArtifact,
    DftRelease,
    DftRun,
    RunStatus,
)


@dataclass(frozen=True)
class UploadedFile:
    """An uploaded evidence file stream and its declared metadata."""

    filename: str
    content_type: str
    stream: BinaryIO


class DftRepository(Protocol):
    """Persistence port for DFT runs and their evidence artifacts."""

    async def add(
        self,
        run_id: UUID,
        project_id: UUID,
        handoff_id: UUID,
        deliverable_id: UUID,
        created_by_user_id: UUID,
    ) -> DftRun: ...

    async def get(self, run_id: UUID) -> DftRun | None: ...

    async def list_for_project(self, project_id: UUID) -> list[DftRun]: ...

    async def apply_update(
        self,
        run_id: UUID,
        expected_version: int,
        status: RunStatus | None,
        summary: dict | None,
        error_message: str | None,
    ) -> DftRun | None: ...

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
    ) -> DftArtifact: ...

    async def list_artifacts(self, run_id: UUID) -> list[DftArtifact]: ...

    async def get_artifact(self, artifact_id: UUID) -> DftArtifact | None: ...

    async def record_prepared(
        self,
        run_id: UUID,
        bundle_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
    ) -> DftRun | None: ...

    async def get_release_for_run(self, run_id: UUID) -> DftRelease | None: ...

    async def get_release(self, release_id: UUID) -> DftRelease | None: ...

    async def add_release(
        self,
        release_id: UUID,
        run_id: UUID,
        evidence: dict,
        bundle_object_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
        published_by_user_id: UUID,
    ) -> DftRelease: ...


class DftStorage(Protocol):
    """Object storage port for run evidence."""

    def put(self, key: str, data: BinaryIO, length: int, content_type: str) -> None: ...

    def open(self, key: str) -> BinaryIO: ...

    def remove(self, key: str) -> None: ...
