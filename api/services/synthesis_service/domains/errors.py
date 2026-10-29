class SynthesisRunNotFound(Exception):
    """Raised when a synthesis run does not exist."""


class SynthesisRunNotCancellable(Exception):
    """Raised when a run is not queued and therefore cannot be cancelled."""


class SynthesisRunNotPreparable(Exception):
    """Raised when a run already left the queue and cannot take a bundle."""


class DeliverableRejected(Exception):
    """Raised when a deliverable envelope is malformed or mismatched."""


class BundleIntegrityError(Exception):
    """Raised when a bundle is missing, oversized, or fails its checksum."""


class UnsafeArchive(Exception):
    """Raised when an archive entry would escape the work directory."""


class QueueUnavailable(Exception):
    """Raised when the job queue cannot accept a run."""


class ToolTimeout(Exception):
    """Raised when a synthesis tool exceeds its wall-clock limit."""


class RunNotPublishable(Exception):
    """Raised when a run has no successful result to publish."""
