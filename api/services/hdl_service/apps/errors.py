class WorkspaceNotFound(Exception):
    """Raised when a workspace does not exist."""


class WorkspaceNameConflict(Exception):
    """Raised when a workspace name is already used within a project."""


class FileNotFound(Exception):
    """Raised when a workspace file does not exist."""


class DuplicatePath(Exception):
    """Raised when a workspace path is already occupied."""


class PathConflict(Exception):
    """Raised when a path's parent is a file or otherwise unusable."""


class DirectoryNotEmpty(Exception):
    """Raised when deleting a directory that still has children."""


class DirectoryImmutable(Exception):
    """Raised when an operation cannot be applied to a directory."""


class FileVersionConflict(Exception):
    """Raised when an optimistic version check does not match."""


class FileTooLarge(Exception):
    """Raised when uploaded content exceeds the per-file size limit."""


class WorkspaceTooLarge(Exception):
    """Raised when a workspace exceeds its total byte limit."""


class TooManyFiles(Exception):
    """Raised when a workspace exceeds its entry limit."""


class EmptyWorkspace(Exception):
    """Raised when snapshotting a workspace with no files."""


class RevisionNotFound(Exception):
    """Raised when a workspace revision does not exist."""


class ReleaseNotFound(Exception):
    """Raised when a revision has no published release."""


class MissingEvidence(Exception):
    """Raised when a revision lacks the evidence a release requires."""

    def __init__(self, missing: list[str]) -> None:
        super().__init__(", ".join(missing))
        self.missing = missing


class BundleTooLarge(Exception):
    """Raised when a deliverable bundle exceeds the configured byte cap."""


class RevisionSourceMissing(Exception):
    """Raised when a revision manifest references unavailable content."""


class TopModuleRequired(Exception):
    """Raised when a job requires a top module the workspace lacks."""


class JobNotFound(Exception):
    """Raised when an EDA job does not exist."""


class JobNotCancellable(Exception):
    """Raised when a job is in a state that cannot be cancelled."""


class ArtifactNotFound(Exception):
    """Raised when a job artifact does not exist."""


class InvalidWaveform(Exception):
    """Raised when artifact content is not a supported VCD waveform."""


class WaveformTooLarge(Exception):
    """Raised when a waveform exceeds the parser's signal or change limits."""


class QueueUnavailable(Exception):
    """Raised when the job queue cannot accept or abort a job."""


class StorageFailure(Exception):
    """Raised when artifact storage cannot complete an operation."""


class ToolTimeout(Exception):
    """Raised when an EDA tool process exceeds its wall-clock limit."""
