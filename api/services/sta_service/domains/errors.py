class StaRunNotFound(Exception):
    """Raised when an STA run does not exist."""


class StaRunNotCancellable(Exception):
    """Raised when a run is not queued and therefore cannot be cancelled."""
