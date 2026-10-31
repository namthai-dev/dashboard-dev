from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import BinaryIO, Protocol
from uuid import UUID

from services.pnr_service.domains.entities import (
    ArtifactKind,
    PnrRelease,
    PnrRun,
    PnrRunArtifact,
    RunStatus,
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
    """The outcome of one PnR tool invocation."""

    exit_code: int
    log: str


class PnrTools(Protocol):
    """Converts the netlist and runs the fixed OpenROAD flow."""

    async def convert_netlist(
        self, workdir: Path, json_path: str, limits: JobLimits
    ) -> ToolExecution: ...

    async def run_flow(
        self,
        workdir: Path,
        script_path: str,
        limits: JobLimits,
        env: dict[str, str],
    ) -> ToolExecution: ...


class PnrRunRepository(Protocol):
    """Persistence port for PnR runs and their artifacts."""

    async def add(
        self,
        run_id: UUID,
        project_id: UUID,
        handoff_id: UUID,
        deliverable_id: UUID,
        created_by_user_id: UUID,
    ) -> PnrRun: ...

    async def get(self, run_id: UUID) -> PnrRun | None: ...

    async def list_for_project(self, project_id: UUID) -> list[PnrRun]: ...

    async def cancel_queued(self, run_id: UUID) -> PnrRun | None: ...

    async def record_prepared(
        self,
        run_id: UUID,
        bundle_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
    ) -> PnrRun | None: ...

    async def record_inputs(self, run_id: UUID, inputs: dict) -> PnrRun | None: ...

    async def claim_run(self, run_id: UUID) -> PnrRun | None: ...

    async def finish_run(
        self,
        run_id: UUID,
        status: RunStatus,
        metrics: dict | None,
        error_message: str | None,
    ) -> PnrRun | None: ...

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
    ) -> PnrRunArtifact: ...

    async def artifacts_for_run(self, run_id: UUID) -> list[PnrRunArtifact]: ...

    async def get_artifact(self, artifact_id: UUID) -> PnrRunArtifact | None: ...

    async def get_release_for_run(self, run_id: UUID) -> PnrRelease | None: ...

    async def get_release(self, release_id: UUID) -> PnrRelease | None: ...

    async def add_release(
        self,
        release_id: UUID,
        run_id: UUID,
        evidence: dict,
        bundle_object_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
        published_by_user_id: UUID,
    ) -> PnrRelease: ...


class PnrStorage(Protocol):
    """Object storage port for deliverable bundles and run artifacts."""

    def open(self, key: str) -> BinaryIO: ...

    def put(self, key: str, data: BinaryIO, length: int, content_type: str) -> None: ...


class RunQueue(Protocol):
    """Queue port used to hand runs to the PnR worker."""

    async def enqueue(self, run_id: UUID) -> None: ...
