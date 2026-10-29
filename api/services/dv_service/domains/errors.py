class DvRunNotFound(Exception):
    """Raised when a DV run does not exist."""


class DvRunNotCancellable(Exception):
    """Raised when a run is not queued and therefore cannot be cancelled."""
