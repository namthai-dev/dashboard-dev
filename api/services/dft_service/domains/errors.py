class DftRunNotFound(Exception):
    """Raised when a DFT run does not exist."""


class DftRunNotCancellable(Exception):
    """Raised when a run has already reached a terminal state."""


class InvalidDftTransition(Exception):
    """Raised when a requested status change is not legal."""


class DftRunVersionConflict(Exception):
    """Raised when an update loses the optimistic version check."""


class DftRunLocked(Exception):
    """Raised when evidence is uploaded to a terminal run."""


class InvalidArtifactKind(Exception):
    """Raised when an evidence artifact kind is not recognized."""


class ArtifactTooLarge(Exception):
    """Raised when an upload exceeds the artifact size limit."""


class EmptyArtifact(Exception):
    """Raised when an upload has no content."""


class ArtifactNotFound(Exception):
    """Raised when an artifact does not exist."""


class StorageFailure(Exception):
    """Raised when object storage cannot complete an operation."""
