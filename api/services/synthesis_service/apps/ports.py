from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import BinaryIO, Protocol
from uuid import UUID

from services.synthesis_service.domains.entities import (
    ArtifactKind,
    RunStatus,
    SynthesisRelease,
    SynthesisRun,
    SynthesisRunArtifact,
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
    """The outcome of one synthesis tool invocation."""

    exit_code: int
    log: str


class SynthesisTools(Protocol):
    """Runs Yosys and renders its netlist into a schematic."""

    async def synthesize(
        self,
        workdir: Path,
        sources: list[str],
        top_module: str,
        limits: JobLimits,
    ) -> ToolExecution: ...

    async def render(
        self, workdir: Path, netlist_path: str, limits: JobLimits
    ) -> ToolExecution: ...


class SynthesisRunRepository(Protocol):
    """Persistence port for synthesis runs and their artifacts."""

    async def add(
        self,
        run_id: UUID,
        project_id: UUID,
        handoff_id: UUID,
        deliverable_id: UUID,
        top_module: str,
        created_by_user_id: UUID,
    ) -> SynthesisRun: ...

    async def get(self, run_id: UUID) -> SynthesisRun | None: ...

    async def list_for_project(self, project_id: UUID) -> list[SynthesisRun]: ...

    async def cancel_queued(self, run_id: UUID) -> SynthesisRun | None: ...

    async def record_prepared(
        self,
        run_id: UUID,
        bundle_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
    ) -> SynthesisRun | None: ...

    async def claim_run(self, run_id: UUID) -> SynthesisRun | None: ...

    async def finish_run(
        self,
        run_id: UUID,
        status: RunStatus,
        metrics: dict | None,
        error_message: str | None,
    ) -> SynthesisRun | None: ...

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
    ) -> SynthesisRunArtifact: ...

    async def get_artifact(
        self, artifact_id: UUID
    ) -> SynthesisRunArtifact | None: ...

    async def artifacts_for_run(self, run_id: UUID) -> list[SynthesisRunArtifact]: ...

    async def get_release_for_run(
        self, run_id: UUID
    ) -> SynthesisRelease | None: ...

    async def get_release(self, release_id: UUID) -> SynthesisRelease | None: ...

    async def add_release(
        self,
        release_id: UUID,
        run_id: UUID,
        evidence: dict,
        bundle_object_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
        published_by_user_id: UUID,
    ) -> SynthesisRelease: ...


class SynthesisStorage(Protocol):
    """Object storage port for deliverable bundles and run artifacts."""

    def open(self, key: str) -> BinaryIO: ...

    def put(self, key: str, data: BinaryIO, length: int, content_type: str) -> None: ...


class RunQueue(Protocol):
    """Queue port used to hand runs to the synthesis worker."""

    async def enqueue(self, run_id: UUID) -> None: ...
