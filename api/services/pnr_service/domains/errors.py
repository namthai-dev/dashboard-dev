class PnrRunNotFound(Exception):
    """Raised when a PnR run does not exist."""


class PnrRunNotCancellable(Exception):
    """Raised when a run is not queued and therefore cannot be cancelled."""
