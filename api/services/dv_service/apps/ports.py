from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import BinaryIO, Protocol
from uuid import UUID

from services.dv_service.domains.entities import (
    ArtifactKind,
    DvRelease,
    DvRun,
    DvRunArtifact,
    DvTest,
    DvTestStatus,
    RunStatus,
)


@dataclass(frozen=True)
class JobLimits:
    """Resource limits applied to one testcase execution."""

    timeout_seconds: int
    cpu_seconds: int
    memory_bytes: int
    fsize_bytes: int
    max_procs: int
    max_nofile: int


@dataclass(frozen=True)
class WaveformLimits:
    """Caps applied when serving a stored VCD artifact."""

    max_bytes: int
    max_signals: int
    max_changes: int


@dataclass(frozen=True)
class TestExecution:
    """The outcome of compiling and simulating one testcase."""

    exit_code: int
    log: str
    vcds: list[tuple[str, bytes]]


class TestRunner(Protocol):
    """Compiles and simulates one testcase inside a work directory."""

    async def run(
        self,
        workdir: Path,
        sources: list[str],
        top_module: str,
        limits: JobLimits,
    ) -> TestExecution: ...


class DvRunRepository(Protocol):
    """Persistence port for DV runs, their tests, and their artifacts."""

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

    async def claim_run(self, run_id: UUID) -> DvRun | None: ...

    async def finish_run(
        self, run_id: UUID, status: RunStatus, error_message: str | None
    ) -> DvRun | None: ...

    async def mark_stale_runs_failed(self, cutoff: datetime) -> int: ...

    async def record_test_result(
        self,
        test_id: UUID,
        status: DvTestStatus,
        exit_code: int | None,
        log_artifact_id: UUID | None,
        vcd_artifact_id: UUID | None,
    ) -> bool: ...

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
    ) -> DvRunArtifact: ...

    async def get_artifact(self, artifact_id: UUID) -> DvRunArtifact | None: ...

    async def artifacts_for_run(self, run_id: UUID) -> list[DvRunArtifact]: ...

    async def get_release_for_run(self, run_id: UUID) -> DvRelease | None: ...

    async def get_release(self, release_id: UUID) -> DvRelease | None: ...

    async def add_release(
        self,
        release_id: UUID,
        run_id: UUID,
        evidence: dict,
        bundle_object_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
        published_by_user_id: UUID,
    ) -> DvRelease: ...


class DvStorage(Protocol):
    """Object storage port for deliverable bundles and run artifacts."""

    def open(self, key: str) -> BinaryIO: ...

    def put(self, key: str, data: BinaryIO, length: int, content_type: str) -> None: ...


class RunQueue(Protocol):
    """Queue port used to hand runs to the DV worker."""

    async def enqueue(self, run_id: UUID) -> None: ...
