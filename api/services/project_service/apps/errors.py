class ProjectNotFound(Exception):
    """Raised when a project does not exist."""


class ProjectNameAlreadyExists(Exception):
    """Raised when a project name is already taken."""
