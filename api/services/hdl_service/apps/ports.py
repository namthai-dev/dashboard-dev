from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import BinaryIO, Protocol
from uuid import UUID

from services.hdl_service.domains.entities import (
    ArtifactKind,
    DeleteOutcome,
    FileKind,
    FileLanguage,
    FileRecord,
    Job,
    JobArtifact,
    JobDetail,
    JobStatus,
    JobType,
    RevisionDetail,
    RevisionSummary,
    Workspace,
    WorkspaceDetail,
    WorkspaceRelease,
)


@dataclass(frozen=True)
class JobLimits:
    """Resource limits applied to a single EDA job."""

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
class ToolSpec:
    """Inputs a tool adapter needs to run one EDA step."""

    workdir: Path
    sources: list[str]
    top_module: str | None
    output_dir: Path
    limits: JobLimits


@dataclass(frozen=True)
class GeneratedFile:
    """A file a tool produced, described relative to the workspace."""

    kind: ArtifactKind
    path: str
    filename: str
    content_type: str


@dataclass(frozen=True)
class ToolResult:
    """The outcome of one tool invocation."""

    tool_name: str
    tool_version: str | None
    command: str
    exit_code: int
    log: str
    generated: list[GeneratedFile]


class Compiler(Protocol):
    """Compiles a workspace revision's sources."""

    async def compile(self, spec: ToolSpec) -> ToolResult: ...


class Simulator(Protocol):
    """Runs a compiled revision's simulation."""

    async def simulate(self, spec: ToolSpec) -> ToolResult: ...


class Synthesizer(Protocol):
    """Synthesizes a workspace revision into a netlist."""

    async def synthesize(self, spec: ToolSpec) -> ToolResult: ...


class SchematicRenderer(Protocol):
    """Renders a synthesized netlist into an SVG schematic."""

    async def render(
        self, workdir: Path, netlist_path: str, limits: JobLimits
    ) -> ToolResult: ...


@dataclass(frozen=True)
class Toolchain:
    """The EDA adapters injected into the worker's job function."""

    compiler: Compiler
    simulator: Simulator
    synthesizer: Synthesizer
    schematic_renderer: SchematicRenderer


TOOL_LOG_NAME = "tool.log"
"""File adapters write their tool log to inside the job work directory."""


class HdlRepository(Protocol):
    """Persistence port for HDL workspaces and their contents."""

    async def add_workspace(
        self,
        project_id: UUID,
        name: str,
        description: str | None,
        created_by_user_id: UUID,
    ) -> Workspace: ...

    async def list_workspaces(self, project_id: UUID) -> list[Workspace]: ...

    async def get_workspace(self, workspace_id: UUID) -> WorkspaceDetail | None: ...

    async def update_workspace(
        self,
        workspace_id: UUID,
        name: str,
        description: str | None,
        top_module: str | None,
        simulation_top_module: str | None,
    ) -> WorkspaceDetail | None: ...

    async def add_file(
        self,
        file_id: UUID,
        workspace_id: UUID,
        path: str,
        kind: FileKind,
        language: FileLanguage | None,
        content_sha256: str | None,
        size_bytes: int,
        updated_by_user_id: UUID,
    ) -> FileRecord: ...

    async def list_files(self, workspace_id: UUID) -> list[FileRecord]: ...

    async def get_file(
        self, workspace_id: UUID, file_id: UUID
    ) -> FileRecord | None: ...

    async def update_file(
        self,
        workspace_id: UUID,
        file_id: UUID,
        path: str,
        content_sha256: str,
        size_bytes: int,
        language: FileLanguage,
        expected_version: int,
        updated_by_user_id: UUID,
    ) -> FileRecord | None: ...

    async def delete_file(
        self, workspace_id: UUID, file_id: UUID
    ) -> DeleteOutcome: ...

    async def create_revision(
        self,
        revision_id: UUID,
        workspace_id: UUID,
        message: str | None,
        created_by_user_id: UUID,
    ) -> RevisionDetail: ...

    async def list_revisions(self, workspace_id: UUID) -> list[RevisionSummary]: ...

    async def get_revision(
        self, workspace_id: UUID, revision_id: UUID
    ) -> RevisionDetail | None: ...

    async def add_job(
        self,
        job_id: UUID,
        workspace_id: UUID,
        revision_id: UUID,
        job_type: JobType,
        tool_name: str,
        top_module: str | None,
        created_by_user_id: UUID,
    ) -> Job: ...

    async def list_jobs(
        self,
        workspace_id: UUID,
        job_type: JobType | None,
        status: JobStatus | None,
        revision_id: UUID | None,
    ) -> list[Job]: ...

    async def get_job(self, job_id: UUID) -> JobDetail | None: ...

    async def claim_job(self, job_id: UUID) -> Job | None: ...

    async def finish_job(
        self,
        job_id: UUID,
        status: JobStatus,
        tool_name: str,
        tool_version: str | None,
        command: str | None,
        exit_code: int | None,
        error_message: str | None,
    ) -> bool: ...

    async def cancel_queued_job(self, job_id: UUID) -> Job | None: ...

    async def mark_stale_jobs_failed(self, cutoff: datetime) -> int: ...

    async def add_artifact(
        self,
        artifact_id: UUID,
        job_id: UUID,
        kind: ArtifactKind,
        filename: str,
        content_type: str,
        size_bytes: int,
        sha256: str,
        object_key: str,
    ) -> JobArtifact: ...

    async def get_artifact(self, artifact_id: UUID) -> JobArtifact | None: ...

    async def list_artifacts(self, job_id: UUID) -> list[JobArtifact]: ...

    async def get_release_for_revision(
        self, workspace_id: UUID, revision_id: UUID
    ) -> WorkspaceRelease | None: ...

    async def get_release(self, release_id: UUID) -> WorkspaceRelease | None: ...

    async def add_release(
        self,
        release_id: UUID,
        workspace_id: UUID,
        revision_id: UUID,
        policy: dict,
        evidence: dict,
        bundle_object_key: str,
        bundle_sha256: str,
        bundle_size_bytes: int,
        published_by_user_id: UUID,
    ) -> WorkspaceRelease: ...


class HdlStorage(Protocol):
    """Object storage port for workspace content and revision manifests."""

    def put(self, key: str, data: BinaryIO, length: int, content_type: str) -> None: ...

    def open(self, key: str) -> BinaryIO: ...

    def remove(self, key: str) -> None: ...


class JobQueue(Protocol):
    """Queue port used to hand jobs to background workers."""

    async def enqueue(self, job_id: UUID) -> None: ...

    async def abort(self, job_id: UUID) -> bool: ...
