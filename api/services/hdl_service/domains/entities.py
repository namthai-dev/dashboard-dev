from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from uuid import UUID


class FileKind(StrEnum):
    """Whether a workspace entry is a file or a directory."""

    FILE = "FILE"
    DIR = "DIR"


class FileLanguage(StrEnum):
    """Language a workspace file is edited and highlighted as."""

    VERILOG = "VERILOG"
    SYSTEMVERILOG = "SYSTEMVERILOG"
    SDC = "SDC"
    TCL = "TCL"
    YOSYS = "YOSYS"
    MARKDOWN = "MARKDOWN"
    PLAIN = "PLAIN"


class JobType(StrEnum):
    """EDA job kinds the worker can execute."""

    COMPILE = "COMPILE"
    SIMULATE = "SIMULATE"
    SYNTHESIZE = "SYNTHESIZE"


class JobStatus(StrEnum):
    """Lifecycle state of an EDA job."""

    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class ArtifactKind(StrEnum):
    """Kind of file produced by an EDA job."""

    LOG = "LOG"
    VCD = "VCD"
    NETLIST = "NETLIST"
    SCHEMATIC = "SCHEMATIC"


class DeleteOutcome(StrEnum):
    """Result of deleting a workspace file."""

    DELETED = "DELETED"
    NOT_FOUND = "NOT_FOUND"
    NOT_EMPTY = "NOT_EMPTY"


@dataclass(frozen=True)
class RevisionFile:
    """One file entry recorded in a revision manifest."""

    path: str
    kind: FileKind
    language: FileLanguage | None
    size_bytes: int
    sha256: str | None


@dataclass(frozen=True)
class RevisionSummary:
    """A workspace snapshot with the counts needed by lists and dashboards."""

    id: UUID
    workspace_id: UUID
    sequence: int
    message: str | None
    top_module: str | None
    simulation_top_module: str | None
    file_count: int
    created_by_user_id: UUID
    created_at: datetime


@dataclass(frozen=True)
class RevisionDetail(RevisionSummary):
    """A workspace snapshot with its manifest files."""

    files: list[RevisionFile]


@dataclass(frozen=True)
class Workspace:
    """An HDL design workspace belonging to a project."""

    id: UUID
    project_id: UUID
    name: str
    description: str | None
    top_module: str | None
    simulation_top_module: str | None
    created_by_user_id: UUID
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class WorkspaceDetail(Workspace):
    """A workspace with file, revision, and latest-snapshot context."""

    file_count: int
    revision_count: int
    latest_revision: RevisionSummary | None


@dataclass(frozen=True)
class FileSummary:
    """A workspace file or directory without its content."""

    id: UUID
    workspace_id: UUID
    path: str
    kind: FileKind
    language: FileLanguage | None
    size_bytes: int
    version: int
    created_at: datetime
    updated_at: datetime
    updated_by_user_id: UUID


@dataclass(frozen=True)
class FileRecord(FileSummary):
    """A workspace file summary plus the stored content hash."""

    content_sha256: str | None


@dataclass(frozen=True)
class FileDetail(FileRecord):
    """A workspace file with its content; directories carry an empty string."""

    content: str


@dataclass(frozen=True)
class JobArtifact:
    """A stored job artifact; object_key stays internal to the service."""

    id: UUID
    job_id: UUID
    kind: ArtifactKind
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    object_key: str
    created_at: datetime


@dataclass(frozen=True)
class Job:
    """An EDA job with its revision sequence and outcome metadata."""

    id: UUID
    workspace_id: UUID
    revision_id: UUID
    revision_sequence: int
    job_type: JobType
    status: JobStatus
    tool_name: str
    tool_version: str | None
    command: str | None
    top_module: str | None
    exit_code: int | None
    error_message: str | None
    created_by_user_id: UUID
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


@dataclass(frozen=True)
class JobDetail(Job):
    """A job with its produced artifacts."""

    artifacts: list[JobArtifact]


@dataclass(frozen=True)
class WorkspaceRelease:
    """An immutable publication of a revision with its evidence and bundle."""

    id: UUID
    workspace_id: UUID
    revision_id: UUID
    policy: dict
    evidence: dict
    bundle_object_key: str
    bundle_sha256: str
    bundle_size_bytes: int
    published_by_user_id: UUID
    published_at: datetime
