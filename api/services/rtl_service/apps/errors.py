class ModuleNotFound(Exception):
    """Raised when a module does not exist."""


class RevisionNotFound(Exception):
    """Raised when a revision does not exist."""


class ArtifactNotFound(Exception):
    """Raised when an artifact does not exist."""


class DuplicateModuleName(Exception):
    """Raised when a module name is already used within a project."""


class DuplicateCommitId(Exception):
    """Raised when a commit id is already used within a module."""


class ModuleArchived(Exception):
    """Raised when an operation requires an active module."""


class RevisionSealed(Exception):
    """Raised when a sealed revision would be modified."""


class NotModuleOwner(Exception):
    """Raised when a non-owner tries to change a module."""


class NotSealAuthorized(Exception):
    """Raised when a user may not seal a revision."""


class ArtifactTooLarge(Exception):
    """Raised when an upload exceeds the size limit."""


class EmptyArtifact(Exception):
    """Raised when an upload has no content."""


class StorageFailure(Exception):
    """Raised when artifact storage cannot complete an operation."""


class ArtifactObjectMissing(Exception):
    """Raised when stored artifact content cannot be found."""
