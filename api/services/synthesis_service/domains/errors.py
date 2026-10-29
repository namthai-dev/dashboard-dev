class SynthesisRunNotFound(Exception):
    """Raised when a synthesis run does not exist."""


class SynthesisRunNotCancellable(Exception):
    """Raised when a run is not queued and therefore cannot be cancelled."""
