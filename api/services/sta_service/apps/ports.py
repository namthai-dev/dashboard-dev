from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import BinaryIO, Protocol
from uuid import UUID

from services.sta_service.domains.entities import (
    ArtifactKind,
    RunStatus,
    StaRelease,
    StaRun,
    StaRunArtifact,
)


@dataclass(frozen=True)
class JobLimits:
    """Resource limits applied to one tool invocation."""

    timeout_seconds: int
    cpu_seconds: int
    memory_bytes: int
    fsize_bytes: int
    max_procs: int
    max_nofile: int


@dataclass(frozen=True)
class ToolExecution:
    """The outcome of one STA tool invocation."""

    exit_code: int
    log: str


class StaTools(Protocol):
    """Converts the netlist and runs OpenSTA."""

    async def convert_netlist(
        self, workdir: Path, json_path: str, limits: JobLimits
    ) -> ToolExecution: ...

    async def run_sta(
        self, workdir: Path, script_path: str, limits: JobLimits
    ) -> ToolExecution: ...


class StaRunRepository(Protocol):
    """Persistence port for STA runs and their artifacts."""

    async def add(
        self,
        run_id: UUID,
        project_id: UUID,
        handoff_id: UUID,
        deliverable_id: UUID,
        netlist_artifact_id: UUID | None,
        constraints_artifact_id: UUID | None,
        corner: str,
        created_by_user_id: UUID,
    ) -> StaRun: ...

    async def get(self, run_id: UUID) -> StaRun | None: ...

    async def list_for_project(self, project_id: UUID) -> list[StaRun]: ...

    async def cancel_queued(self, run_id: UUID) -> StaRun | None: ...

    async def record_prepared(
        self,
        run_id: UUID,
        bundle_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
    ) -> StaRun | None: ...

    async def claim_run(self, run_id: UUID) -> StaRun | None: ...

    async def finish_run(
        self,
        run_id: UUID,
        status: RunStatus,
        metrics: dict | None,
        error_message: str | None,
    ) -> StaRun | None: ...

    async def mark_stale_runs_failed(self, cutoff: datetime) -> int: ...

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
    ) -> StaRunArtifact: ...

    async def artifacts_for_run(self, run_id: UUID) -> list[StaRunArtifact]: ...

    async def get_artifact(self, artifact_id: UUID) -> StaRunArtifact | None: ...

    async def get_release_for_run(self, run_id: UUID) -> StaRelease | None: ...

    async def get_release(self, release_id: UUID) -> StaRelease | None: ...

    async def add_release(
        self,
        release_id: UUID,
        run_id: UUID,
        evidence: dict,
        bundle_object_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
        published_by_user_id: UUID,
    ) -> StaRelease: ...


class StaStorage(Protocol):
    """Object storage port for deliverable bundles and run artifacts."""

    def open(self, key: str) -> BinaryIO: ...

    def put(self, key: str, data: BinaryIO, length: int, content_type: str) -> None: ...


class RunQueue(Protocol):
    """Queue port used to hand runs to the STA worker."""

    async def enqueue(self, run_id: UUID) -> None: ...
